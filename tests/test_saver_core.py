# coding=utf-8
"""Saver 核心：写入模型、各类型 Saver、接入与懒加载。"""
from __future__ import annotations

import base64
import json
import sys
import threading
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

from acfunsdk import Acer
from acfunsdk.page.article import AcArticle
from acfunsdk.page.bangumi import AcBangumi
from acfunsdk.page.live import AcLiveUp
from acfunsdk.page.member import AcUp
from acfunsdk.page.moment import AcMoment
from acfunsdk.page.video import AcVideo
from acfunsdk.saver import AcSaver, SaverConfig, SaverError, SavePartialError
from acfunsdk.saver import library
from acfunsdk.saver.errors import FfmpegNotFoundError
from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]
SCHEMA_DIR = ROOT / "docs" / "saver-contract" / "schemas"


def _validate_detail(detail: dict) -> None:
    schema_name = f"detail-{detail['type']}.schema.json"
    schema = json.loads((SCHEMA_DIR / schema_name).read_text(encoding="utf-8"))
    errors = sorted(Draft202012Validator(schema).iter_errors(detail), key=lambda e: list(e.path))
    assert not errors, [f"{list(e.path)}: {e.message}" for e in errors]

PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
)


class FakeAcer:
    """仅用于 saver 单测的离线 acer。"""

    def __init__(self):
        self.calls = []

    def _request(self, method, url, **kwargs):
        raise AssertionError(f"unexpected network request: {method} {url}")


class FakeComments:
    def __init__(self, root=None, hot=None, sub=None):
        self.hot_comments = list(hot or [])
        self.root_comments = list(root or [])
        self.sub_comments = dict(sub or {})

    def get_all_comments(self):
        return None


class FakeVideoItem:
    def __init__(self, vid, danmaku_data=None):
        self.vid = vid
        self.quality = [{"qualityType": "1080P", "width": 1920, "height": 1080}]
        self.danmaku = SimpleNamespace(danmaku_data=list(danmaku_data or []))
        self.scenes = None

    def m3u8_url(self, quality=0, hevc=False):
        return "https://example.invalid/stream.m3u8", []


def make_png(tmp_path: Path, name: str = "cover.png") -> Path:
    path = tmp_path / name
    path.write_bytes(PNG)
    return path


def make_comments() -> FakeComments:
    return FakeComments(root=[{
        "commentId": 1, "userId": 7, "userName": "用户", "content": "hello",
        "postTime": 1790000000000, "likeCount": 2, "replyCount": 0,
    }])


def make_acer(tmp_path: Path) -> Acer:
    client = httpx.Client(transport=httpx.MockTransport(lambda request: (_ for _ in ()).throw(AssertionError(request.url))))
    acer = Acer._from_parts(client, config={"saver_path": str(tmp_path / "save")})
    return acer




def test_up_counts_use_value_fallback_for_formatted_strings(tmp_path):
    from acfunsdk.saver.article import ArticleSaver
    from acfunsdk.saver.bangumi import BangumiSaver
    from acfunsdk.saver.video import VideoSaver
    acer = make_acer(tmp_path)
    saver = AcSaver(acer, tmp_path / "save", SaverConfig())
    raw = {"user": {
        "id": 39088, "name": "UP主",
        "contributeCount": "137", "contributeCountValue": 137,
        "followingCount": "43", "followingCountValue": 43,
        "fanCount": "28.6万", "fanCountValue": 286899,
    }}
    for cls in (VideoSaver, ArticleSaver, BangumiSaver):
        obj = SimpleNamespace(resource_id="4741185", raw_data=raw)
        up = cls(saver, obj)._up()
        assert up["uid"] == 39088 and up["name"] == "UP主"
        assert up["contribute_count"] == 137
        assert up["following_count"] == 43
        assert up["fan_count"] == 286899


