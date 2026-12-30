# coding=utf-8
"""本地只读 HTTP 服务：前端静态文件 + data JSON + /media 媒体（Range/安全）。"""
from __future__ import annotations

import json
import logging
import mimetypes
import os
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

import filetype

from .errors import WebAssetsError
from .library import MEDIA_ROOTS, SAVER_TYPES

logger = logging.getLogger(__name__)

CSP = (
    "default-src 'self'; img-src 'self' data: https://imgs.aixifan.com "
    "https://tx-free-imgs.acfun.cn https://tx-free-imgs2.acfun.cn "
    "https://ali-imgs.acfun.cn https://thirdqq.qlogo.cn; media-src 'self'; "
    "style-src 'self' 'unsafe-inline'; script-src 'self'; "
    "connect-src 'self'; object-src 'none'; base-uri 'self'"
)


def _etag(path: Path) -> str:
    st = path.stat()
    return f'"{st.st_mtime_ns:x}-{st.st_size:x}"'


def _is_immutable_asset(rel: str) -> bool:
    """仅 Vite 带内容哈希的根级产物可长期缓存；手写 css/js 与原版静态资源需要 ETag 重校验。"""
    if rel.startswith("assets/"):
        rel = rel[len("assets/"):]
    if "/" in rel:
        return False
    return bool(re.match(r"^[A-Za-z0-9_.-]+-[A-Za-z0-9_-]{8,}\.(?:js|css)$", rel))


def _guess_mime(path: Path) -> str:
    mime = mimetypes.guess_type(path.name)[0]
    if mime:
        return mime
    try:
        with open(path, "rb") as fh:
            head = fh.read(8192)
        kind = filetype.guess(head)
        if kind is not None and kind.mime:
            return kind.mime
    except OSError:
        pass
    return "application/octet-stream"


def parse_range(header: str, size: int):
    """解析单段 Range；返回 (start, end) / "invalid" / None（忽略）。"""
    if not header:
        return None
    value = header.strip()
    if not value.lower().startswith("bytes="):
        return None
    spec = value[6:].strip()
    if "," in spec:
        return None
    if "-" not in spec:
        return "invalid"
    start_s, end_s = spec.split("-", 1)
    start_s = start_s.strip()
    end_s = end_s.strip()
    try:
        if start_s == "":
            if not end_s:
                return "invalid"
            suffix = int(end_s)
            if suffix <= 0 or size <= 0:
                return "invalid"
            start = max(size - suffix, 0)
            end = size - 1
        else:
            start = int(start_s)
            end = int(end_s) if end_s else size - 1
            if start < 0 or end < start:
                return "invalid"
            if start >= size:
                return "invalid"
            end = min(end, size - 1)
    except ValueError:
        return "invalid"
    if size <= 0:
        return "invalid"
    return start, end


class SaverHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, server_address, root: Path, web_dir: Path):
        self.root = Path(root).resolve()
        self.web_dir = Path(web_dir).resolve()
        super().__init__(server_address, SaverRequestHandler)


