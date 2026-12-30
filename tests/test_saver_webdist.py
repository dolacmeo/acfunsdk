# coding=utf-8
"""前端产物同步测试：manifest/zip 校验与原子安装。"""
from __future__ import annotations

import hashlib
import io
import json
import zipfile
from pathlib import Path

import pytest

from acfunsdk.saver import SaverConfig, WebAssetsError
from acfunsdk.saver.webdist import resolve_web_dir, sync_web


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _make_manifest(tmp_path: Path, *, schema: int = 1, tamper_hash: bool = False,
                   zip_slip: bool = False) -> Path:
    tmp_path.mkdir(parents=True, exist_ok=True)
    files = {
        "index.html": b"<!doctype html><div id=app></div>",
        "assets/app.js": b"console.log(1)",
    }
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for rel, data in files.items():
            zf.writestr(rel, data)
        if zip_slip:
            zf.writestr("../evil.txt", b"evil")
    archive = tmp_path / "web-v1.0.0.zip"
    archive.write_bytes(buf.getvalue())
    manifest = {
        "name": "acsaver-ui", "version": "1.0.0", "schema": schema, "entry": "index.html",
        "files": [{"path": rel, "sha256": _sha(data), "size": len(data)} for rel, data in files.items()],
        "archive": {"url": archive.as_uri(), "sha256": _sha(buf.getvalue()), "size": len(buf.getvalue())},
    }
    if tamper_hash:
        manifest["files"][0]["sha256"] = "0" * 64
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    return manifest_path


def test_sync_web_installs_and_replaces_atomically(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    old_web = root / "web"
    old_web.mkdir()
    (old_web / "index.html").write_text("old", encoding="utf-8")
    manifest_path = _make_manifest(tmp_path)
    report = sync_web(root, SaverConfig(), manifest_url=manifest_path.as_uri())
    assert report["ok"] and report["version"] == "1.0.0"
    assert (root / "web" / "index.html").read_text(encoding="utf-8").startswith("<!doctype")
    assert (root / "web" / "assets" / "app.js").is_file()
    assert (root / "web" / ".version").is_file()
    assert not list(root.glob(".web.staging.*"))
    assert not list(root.glob(".web.old.*"))
    assert resolve_web_dir(root, SaverConfig()) == (root / "web").resolve()


def test_sync_web_rejects_bad_manifest_and_keeps_old(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    (root / "web").mkdir()
    (root / "web" / "index.html").write_text("old", encoding="utf-8")
    with pytest.raises(WebAssetsError):
        sync_web(root, SaverConfig(), manifest_url=_make_manifest(tmp_path / "a").as_uri(),
                 manifest_sha256="bad")
    assert (root / "web" / "index.html").read_text(encoding="utf-8") == "old"
    with pytest.raises(WebAssetsError):
        sync_web(root, SaverConfig(), manifest_url=_make_manifest(tmp_path / "b", tamper_hash=True).as_uri())
    assert (root / "web" / "index.html").read_text(encoding="utf-8") == "old"
    with pytest.raises(WebAssetsError):
        sync_web(root, SaverConfig(), manifest_url=_make_manifest(tmp_path / "c", schema=2).as_uri())
    with pytest.raises(WebAssetsError):
        sync_web(root, SaverConfig(), manifest_url=_make_manifest(tmp_path / "d", zip_slip=True).as_uri())
    assert (root / "web" / "index.html").read_text(encoding="utf-8") == "old"
    assert not (root / "evil.txt").exists()




def test_sync_web_over_http(tmp_path):
    import http.server
    import threading
    from functools import partial
    dist = tmp_path / "serve"
    dist.mkdir()
    _make_manifest(dist)
    # manifest 的 archive url 指向 file://；HTTP 清单本身也能下载
    handler = partial(http.server.SimpleHTTPRequestHandler, directory=str(dist))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        root = tmp_path / "root"
        report = sync_web(root, SaverConfig(), manifest_url=f"http://127.0.0.1:{server.server_address[1]}/manifest.json")
        assert report["ok"]
        assert (root / "web" / "index.html").is_file()
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)




def test_webdist_rejects_entry_extra_and_missing_archive_hash(tmp_path):
    base = tmp_path / "m"
    manifest_path = _make_manifest(base)
    original = json.loads(manifest_path.read_text(encoding="utf-8"))
    # 1) archive 缺 sha256
    bad1 = json.loads(json.dumps(original))
    del bad1["archive"]["sha256"]
    p1 = tmp_path / "bad1.json"
    p1.write_text(json.dumps(bad1), encoding="utf-8")
    root = tmp_path / "root1"
    with pytest.raises(WebAssetsError):
        sync_web(root, SaverConfig(), manifest_url=p1.as_uri())
    # 2) entry 未列入 files
    bad2 = json.loads(json.dumps(original))
    bad2["entry"] = "not-listed.html"
    p2 = tmp_path / "bad2.json"
    p2.write_text(json.dumps(bad2), encoding="utf-8")
    with pytest.raises(WebAssetsError):
        sync_web(root, SaverConfig(), manifest_url=p2.as_uri())
    # 3) zip 含 manifest 未列出的文件
    files = {"index.html": b"<!doctype html>", "assets/app.js": b"x"}
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for rel, data in files.items():
            zf.writestr(rel, data)
        zf.writestr("extra.txt", b"evil")
    archive = tmp_path / "extra.zip"
    archive.write_bytes(buf.getvalue())
    bad3 = {
        "name": "acsaver-ui", "version": "1.0.0", "schema": 1, "entry": "index.html",
        "files": [{"path": rel, "sha256": _sha(data), "size": len(data)} for rel, data in files.items()],
        "archive": {"url": archive.as_uri(), "sha256": _sha(buf.getvalue()), "size": len(buf.getvalue())},
    }
    p3 = tmp_path / "bad3.json"
    p3.write_text(json.dumps(bad3), encoding="utf-8")
    with pytest.raises(WebAssetsError):
        sync_web(root, SaverConfig(), manifest_url=p3.as_uri())


def test_recover_leftover_web_old(tmp_path):
    root = tmp_path / "root"
    old = root / ".web.old.deadbeef"
    old.mkdir(parents=True)
    (old / "index.html").write_text("recovered", encoding="utf-8")
    assert resolve_web_dir(root, SaverConfig()) == (root / "web").resolve()
    assert (root / "web" / "index.html").read_text(encoding="utf-8") == "recovered"


def test_web_path_precedence(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    local = tmp_path / "dist"
    local.mkdir()
    assert resolve_web_dir(root, SaverConfig(web_path=str(local))) == local.resolve()
    with pytest.raises(WebAssetsError):
        resolve_web_dir(root, SaverConfig(web_path=str(tmp_path / "missing")))
    assert resolve_web_dir(root, SaverConfig()) is None