def test_video_saver_contract_and_index(tmp_path, monkeypatch):
    acer = make_acer(tmp_path)
    cover = make_png(tmp_path, "video.png")
    video = AcVideo(acer, 4741185, data={
        "title": "测试视频", "coverUrl": str(cover), "description": "简介",
        "tagList": ["标签"], "createTimeMillis": 1780000000000, "duration": 123,
        "viewCount": 10, "likeCount": 2, "commentCountRealValue": 3,
        "user": {"id": 39088, "name": "UP主"},
        "videoList": [{"id": 4741185, "title": "P1", "duration": 123}],
    })
    video.video = lambda index: FakeVideoItem(4741185, [{"position": 1200, "body": "弹幕", "mode": 1, "color": 16777215, "size": 25}])
    video.comment = lambda: make_comments()
    import acfunsdk.saver.download as dl
    def fake_m3u8(ffmpeg, url, dest, **kwargs):
        Path(dest).parent.mkdir(parents=True, exist_ok=True)
        Path(dest).write_bytes(b"fake-mp4")
        return Path(dest)
    monkeypatch.setattr(dl, "download_m3u8", fake_m3u8)
    saver = AcSaver(acer, tmp_path / "save", SaverConfig(include_scenes=False))
    result = saver.get_saver(video).save_all()
    assert result.ok and result.status == "ok"
    root = saver.root
    detail = library.read_json(root / result.detail)
    _validate_detail(detail)
    assert detail["schema"] == 1 and detail["type"] == "video"
    assert detail["title"] == "测试视频" and detail["cover"].endswith(".png")
    assert detail["parts"][0]["video"]["path"].endswith(".mp4")
    assert detail["parts"][0]["danmaku"].endswith(".0.danmaku.json")
    assert detail["comments"].endswith(".comments.json")
    assert detail["members"]["39088"]["name"] == "UP主"
    index = library.load_index(root)
    assert index["counts"]["video"] == 1
    shard = library.load_shard(root, "video")
    assert shard["items"][0]["id"] == "4741185"
    assert shard["items"][0]["summary"]["parts"] == 1
    assert shard["items"][0]["summary"]["danmaku"] == 1
    assert library.verify(root)["ok"] is True


def test_bangumi_article_moment_member_savers(tmp_path, monkeypatch):
    acer = make_acer(tmp_path)
    img = make_png(tmp_path, "img.png")
    import acfunsdk.saver.download as dl
    monkeypatch.setattr(dl, "download_m3u8", lambda ffmpeg, url, dest, **kw: (Path(dest).write_bytes(b"mp4"), Path(dest))[1])
    saver = AcSaver(acer, tmp_path / "save", SaverConfig(include_scenes=False))

    bangumi = AcBangumi(acer, 6147910, data={
        "data": {"bangumiTitle": "测试番剧", "bangumiCoverImageH": str(img),
                 "user": {"id": 1, "name": "作者"}, "playCount": 9, "bangumiLikeCount": 2,
                 "commentCount": 4},
        "list": {"items": [{"videoId": 123456, "episodeName": "第1话"}]},
    })
    bangumi.video = lambda index: FakeVideoItem(123456, [])
    bangumi.comment = lambda: FakeComments()
    result = saver.get_saver(bangumi).save_all()
    assert result.ok and result.type == "bangumi"
    _validate_detail(library.read_json(saver.root / result.detail))

    article = AcArticle(acer, 37416587, data={
        "contentTitle": "测试文章", "coverUrl": str(img), "user": {"id": 1, "name": "作者"},
        "tagList": ["测试"], "createTimeMillis": 1780000000000, "viewCount": 5,
        "parts": [{"content": "[b]正文[/b][img]" + str(img) + "[/img]"}],
    })
    article.comment = lambda: make_comments()
    result = saver.get_saver(article).save_all()
    assert result.ok and result.type == "article"
    detail = library.read_json(saver.root / result.detail)
    _validate_detail(detail)
    assert detail["meta"]["tags"] == ["测试"]
    assert "<strong>正文</strong>" in detail["content"]["html"]
    assert "/media/article/37416587/" in detail["content"]["html"]
    assert detail["images"] and detail["images"][0].startswith("article/37416587/")

    moment = AcMoment(acer, 2797962, data={
        "replaceUbbText": "动态正文", "imgs": [str(img)], "user": {"id": 2, "name": "作者"},
        "postTime": 1780000000000, "likeCount": 1,
    })
    moment.comment = lambda: FakeComments()
    result = saver.get_saver(moment).save_all()
    assert result.ok and result.type == "moment"
    detail = library.read_json(saver.root / result.detail)
    _validate_detail(detail)
    assert "动态正文" in detail["content"]["text"]
    assert detail["images"] and "/media/" in detail["content"]["html"]

    up = AcUp(acer, 39088, up_data={"userName": "UP主", "headUrl": str(img), "signature": "签名"})
    up.video = lambda page=1, limit=10: [SimpleNamespace(resource_id=4741185, title="视频", cover=str(img), referer="https://www.acfun.cn/v/ac4741185")]
    up.article = lambda page=1, limit=10: []
    up.album = lambda page=1, limit=10: []
    result = saver.get_saver(up).save_all()
    assert result.ok and result.type == "member"
    detail = library.read_json(saver.root / result.detail)
    _validate_detail(detail)
    assert detail["member"]["name"] == "UP主" and detail["member"]["avatar"].endswith(".png")
    assert detail["contributions"]["video"][0]["id"] == "4741185"
    assert detail["contributions"]["video"][0]["cover"].startswith("member/39088/contrib_video_0.")
    assert detail["title"] == "UP主"
    assert library.verify(saver.root)["ok"] is True