class SaverRequestHandler(BaseHTTPRequestHandler):
    server: SaverHTTPServer
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):  # noqa: A003
        logger.debug("%s - %s", self.address_string(), fmt % args)

    # ---- 方法 ----
    def do_GET(self):
        self._handle(head=False)

    def do_HEAD(self):
        self._handle(head=True)

    def do_POST(self):
        self._method_not_allowed()

    def do_PUT(self):
        self._method_not_allowed()

    def do_DELETE(self):
        self._method_not_allowed()

    def do_PATCH(self):
        self._method_not_allowed()

    def _method_not_allowed(self):
        self._send_error(405, "Method Not Allowed", extra={"Allow": "GET, HEAD"})

    # ---- 响应辅助 ----
    def _base_headers(self, content_type: str, cache: str, etag: str | None = None,
                      csp: bool = False) -> dict:
        headers = {
            "Content-Type": content_type,
            "Cache-Control": cache,
            "X-Content-Type-Options": "nosniff",
            "Referrer-Policy": "no-referrer",
        }
        if etag:
            headers["ETag"] = etag
        if csp:
            headers["Content-Security-Policy"] = CSP
        return headers

    def _send_error(self, code: int, message: str, extra: dict | None = None):
        body = json.dumps({"error": message}, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        headers = self._base_headers("application/json; charset=utf-8", "no-cache")
        headers["Content-Length"] = str(len(body))
        if extra:
            headers.update(extra)
        for key, value in headers.items():
            self.send_header(key, value)
        self.end_headers()
        if self.command != "HEAD":
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionError):
                pass

    def _host_ok(self) -> bool:
        host = (self.headers.get("Host") or "").strip().lower()
        if not host:
            return False
        if host.startswith("["):
            name = host.split("]", 1)[0] + "]"
        else:
            name = host.rsplit(":", 1)[0] if host.count(":") == 1 else host
        return name in ("127.0.0.1", "localhost")

    def _serve_file(self, path: Path, *, head: bool, cache: str, csp: bool = False,
                    allow_range: bool = True):
        try:
            stat = path.stat()
        except OSError:
            self._send_error(404, "Not Found")
            return
        if not path.is_file():
            self._send_error(404, "Not Found")
            return
        size = stat.st_size
        etag = _etag(path)
        last_modified = self.date_time_string(stat.st_mtime)
        content_type = _guess_mime(path)
        if content_type.startswith("application/json"):
            content_type = "application/json; charset=utf-8"
        if_none_match = (self.headers.get("If-None-Match") or "").strip()
        range_header = self.headers.get("Range") if allow_range else None
        if if_none_match and if_none_match == etag and not range_header:
            self.send_response(304)
            for key, value in self._base_headers(content_type, cache, etag, csp).items():
                self.send_header(key, value)
            self.end_headers()
            return
        range_value = None
        if range_header:
            if_range = (self.headers.get("If-Range") or "").strip()
            if if_range and if_range not in (etag, last_modified):
                range_header = None
            else:
                range_value = parse_range(range_header, size)
        if range_value == "invalid":
            self.send_response(416)
            headers = self._base_headers(content_type, cache, etag, csp)
            headers["Content-Range"] = f"bytes */{size}"
            headers["Content-Length"] = "0"
            for key, value in headers.items():
                self.send_header(key, value)
            self.end_headers()
            return
        start, end = (0, size - 1) if range_value is None else range_value
        length = max(end - start + 1, 0) if size > 0 else 0
        status = 200 if range_value is None else 206
        self.send_response(status)
        headers = self._base_headers(content_type, cache, etag, csp)
        if content_type.lower().startswith("image/svg"):
            headers["Content-Security-Policy"] = "default-src 'none'; style-src 'unsafe-inline'"
        headers["Accept-Ranges"] = "bytes"
        headers["Last-Modified"] = last_modified
        headers["Content-Length"] = str(length)
        if status == 206:
            headers["Content-Range"] = f"bytes {start}-{end}/{size}"
        for key, value in headers.items():
            self.send_header(key, value)
        self.end_headers()
        if head or length <= 0:
            return
        try:
            with open(path, "rb") as fh:
                fh.seek(start)
                remaining = length
                while remaining > 0:
                    chunk = fh.read(min(65536, remaining))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    remaining -= len(chunk)
        except (BrokenPipeError, ConnectionError, OSError):
            pass

    def _resolve_inside(self, base: Path, rel: str) -> Path | None:
        if not rel or "\x00" in rel or "\\" in rel:
            return None
        if any(part in ("..", "") for part in rel.split("/")):
            return None
        candidate = base / rel
        try:
            resolved = candidate.resolve()
            base_resolved = base.resolve()
        except OSError:
            return None
        if resolved != base_resolved and base_resolved not in resolved.parents:
            return None
        if any(part.startswith(".") for part in Path(rel).parts):
            return None
        if resolved.name.endswith((".part", ".tmp")) or ".tmp." in resolved.name:
            return None
        return resolved

    def _valid_data_rel(self, rel: str) -> bool:
        parts = rel.split("/")
        if not parts:
            return False
        if rel == "index.json":
            return True
        if len(parts) == 2 and parts[0] == "index" and parts[1].endswith(".json"):
            return parts[1][:-5] in SAVER_TYPES
        if len(parts) != 2:
            return False
        rtype, filename = parts
        if rtype not in SAVER_TYPES or not filename.endswith(".json"):
            return False
        if filename.endswith(".comments.json"):
            return len(filename) > len(".comments.json")
        if ".danmaku.json" in filename:
            return True
        return len(filename) > 5

    def _handle(self, *, head: bool):
        if not self._host_ok():
            self._send_error(403, "Forbidden Host")
            return
        raw_path = urlsplit(self.path).path or "/"
        try:
            path = unquote(raw_path)
        except Exception:  # noqa: BLE001
            self._send_error(400, "Bad Request")
            return
        if "\x00" in path or "\\" in path:
            self._send_error(400, "Bad Request")
            return
        segments = [s for s in path.split("/") if s not in ("", ".")]
        if any(s == ".." or s.startswith(".") for s in segments):
            self._send_error(403, "Forbidden")
            return
        if any(":" in s for s in segments):
            self._send_error(403, "Forbidden")
            return
        accept = (self.headers.get("Accept") or "").lower()
        web_dir = self.server.web_dir
        root = self.server.root
        if path == "/":
            index = web_dir / "index.html"
            if not index.is_file():
                self._send_error(404, "Frontend index.html missing")
                return
            self._serve_file(index, head=head, cache="no-cache", csp=True, allow_range=False)
            return
        if path.startswith("/data/"):
            rel = path[len("/data/"):]
            if not self._valid_data_rel(rel):
                self._send_error(404, "Not Found")
                return
            target = self._resolve_inside(root / "data", rel)
            if target is None or not target.is_file():
                self._send_error(404, "Not Found")
                return
            self._serve_file(target, head=head, cache="no-cache", allow_range=False)
            return
        if path.startswith("/media/"):
            rel = path[len("/media/"):]
            first = rel.split("/", 1)[0]
            if first not in MEDIA_ROOTS:
                self._send_error(404, "Not Found")
                return
            target = self._resolve_inside(root, rel)
            if target is None or not target.is_file():
                self._send_error(404, "Not Found")
                return
            self._serve_file(target, head=head, cache="private, max-age=3600", allow_range=True)
            return
        rel = path.lstrip("/")
        target = self._resolve_inside(web_dir, rel)
        if target is not None and target.is_file():
            if path.startswith("/assets/"):
                cache = ("public, max-age=31536000, immutable" if _is_immutable_asset(rel)
                         else "no-cache")
            else:
                cache = "no-cache"
            self._serve_file(target, head=head, cache=cache, csp=target.suffix.lower() == ".html", allow_range=False)
            return
        if head or "text/html" not in accept:
            self._send_error(404, "Not Found")
            return
        if path.startswith(("/assets/", "/data/", "/media/")):
            self._send_error(404, "Not Found")
            return
        # 允许旧版 /anime.html、/video/<id>/<id>.html 等 HTML 入口回退到前端路由；
        # 非 .html 静态资源扩展名仍严格返回 404，避免把脚本/图片请求回退成 HTML。
        suffix = Path(path).suffix.lower()
        if suffix and suffix != ".html":
            self._send_error(404, "Not Found")
            return
        index = web_dir / "index.html"
        if not index.is_file():
            self._send_error(404, "Frontend index.html missing")
            return
        self._serve_file(index, head=head, cache="no-cache", csp=True, allow_range=False)


def start_server(root: os.PathLike | str, web_dir: os.PathLike | str, port: int = 666,
                 host: str = "127.0.0.1"):
    """启动服务；port 被占用时自动改用临时端口。返回 (httpd, thread, actual_port)。"""
    if host not in ("127.0.0.1", "localhost"):
        raise ValueError("只允许绑定 127.0.0.1/localhost")
    root = Path(root)
    web_dir = Path(web_dir)
    if not web_dir.is_dir() or not (web_dir / "index.html").is_file():
        raise WebAssetsError(f"前端构建产物不完整: {web_dir}（缺少 index.html）")
    try:
        httpd = SaverHTTPServer((host, int(port)), root, web_dir)
    except OSError:
        if int(port) == 0:
            raise
        httpd = SaverHTTPServer((host, 0), root, web_dir)
    actual_port = int(httpd.server_address[1])
    thread = threading.Thread(target=httpd.serve_forever, name=f"saver-http-{actual_port}", daemon=True)
    thread.start()
    return httpd, thread, actual_port


__all__ = ["SaverHTTPServer", "SaverRequestHandler", "start_server", "parse_range"]
