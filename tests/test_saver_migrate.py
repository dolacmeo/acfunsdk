# coding=utf-8
"""旧 acsaver 0.1.5 保存库迁移测试。"""
from __future__ import annotations

import base64
import json
from pathlib import Path

import pytest

from acfunsdk.saver import library
from acfunsdk.saver.errors import SaverError
from acfunsdk.saver.migrate import migrate, parse_js_object

PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
)


def _write(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(data, (dict, list)):
        path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    elif isinstance(data, bytes):
        path.write_bytes(data)
    else:
        path.write_text(str(data), encoding="utf-8")


def build_legacy(root: Path) -> None:
    _write(root / "data.js", """// legacy index
var LOADED = {
  "video": {"4741185": {"title": "旧视频", "savedAt": 1790000000, "user": {"id": 39088, "name": "UP主"}}},
  "article": {"37416587": {"title": "旧文章", "savedAt": 1790000000}},
  "member": {"39088": {"title": "UP主", "savedAt": 1790000000}},
  "live": {"12345": {"title": "旧直播", "savedAt": 1790000000}},
};""")
    _write(root / "video" / "4741185" / "data" / "raw.json", {
        "title": "旧视频", "description": "desc", "viewCount": 10, "createTime": 1780000000000,
        "user": {"id": 39088, "name": "UP主"},
    })
    _write(root / "video" / "4741185" / "cover._", PNG)
    _write(root / "video" / "4741185" / "4741185.mp4", b"video-bytes")
    _write(root / "video" / "4741185" / "4741185_2.mp4", b"video-bytes-2")
    _write(root / "video" / "4741185" / "data" / "4741185.0.danmaku.json", [
        {"position": 1000, "body": "hi", "mode": 1, "color": 16777215, "size": 25},
    ])
    _write(root / "video" / "4741185" / "data" / "4741185.1.danmaku.json", [
        {"position": 2000, "body": "hi1", "mode": 1, "color": 16777215, "size": 25},
    ])
    _write(root / "bangumi" / "6147910" / "data" / "raw.json", {
        "bangumiTitle": "旧番剧", "bangumiDesc": "desc", "playCount": 7,
    })
    _write(root / "bangumi" / "6147910" / "cover.jpg", PNG)
    _write(root / "bangumi" / "6147910" / "123456.mp4", b"ep-bytes")
    _write(root / "article" / "37416587" / "data" / "raw.json", {
        "contentTitle": "旧文章", "content": "<p>正文</p>", "viewCount": 5,
    })
    _write(root / "moment" / "2797962" / "data" / "raw.json", {
        "replaceUbbText": "动态", "content": "动态", "user": {"id": 1, "name": "UP"},
    })
    _write(root / "moment" / "2797962" / "img_0.jpg", PNG)
    _write(root / "live" / "12345" / "data" / "raw.json", {
        "title": "旧直播", "user": {"name": "主播"},
    })
    _write(root / "live" / "12345" / "cover.jpg", PNG)
    _write(root / "live" / "12345" / "12345_1790000000.mp4", b"live-bytes")
    _write(root / "live" / "12345" / "12345_1790000000.danmaku.json", [
        {"position": 500, "body": "live hi"},
    ])
    _write(root / "member" / "39088" / "data" / "raw.json", {
        "userName": "UP主", "signature": "sig",
    })
    _write(root / "member" / "39088_avatar", PNG)


def test_parse_js_object_with_comments_and_trailing_comma(tmp_path):
    path = tmp_path / "x.js"
    path.write_text("var LOADED = {\n // c\n \"a\": 1,\n /* b */ \"b\": \"http://x\",\n};", encoding="utf-8")
    assert parse_js_object(path) == {"a": 1, "b": "http://x"}


def test_migrate_dry_run_and_real(tmp_path):
    old = tmp_path / "old"
    new = tmp_path / "new"
    build_legacy(old)
    report = migrate(old, new, dry_run=True)
    assert report["migrated"] == 6 and not new.exists()
    assert not (new / "data" / "index.json").exists()

    report = migrate(old, new)
    assert report["migrated"] == 6 and report["conflicts"] == 0
    assert (new / "data" / "index.json").is_file()
    assert (new / "video" / "4741185" / "cover.png").is_file()
    assert not (new / "video" / "4741185" / "cover._").exists()
    detail = library.read_json(new / "data" / "video" / "4741185.json")
    assert detail["title"] == "旧视频" and detail["cover"].endswith("cover.png")
    assert detail["parts"][0]["video"]["path"].endswith(".mp4")
    assert detail["parts"][0]["danmaku"].endswith(".0.danmaku.json")
    assert len(detail["parts"]) == 2
    danmaku = library.read_json(new / detail["parts"][0]["danmaku"])
    assert danmaku["items"][0]["text"] == "hi"
    assert detail["parts"][1]["danmaku"].endswith(".1.danmaku.json")
    assert library.read_json(new / detail["parts"][1]["danmaku"])["items"][0]["text"] == "hi1"
    article = library.read_json(new / "data" / "article" / "37416587.json")
    assert "正文" in article["content"]["text"]
    moment = library.read_json(new / "data" / "moment" / "2797962.json")
    assert moment["images"] and moment["content"]["text"]
    live = library.read_json(new / "data" / "live" / "12345.json")
    assert live["live"]["sessions"][0]["recording"]["path"].endswith(".mp4")
    live_dm = live["live"]["sessions"][0]["danmaku"]
    assert live_dm and live_dm.endswith("12345_1790000000.danmaku.json")
    assert library.read_json(new / live_dm)["items"][0]["text"] == "live hi"
    member = library.read_json(new / "data" / "member" / "39088.json")
    assert member["member"]["avatar"].endswith("avatar.png")
    index = library.load_index(new)
    assert index["counts"] == {"video": 1, "bangumi": 1, "article": 1, "moment": 1, "live": 1, "member": 1}
    assert library.verify(new)["ok"] is True, library.verify(new)["errors"]

    before = {p.relative_to(new): p.read_bytes() for p in new.rglob("*") if p.is_file()}
    report2 = migrate(old, new)
    assert report2["conflicts"] == 0
    after = {p.relative_to(new): p.read_bytes() for p in new.rglob("*") if p.is_file()}
    for rel, data in before.items():
        if rel.as_posix().endswith(".saver-migrated") or rel.as_posix().endswith("index.json") or rel.as_posix().startswith("data/index/"):
            continue
        assert after[rel] == data


def test_migrate_conflict_force_and_move(tmp_path):
    old = tmp_path / "old"
    new = tmp_path / "new"
    build_legacy(old)
    migrate(old, new)
    target = new / "video" / "4741185" / "4741185.mp4"
    target.write_bytes(b"changed")
    report = migrate(old, new)
    assert report["conflicts"] >= 1
    assert target.read_bytes() == b"changed"
    report = migrate(old, new, force=True)
    assert report["conflicts"] == 0
    assert target.read_bytes() == b"video-bytes"

    old2 = tmp_path / "old2"
    new2 = tmp_path / "new2"
    build_legacy(old2)
    migrate(old2, new2, move=True)
    assert not (old2 / "video" / "4741185" / "4741185.mp4").exists()
    assert (new2 / "video" / "4741185" / "4741185.mp4").is_file()
    # 目标已存在同哈希文件时，--move 也应删除对应源文件
    old3 = tmp_path / "old3"
    new3 = tmp_path / "new3"
    build_legacy(old3)
    (new3 / "video" / "4741185").mkdir(parents=True)
    (new3 / "video" / "4741185" / "4741185.mp4").write_bytes(b"video-bytes")
    migrate(old3, new3, move=True)
    assert not (old3 / "video" / "4741185" / "4741185.mp4").exists()
    assert not (old3 / "data.js").exists()


def test_migrate_rejects_in_place(tmp_path):
    old = tmp_path / "old"
    build_legacy(old)
    with pytest.raises(SaverError):
        migrate(old, old)
    with pytest.raises(SaverError):
        migrate(old, old / "sub")