def test_live_saver_sessions(tmp_path):
    acer = make_acer(tmp_path)
    img = make_png(tmp_path, "live.png")
    up = AcLiveUp(acer, 12345, data={"title": "房间", "user": {"name": "主播"}, "coverUrls": [str(img)]})
    up.live = SimpleNamespace(is_open=True, raw_data={"liveStartTime": 1790000000000}, title="直播中")
    up.up = lambda: SimpleNamespace(avatar=str(img))
    saver = AcSaver(acer, tmp_path / "save", SaverConfig())
    result = saver.get_saver(up).save_all()
    assert result.ok and result.type == "live"
    detail = library.read_json(saver.root / result.detail)
    _validate_detail(detail)
    assert detail["live"]["uid"] == 12345 and detail["live"]["name"] == "主播"
    assert detail["live"]["sessions"][0]["id"].startswith("12345_")
    assert library.verify(saver.root)["ok"] is True


def test_missing_saver_runtime_error_and_lazy_loading(tmp_path):
    client = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, json={})))
    acer = Acer._from_parts(client, config={})
    assert acer.saver is None and acer.acsaver is None
    video = AcVideo(acer, 1, data={"videoList": []})
    with pytest.raises(RuntimeError, match="未配置保存目录"):
        video.save_all()
    up = AcUp(acer, 1, up_data={})
    with pytest.raises(RuntimeError, match="未配置保存目录"):
        up.save_all()
    live = AcLiveUp(acer, 1, data={})
    with pytest.raises(RuntimeError, match="未配置保存目录"):
        live.save_all()
    acer.close()

    import subprocess
    code = (
        "import sys, acfunsdk; "
        "assert 'acfunsdk.saver' not in sys.modules; "
        "assert 'acfunsdk.ws' not in sys.modules; "
        "from acfunsdk import Acer; "
        "from acfunsdk.saver import AcSaver; "
        "print('ok')"
    )
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert out.returncode == 0, out.stderr


def test_saver_path_aliases_and_legacy_detection(tmp_path):
    client = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, json={})))
    root = tmp_path / "save"
    acer = Acer._from_parts(client, config={"saver_path": str(root), "acsaver_path": str(root)})
    assert acer.saver is not None and acer.acsaver is acer.saver
    assert (root / "data" / "index.json").is_file()
    acer.close()
    with pytest.raises(ValueError):
        Acer._from_parts(client, config={"saver_path": str(tmp_path / "a"), "acsaver_path": str(tmp_path / "b")})
    old = tmp_path / "old"
    old.mkdir()
    (old / "data.js").write_text("var LOADED = {};", encoding="utf-8")
    acer2 = Acer._from_parts(client, config={"saver_path": str(old)})
    with pytest.raises(RuntimeError, match="旧 acsaver"):
        _ = acer2.saver
    assert not (old / "data").exists()
    client.close()


