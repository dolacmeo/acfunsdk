# coding=utf-8
"""页面 save_all / Acer 懒加载 / AsyncAcer 集成测试。"""
from __future__ import annotations

import asyncio
import base64
import json
from pathlib import Path
from types import SimpleNamespace

import httpx

from acfunsdk import Acer, AsyncAcer
from acfunsdk.page.video import AcVideo
from acfunsdk.saver import library

PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
)


class FakeVideoItem:
    quality = [{"qualityType": "1080P", "width": 1920, "height": 1080}]
    danmaku = SimpleNamespace(danmaku_data=[{"position": 100, "body": "d"}])
    scenes = None
    def m3u8_url(self, quality=0, hevc=False):
        return "https://example.invalid/x.m3u8", []


def _make_video(acer, img: Path):
    video = AcVideo(acer, 4741185, data={
        "title": "集成测试", "coverUrl": str(img), "description": "",
        "tagList": [], "createTimeMillis": 1780000000000, "viewCount": 1,
        "user": {"id": 1, "name": "UP"},
        "videoList": [{"id": 4741185, "title": "P1"}],
    })
    video.video = lambda index: FakeVideoItem()
    video.comment = lambda: SimpleNamespace(
        hot_comments=[], root_comments=[], sub_comments={}, get_all_comments=lambda: None,
    )
    return video


def test_page_save_all_uses_lazy_saver(tmp_path, monkeypatch):
    img = tmp_path / "cover.png"
    img.write_bytes(PNG)
    client = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, json={})))
    acer = Acer._from_parts(client, config={"saver_path": str(tmp_path / "save")})
    video = _make_video(acer, img)
    import acfunsdk.saver.download as dl
    monkeypatch.setattr(dl, "download_m3u8", lambda ffmpeg, url, dest, **kw: (Path(dest).write_bytes(b"mp4"), Path(dest))[1])
    result = video.save_all()
    assert result.ok and result.type == "video"
    assert acer.saver is not None and acer.acsaver is acer.saver
    assert library.verify(acer.saver.root)["ok"] is True
    acer.close()


def test_saver_configured_after_page_object(tmp_path, monkeypatch):
    img = tmp_path / "cover.png"
    img.write_bytes(PNG)
    client = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, json={})))
    acer = Acer._from_parts(client, config={})
    video = _make_video(acer, img)
    assert acer.saver is None
    acer.config["saver_path"] = str(tmp_path / "save")
    import acfunsdk.saver.download as dl
    monkeypatch.setattr(dl, "download_m3u8", lambda ffmpeg, url, dest, **kw: (Path(dest).write_bytes(b"mp4"), Path(dest))[1])
    result = video.save_all()
    assert result.ok and (tmp_path / "save" / result.detail).is_file()
    acer.close()


def test_async_acer_page_object_save_all(tmp_path, monkeypatch):
    img = tmp_path / "cover.png"
    img.write_bytes(PNG)
    info = {"title": "异步视频", "coverUrl": str(img), "user": {"id": 1, "name": "UP"},
            "videoList": [{"id": 4741185, "title": "P1"}]}
    html = f"<html><script>var videoInfo = {json.dumps(info, ensure_ascii=False)};</script></html>"
    def handler(request):
        if 'login' in request.url.path or 'token' in request.url.path:
            return httpx.Response(200, json={"result": 0, "userId": "1", "acSecurity": "s", "acfun.api.visitor_st": "v"})
        if request.url.path == '/':
            return httpx.Response(200, text="<html></html>")
        return httpx.Response(200, text=html)
    sync_client = httpx.Client(transport=httpx.MockTransport(handler))
    sync_acer = Acer._from_parts(sync_client, config={"saver_path": str(tmp_path / "save")})
    async_acer = AsyncAcer(sync_acer=sync_acer, transport=httpx.MockTransport(handler))
    async def run():
        video = await async_acer.get("https://www.acfun.cn/v/ac4741185")
        assert isinstance(video, AcVideo)
        video.video = lambda index: FakeVideoItem()
        video.comment = lambda: SimpleNamespace(hot_comments=[], root_comments=[], sub_comments={}, get_all_comments=lambda: None)
        import acfunsdk.saver.download as dl
        monkeypatch.setattr(dl, "download_m3u8", lambda ffmpeg, url, dest, **kw: (Path(dest).write_bytes(b"mp4"), Path(dest))[1])
        result = video.save_all()
        assert result.ok and result.type == "video"
        await async_acer.close()
    asyncio.run(run())


def test_acer_close_closes_saver(tmp_path):
    client = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, json={})))
    acer = Acer._from_parts(client, config={"saver_path": str(tmp_path / "save")})
    saver = acer.saver
    called = []
    saver.close = lambda: called.append(True)
    acer.close()
    assert called == [True]
