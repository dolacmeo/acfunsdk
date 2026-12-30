# coding=utf-8
"""本地只读 HTTP 服务测试：路由、Range、SPA、安全、缓存。"""
from __future__ import annotations

import http.client
import json
import socket
from pathlib import Path

import pytest

from acfunsdk.saver import library
from acfunsdk.saver.core import serve_directory
from acfunsdk.saver.errors import WebAssetsError
from acfunsdk.saver.server import parse_range


def _write_fixture(tmp_path: Path):
    root = tmp_path / "root"
    library.ensure_layout(root)
    (root / "video" / "1").mkdir(parents=True)
    (root / "video" / "1" / "v.mp4").write_bytes(b"0123456789")
    (root / "video" / "1" / "secret.txt").write_text("x", encoding="utf-8")
    detail = {
        "schema": 1, "type": "video", "id": "1", "saved_at": 1790000000,
        "title": "T", "url": "", "status": "ok", "raw": None, "comments": None,
        "up": None, "cover": None, "members": {},
        "meta": {"description": "", "tags": [], "publish_time": 0, "duration_ms": 0,
                 "view_count": 0, "like_count": 0, "comment_count": 0},
        "parts": [],
    }
    library.write_detail(root, detail)
    web = tmp_path / "web"
    (web / "assets").mkdir(parents=True)
    (web / "index.html").write_text("<!doctype html><div id=app></div>", encoding="utf-8")
    (web / "assets" / "app.js").write_text("console.log(1)", encoding="utf-8")
    (web / "assets" / "index-AbCdEf12.js").write_text("console.log(2)", encoding="utf-8")
    (web / "assets" / "css").mkdir()
    (web / "assets" / "css" / "space.css").write_text("body{}", encoding="utf-8")
    return root, web


def _request(port: int, path: str, *, method: str = "GET", headers: dict | None = None,
             with_host: bool = True):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    h = {"Host": f"127.0.0.1:{port}"} if with_host else {}
    if headers:
        h.update(headers)
    if with_host:
        conn.request(method, path, headers=h)
    else:
        conn.putrequest(method, path, skip_host=True, skip_accept_encoding=True)
        for k, v in h.items():
            conn.putheader(k, v)
        conn.endheaders()
    resp = conn.getresponse()
    body = resp.read()
    status = resp.status
    resp_headers = {k.lower(): v for k, v in resp.getheaders()}
    conn.close()
    return status, resp_headers, body


def test_parse_range_cases():
    assert parse_range("bytes=0-3", 10) == (0, 3)
    assert parse_range("bytes=5-", 10) == (5, 9)
    assert parse_range("bytes=-2", 10) == (8, 9)
    assert parse_range("bytes=20-", 10) == "invalid"
    assert parse_range("bytes=0-1,3-4", 10) is None
    assert parse_range("items=0-1", 10) is None