def test_ffmpeg_missing_and_partial_failure(tmp_path, monkeypatch):
    acer = make_acer(tmp_path)
    img = make_png(tmp_path)
    video = AcVideo(acer, 2, data={"title": "v", "videoList": [{"id": 2, "title": "P1"}], "coverUrl": str(img)})
    video.video = lambda i: FakeVideoItem(2, [])
    video.comment = lambda: FakeComments()
    saver = AcSaver(acer, tmp_path / "save", SaverConfig(ffmpeg=str(tmp_path / "no-ffmpeg.exe"), include_scenes=False))
    with pytest.raises(FfmpegNotFoundError):
        saver.get_saver(video).save_all()
    assert not (saver.root / "data" / "video" / "2.json").exists()

    saver2 = AcSaver(acer, tmp_path / "save2", SaverConfig(include_scenes=False))
    import acfunsdk.saver.download as dl
    def fail_m3u8(*args, **kwargs):
        raise SaverError("download failed")
    monkeypatch.setattr(dl, "download_m3u8", fail_m3u8)
    with pytest.raises(SavePartialError) as exc:
        saver2.get_saver(video).save_all()
    assert exc.value.result is not None and exc.value.result.status == "partial"
    detail = library.read_json(saver2.root / exc.value.result.detail)
    assert detail["status"] == "partial" and detail["parts"][0]["status"] == "failed"




def test_scenes_and_verify_detects_missing_files(tmp_path, monkeypatch):
    acer = make_acer(tmp_path)
    img = make_png(tmp_path, "cover.png")
    sprite = make_png(tmp_path, "sprite.png")
    video = AcVideo(acer, 9, data={"title": "s", "coverUrl": str(img), "user": {"id": 1, "name": "UP"},
                                   "videoList": [{"id": 9, "title": "P1"}]})
    item = FakeVideoItem(9, [])
    item.scenes = {"sprite_images": [str(sprite)],
                   "pos": [["00:00:00.000", "00:00:05.000", "0,0,160,90", 0]]}
    video.video = lambda index: item
    video.comment = lambda: FakeComments()
    import acfunsdk.saver.download as dl
    monkeypatch.setattr(dl, "download_m3u8", lambda ffmpeg, url, dest, **kw: (Path(dest).write_bytes(b"mp4"), Path(dest))[1])
    saver = AcSaver(acer, tmp_path / "save", SaverConfig(include_scenes=True))
    result = saver.get_saver(video).save_all()
    detail = library.read_json(saver.root / result.detail)
    scenes = detail["parts"][0]["scenes"]
    assert scenes and scenes["sprite"].endswith(".png") and scenes["vtt"].endswith(".vtt")
    assert (saver.root / scenes["sprite"]).is_file() and (saver.root / scenes["vtt"]).is_file()
    assert "#xywh=0,0,160,90" in (saver.root / scenes["vtt"]).read_text(encoding="utf-8")
    assert library.verify(saver.root)["ok"] is True
    (saver.root / scenes["sprite"]).unlink()
    report = library.verify(saver.root)
    assert report["ok"] is False and any("scenes.sprite" in e for e in report["errors"])


def test_acsaver_get_and_resource(tmp_path):
    acer = FakeAcer()
    video = AcVideo(acer, 5, data={"title": "v", "videoList": []})
    acer.get = lambda url: video
    acer.acfun = SimpleNamespace(resource=lambda rtype, rid: video)
    saver = AcSaver(acer, tmp_path / "save", SaverConfig())
    assert saver.get("https://www.acfun.cn/v/ac5").rtype == "video"
    assert saver.resource(2, 5).rtype == "video"
    assert saver.get_saver(SimpleNamespace()) is None