def test_server_routes_range_and_security(tmp_path):
    root, web = _write_fixture(tmp_path)
    handle = serve_directory(root, web, port=0, background=True)
    port = handle.port
    try:
        status, headers, body = _request(port, "/")
        assert status == 200 and b"id=app" in body
        assert "content-security-policy" in headers
        assert "https://imgs.aixifan.com" in headers["content-security-policy"]
        assert headers.get("x-content-type-options") == "nosniff"

        status, headers, body = _request(port, "/data/index.json")
        assert status == 200 and json.loads(body)["schema"] == 1
        assert headers["cache-control"] == "no-cache"

        status, headers, body = _request(port, "/data/video/1.json")
        assert status == 200 and json.loads(body)["id"] == "1"
        status, _, _ = _request(port, "/data/video/missing.json")
        assert status == 404
        assert b"<html" not in _request(port, "/data/video/missing.json")[2].lower()

        status, headers, body = _request(port, "/assets/index-AbCdEf12.js")
        assert status == 200 and "immutable" in headers["cache-control"]
        # 非指纹静态资源（手写 css、原版 js）不能 immutable，必须走 ETag 重校验，否则更新后用户一直用旧缓存
        status, headers, body = _request(port, "/assets/app.js")
        assert status == 200 and headers["cache-control"] == "no-cache"
        status, headers, body = _request(port, "/assets/css/space.css")
        assert status == 200 and headers["cache-control"] == "no-cache"
        etag = headers["etag"]
        status, _, body = _request(port, "/assets/css/space.css", headers={"If-None-Match": etag})
        assert status == 304 and body == b""
        status, _, _ = _request(port, "/assets/missing", headers={"Accept": "text/html"})
        assert status == 404

        status, headers, body = _request(port, "/media/video/1/v.mp4")
        assert status == 200 and body == b"0123456789"
        assert headers.get("accept-ranges") == "bytes"
        status, headers, body = _request(port, "/media/video/1/v.mp4", headers={"Range": "bytes=2-4"})
        assert status == 206 and body == b"234"
        assert headers["content-range"] == "bytes 2-4/10"
        status, headers, body = _request(port, "/media/video/1/v.mp4", headers={"Range": "bytes=-3"})
        assert status == 206 and body == b"789"
        status, headers, body = _request(port, "/media/video/1/v.mp4", headers={"Range": "bytes=100-"})
        assert status == 416 and headers["content-range"] == "bytes */10"
        status, headers, body = _request(port, "/media/video/1/v.mp4", headers={"Range": "bytes=0-1,3-4"})
        assert status == 200 and body == b"0123456789"
        status, headers, body = _request(port, "/media/video/1/v.mp4", method="HEAD")
        assert status == 200 and body == b"" and headers["content-length"] == "10"
        etag = headers["etag"]
        last_modified = headers["last-modified"]
        status, _, body = _request(port, "/media/video/1/v.mp4",
                                   headers={"Range": "bytes=0-1", "If-Range": last_modified})
        assert status == 206 and body == b"01"
        status, _, body = _request(port, "/media/video/1/v.mp4", headers={"If-None-Match": etag})
        assert status == 304 and body == b""
        status, _, body = _request(port, "/media/video/1/v.mp4",
                                   headers={"Range": "bytes=0-1", "If-Range": "\"bad\""})
        assert status == 200 and body == b"0123456789"

        status, _, _ = _request(port, "/media/video/1")
        assert status == 404
        status, _, _ = _request(port, "/media/video/../data/index.json")
        assert status == 403
        status, _, _ = _request(port, "/media/video/%2e%2e/data/index.json")
        assert status == 403
        status, _, _ = _request(port, "/media/video%5c..%5cdata/index.json")
        assert status in (400, 403)

        status, headers, body = _request(port, "/", headers={"Accept": "text/html"})
        assert "img-src 'self' data:" in headers.get("content-security-policy", "")
        assert body

        for legacy_html in ("/anime.html", "/feed.html", "/index.html", "/video/1/1.html", "/bangumi/2/2.html"):
            status, _, body = _request(port, legacy_html, headers={"Accept": "text/html"})
            assert status == 200 and b"id=app" in body

        status, _, _ = _request(port, "/assets/missing.html", headers={"Accept": "text/html"})
        assert status == 404
        status, _, _ = _request(port, "/style.css", headers={"Accept": "text/html"})
        assert status == 404

        status, _, body = _request(port, "/video/1", headers={"Accept": "text/html"})
        assert status == 200 and b"id=app" in body
        status, _, _ = _request(port, "/video/1", headers={"Accept": "application/json"})
        assert status == 404
        status, _, _ = _request(port, "/missing.js", headers={"Accept": "text/html"})
        assert status == 404

        status, _, _ = _request(port, "/", headers={"Host": "evil.example"})
        assert status == 403
        status, _, _ = _request(port, "/", with_host=False)
        assert status == 403
        status, _, _ = _request(port, "/", headers={"Host": f"localhost:{port}"})
        assert status == 200
        status, headers, _ = _request(port, "/", method="POST")
        assert status == 405
        assert "access-control-allow-origin" not in headers
    finally:
        handle.shutdown()


def test_acsaver_serve_and_shutdown(tmp_path):
    from types import SimpleNamespace
    from acfunsdk.saver import AcSaver, SaverConfig
    root, web = _write_fixture(tmp_path)
    saver = AcSaver(SimpleNamespace(), root, SaverConfig(web_path=str(web)))
    handle = saver.serve(port=0, background=True)
    try:
        status, _, body = _request(handle.port, "/data/index.json")
        assert status == 200 and json.loads(body)["schema"] == 1
    finally:
        saver.shutdown()


def test_server_port_fallback_and_missing_web(tmp_path):
    root, web = _write_fixture(tmp_path)
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    sock.listen(1)
    busy_port = sock.getsockname()[1]
    try:
        handle = serve_directory(root, web, port=busy_port, background=True)
        assert handle.port != busy_port
        handle.shutdown()
    finally:
        sock.close()
    with pytest.raises(WebAssetsError):
        serve_directory(root, tmp_path / "missing", port=0, background=True)