def test_force_false_skips_ready_parts_and_lock_serializes(tmp_path, monkeypatch):
    acer = make_acer(tmp_path)
    img = make_png(tmp_path)
    calls = []
    def make_video():
        video = AcVideo(acer, 77, data={"title": "v", "coverUrl": str(img), "user": {"id": 1, "name": "UP"},
                                        "videoList": [{"id": 77, "title": "P1"}]})
        def get_item(index):
            calls.append(index)
            return FakeVideoItem(77, [])
        video.video = get_item
        video.comment = lambda: FakeComments()
        return video
    video = make_video()
    import acfunsdk.saver.download as dl
    def fake_m3u8(ffmpeg, url, dest, **kwargs):
        Path(dest).parent.mkdir(parents=True, exist_ok=True)
        Path(dest).write_bytes(b"mp4")
        return Path(dest)
    monkeypatch.setattr(dl, "download_m3u8", fake_m3u8)
    saver = AcSaver(acer, tmp_path / "save", SaverConfig(include_comments=False, include_scenes=False))
    first = saver.get_saver(video).save_all()
    assert first.ok and calls == [0]
    # 第二次：成功分 P 直接复用，不再访问 video()
    video2 = make_video()
    video2.video = lambda index: (_ for _ in ()).throw(AssertionError("should skip ready part"))
    second = saver.get_saver(video2).save_all()
    assert second.ok and second.status == "ok"
    assert library.verify(saver.root)["ok"] is True
    # 并发保存同一内容：写锁串行化，不应损坏
    errors = []
    def worker():
        try:
            v = make_video()
            saver.get_saver(v).save_all()
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)
    threads = [threading.Thread(target=worker) for _ in range(3)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors
    assert library.verify(saver.root)["ok"] is True


def test_comment_total_from_api_and_prefilled_video_parts(tmp_path):
    acer = make_acer(tmp_path)
    img = make_png(tmp_path)
    comments = FakeComments(root=[{"commentId": 1, "userId": 2, "userName": "u", "content": "hi",
                                  "timestamp": 1790000000000}])
    comments.total = 99
    video = AcVideo(acer, 88, data={"title": "v", "coverUrl": str(img), "user": {"id": 1, "name": "UP"}})
    video.comment = lambda: comments
    def ensure_loaded():
        video.raw_data["videoList"] = [{"id": 88, "title": "P1"}, {"id": 89, "title": "P2"}]
    video._ensure_loaded = ensure_loaded
    saver = AcSaver(acer, tmp_path / "save", SaverConfig(include_video=False, include_danmaku=False,
                                                          include_scenes=False))
    result = saver.get_saver(video).save_all()
    assert result.ok
    detail = library.read_json(saver.root / result.detail)
    assert len(detail["parts"]) == 2
    comments_data = library.read_json(saver.root / detail["comments"])
    assert comments_data["total"] == 99
    assert comments_data["root"][0]["time"] == 1790000000




def test_verify_reports_bad_json_refs_and_bad_counts(tmp_path):
    root = tmp_path / "save"
    library.ensure_layout(root)
    (root / "data" / "article" / "1.comments.json").write_text("{bad json", encoding="utf-8")
    detail = {"schema": 1, "type": "article", "id": "1", "saved_at": 1790000000,
              "title": "t", "url": "", "status": "ok", "raw": None,
              "comments": "data/article/1.comments.json", "up": None, "cover": None,
              "members": {}, "meta": {"publish_time": 0, "tags": [], "view_count": 0},
              "content": {"format": "html", "html": "", "text": ""}, "images": []}
    library.write_detail(root, detail)
    index = library.read_json(root / "data" / "index.json")
    index["counts"]["article"] = "bad"
    library.atomic_write_json(root / "data" / "index.json", index)
    shard = library.read_json(root / "data" / "index" / "article.json")
    shard["schema"] = 2
    library.atomic_write_json(root / "data" / "index" / "article.json", shard)
    report = library.verify(root)
    assert report["ok"] is False
    joined = "\n".join(report["errors"])
    assert "分片 schema" in joined
    assert "counts[article]" in joined
    assert "读取 JSON 失败" in joined




def test_accomment_records_comment_count():
    from acfunsdk.page.comment import AcComment
    ac = AcComment(SimpleNamespace(), 3, 1, main=SimpleNamespace(referer="https://www.acfun.cn/a/ac1"))
    ac._get_data = lambda page=1, api_name="comment": {
        "result": 0, "commentCount": 61, "totalPage": 1, "curPage": 1,
        "hotComments": [], "rootComments": [], "subCommentsMap": {},
    }
    ac.get_all_comments(max_pages=1)
    assert ac.total == 61


def test_concurrent_writes_rebuild_and_verify(tmp_path):
    root = tmp_path / "save"
    library.ensure_layout(root)
    errors = []
    def worker(n):
        try:
            for i in range(5):
                rid = f"{n}-{i}"
                detail = {"schema": 1, "type": "article", "id": rid, "saved_at": 1790000000 + i,
                          "title": rid, "url": "", "status": "ok", "raw": None, "comments": None,
                          "up": None, "cover": None, "members": {},
                          "meta": {"publish_time": 0, "tags": [], "view_count": 0},
                          "content": {"format": "html", "html": "", "text": ""}, "images": []}
                library.write_detail(root, detail)
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)
    threads = [threading.Thread(target=worker, args=(n,)) for n in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors
    index = library.load_index(root)
    assert index["counts"]["article"] == 20
    assert library.verify(root)["ok"] is True
    # 删除分片/索引后可重建
    (root / "data" / "index.json").unlink()
    (root / "data" / "index" / "article.json").unlink()
    report = library.rebuild_index(root)
    assert report["ok"] and report["counts"]["article"] == 20
    assert library.verify(root)["ok"] is True


def _avatar_acer(tmp_path, requested=None, fail=False):
    def handler(request):
        url = str(request.url)
        if requested is not None:
            requested.append(url)
        if fail or "imgs.aixifan.com" not in url:
            return httpx.Response(500)
        return httpx.Response(200, content=PNG, headers={"Content-Type": "image/png"})
    client = httpx.Client(transport=httpx.MockTransport(handler))
    return Acer._from_parts(client, config={"saver_path": str(tmp_path / "save")})


def _avatar_comment(uid=7, url="https://imgs.aixifan.com/style/image/201907/abc.jpg"):
    return {
        "commentId": 11, "userId": uid, "userName": "评论用户", "content": "hello",
        "postTime": 1790000000000, "likeCount": 0, "replyCount": 0,
        "userHeadImgInfo": {"thumbnailImageCdnUrl": url},
    }


def test_comment_avatar_thumb_url_rules():
    from acfunsdk.saver.avatars import comment_avatar_thumb_url
    assert comment_avatar_thumb_url("https://imgs.aixifan.com/style/image/a.jpg") == (
        "https://imgs.aixifan.com/style/image/a.jpg?imageView2/1/w/80/h/80")
    assert comment_avatar_thumb_url("https://imgs.aixifan.com/a.jpg?imageslim") == (
        "https://imgs.aixifan.com/a.jpg?imageslim&imageView2/1/w/80/h/80")
    assert comment_avatar_thumb_url("https://imgs.aixifan.com/a.jpg?imageView2/1/w/100/h/100") == (
        "https://imgs.aixifan.com/a.jpg?imageView2/1/w/100/h/100")
    assert comment_avatar_thumb_url("http://thirdqq.qlogo.cn/g?b=oidb&k=x") == "http://thirdqq.qlogo.cn/g?b=oidb&k=x"


def test_save_comments_downloads_local_avatar_thumbnails(tmp_path):
    from acfunsdk.saver.video import VideoSaver
    requested = []
    acer = _avatar_acer(tmp_path, requested=requested)
    saver = AcSaver(acer, tmp_path / "save", SaverConfig(include_comment_avatars=True))
    vs = VideoSaver(saver, SimpleNamespace(resource_id="4741185", raw_data={}))
    comments = FakeComments(root=[_avatar_comment()])
    rel = vs.save_comments(comments)
    data = library.read_json(saver.root / rel)
    user = data["root"][0]["user"]
    assert user["avatar"] == "member/7/avatar.png"
    assert user["avatar_url"] == "https://imgs.aixifan.com/style/image/201907/abc.jpg"
    assert (saver.root / "member/7/avatar.png").read_bytes() == PNG
    assert len(requested) == 1 and "imageView2/1/w/80/h/80" in requested[0]
    # 再次保存复用已有本地头像，不重复请求
    vs.save_comments(comments)
    assert len(requested) == 1


def test_save_comments_avatar_can_be_disabled_or_fail_soft(tmp_path):
    from acfunsdk.saver.video import VideoSaver
    requested = []
    acer = _avatar_acer(tmp_path, requested=requested)
    # 默认（include_comment_avatars=False）不下载评论头像
    saver = AcSaver(acer, tmp_path / "save", SaverConfig())
    vs = VideoSaver(saver, SimpleNamespace(resource_id="4741186", raw_data={}))
    rel = vs.save_comments(FakeComments(root=[_avatar_comment()]))
    assert requested == []
    assert library.read_json(saver.root / rel)["root"][0]["user"]["avatar"] is None

    failing = _avatar_acer(tmp_path, fail=True)
    saver2 = AcSaver(failing, tmp_path / "save2", SaverConfig(include_comment_avatars=True))
    vs2 = VideoSaver(saver2, SimpleNamespace(resource_id="4741187", raw_data={}))
    rel2 = vs2.save_comments(FakeComments(root=[_avatar_comment()]))
    data = library.read_json(saver2.root / rel2)
    assert data["root"][0]["user"]["avatar"] is None
    assert any("评论头像保存失败" in w for w in vs2.warnings)


def test_backfill_comment_avatars(tmp_path):
    from acfunsdk.saver.avatars import backfill_comment_avatars
    root = tmp_path / "lib"
    path = root / "data" / "video" / "1.comments.json"
    path.parent.mkdir(parents=True)
    payload = {"schema": 1, "type": "video", "id": "1", "total": 1,
               "hot": [], "root": [{"id": "11", "parent_id": None,
                   "user": {"uid": 7, "name": "评论用户", "avatar": None,
                            "avatar_url": "https://imgs.aixifan.com/style/image/201907/abc.jpg"},
                   "content": "hi", "html": "hi", "time": 1, "like_count": 0, "reply_count": 0}],
               "sub": {}}
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    requested = []
    acer = _avatar_acer(tmp_path, requested=requested)
    report = backfill_comment_avatars(root, acer=acer, workers=2)
    assert report["ok"] and report["users"] == 1 and report["downloaded"] == 1
    assert report["updated_entries"] == 1 and report["files_updated"] == 1
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["root"][0]["user"]["avatar"] == "member/7/avatar.png"
    assert (root / "member/7/avatar.png").read_bytes() == PNG
    assert len(requested) == 1
    # 幂等：第二次全部复用本地文件，不再联网
    report2 = backfill_comment_avatars(root, acer=acer, workers=2)
    assert report2["existing"] == 1 and report2["downloaded"] == 0 and report2["updated_entries"] == 0
    assert len(requested) == 1
    # dry-run 不写文件、不下载
    root2 = tmp_path / "lib2"
    path2 = root2 / "data" / "video" / "1.comments.json"
    path2.parent.mkdir(parents=True)
    path2.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    dry = backfill_comment_avatars(root2, acer=acer, dry_run=True)
    assert dry["would_download"] == 1 and not (root2 / "member").exists()
    assert json.loads(path2.read_text(encoding="utf-8"))["root"][0]["user"]["avatar"] is None


def test_content_save_stores_up_avatar_shared_by_uid(tmp_path, monkeypatch):
    from acfunsdk.saver.article import ArticleSaver
    from acfunsdk.saver.bangumi import BangumiSaver
    from acfunsdk.saver.moment import MomentSaver
    import acfunsdk.saver.download as dl
    monkeypatch.setattr(dl, "download_m3u8", lambda ffmpeg, url, dest, **kw: (Path(dest).write_bytes(b"mp4"), Path(dest))[1])
    requested = []
    acer = _avatar_acer(tmp_path, requested=requested)
    head = "https://imgs.aixifan.com/style/image/201907/up.jpg"
    video = AcVideo(acer, 4741185, data={
        "title": "测试视频", "coverUrl": None, "description": "", "tagList": [],
        "createTimeMillis": 1780000000000, "viewCount": 1,
        "user": {"id": 39088, "name": "UP", "headUrl": head,
                 "avatarImage": "https://imgs.aixifan.com/frame-only.gif"},
        "videoList": [{"id": 4741185, "title": "P1"}],
    })
    video.video = lambda index: FakeVideoItem(4741185, [])
    video.comment = lambda: FakeComments()
    saver = AcSaver(acer, tmp_path / "save", SaverConfig(include_scenes=False))
    result = saver.get_saver(video).save_all()
    assert result.ok and result.status == "ok"
    detail = library.read_json(saver.root / result.detail)
    assert detail["members"]["39088"]["avatar"] == "member/39088/avatar.png"
    assert (saver.root / "member/39088/avatar.png").read_bytes() == PNG
    assert requested == [head]  # 保存的是 headUrl 头像，而不是 avatarImage 头像框
    # 同一 uid 再次保存其他内容：复用已有 member/<uid>/avatar.*，不重复下载
    video2 = AcVideo(acer, 4741186, data={
        "title": "第二个视频", "coverUrl": None, "description": "", "tagList": [],
        "createTimeMillis": 1780000000000, "viewCount": 1,
        "user": {"id": 39088, "name": "UP", "headUrl": head},
        "videoList": [{"id": 4741186, "title": "P1"}],
    })
    video2.video = lambda index: FakeVideoItem(4741186, [])
    video2.comment = lambda: FakeComments()
    result2 = saver.get_saver(video2).save_all()
    assert result2.ok
    detail2 = library.read_json(saver.root / result2.detail)
    assert detail2["members"]["39088"]["avatar"] == "member/39088/avatar.png"
    assert len(requested) == 1

    # 其他内容类型的 raw 头像字段提取：article/moment 用 raw.user，bangumi 用 raw.data.user
    class _Obj:
        def __init__(self, raw):
            self.resource_id = "1"
            self.raw_data = raw
    saver2 = AcSaver(acer, tmp_path / "save3", SaverConfig())
    a = ArticleSaver(saver2, _Obj({"user": {"id": 1, "name": "a", "headUrl": head}}))
    assert a._raw_user_avatar_url() == head
    b = BangumiSaver(saver2, _Obj({"data": {"user": {"id": 2, "name": "b", "headUrl": head}}}))
    assert b._raw_user_avatar_url() == head
    m = MomentSaver(saver2, _Obj({"user": {"id": 3, "name": "m", "userHeadImgInfo": {
        "thumbnailImage": {"cdnUrls": [{"url": head}]}}}}))
    assert m._raw_user_avatar_url() == head
    frame_only = MomentSaver(saver2, _Obj({"user": {"id": 4, "name": "f",
        "avatarImage": "https://imgs.aixifan.com/frame-only.gif"}}))
    assert frame_only._raw_user_avatar_url() is None


def test_comment_entry_keeps_avatar_frame_fields(tmp_path):
    from acfunsdk.saver.video import VideoSaver
    saver = AcSaver(make_acer(tmp_path), tmp_path / "save", SaverConfig())
    vs = VideoSaver(saver, SimpleNamespace(resource_id="1", raw_data={}))
    entry = vs._comment_entry({
        "commentId": 1, "userId": 7, "userName": "u", "content": "hi",
        "avatarFrame": 1395,
        "avatarFrameImgInfo": {"thumbnailImage": {"cdnUrls": [{"url": "https://imgs.aixifan.com/frame.gif"}]}},
    })
    assert entry["user"]["avatar_frame"] == 1395
    assert entry["user"]["avatar_frame_url"] == "https://imgs.aixifan.com/frame.gif"
    no_frame = vs._comment_entry({"commentId": 2, "userId": 8, "userName": "v", "content": "x", "avatarFrame": 0})
    assert "avatar_frame" not in no_frame["user"] and "avatar_frame_url" not in no_frame["user"]
    pc_pref = vs._comment_entry({"commentId": 3, "userId": 9, "userName": "w", "content": "y",
                                 "avatarFrame": 396, "avatarFramePcImg": "https://imgs.aixifan.com/pc.gif"})
    assert pc_pref["user"]["avatar_frame_url"] == "https://imgs.aixifan.com/pc.gif"
