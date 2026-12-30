# coding=utf-8
"""AcSaver 入口、配置、返回结果与服务句柄。"""
from __future__ import annotations

import os
import threading
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path
from typing import Any

from . import library
from .errors import SaverConfigError, SaverError, WebAssetsError


@dataclass
class SaverConfig:
    """Saver 可选配置。"""
    quality: str | None = None
    ffmpeg: str | None = None
    web_path: str | None = None
    web_manifest_url: str | None = None
    web_manifest_sha256: str | None = None
    include_video: bool = True
    include_comments: bool = True
    # 保存评论时默认不下载评论用户头像；显式传 True（或 CLI --comment-avatars）才落盘
    include_comment_avatars: bool = False
    include_danmaku: bool = True
    include_scenes: bool = True
    timeout: float = 30.0
    retries: int = 2

    @classmethod
    def from_value(cls, value: Any) -> "SaverConfig":
        if value is None:
            return cls()
        if isinstance(value, cls):
            return value
        if isinstance(value, dict):
            valid = {f.name for f in fields(cls)}
            unknown = set(value) - valid
            if unknown:
                raise SaverConfigError(f"未知 saver 配置项: {sorted(unknown)}")
            return cls(**value)
        raise SaverConfigError(f"saver_config 必须是 SaverConfig/dict/None: {type(value).__name__}")


@dataclass
class SaveResult:
    """save_all() 返回结果。"""
    type: str
    id: str
    detail: str
    ok: bool = True
    status: str = "ok"
    parts: list[dict] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class ServeHandle:
    """本地只读服务句柄。"""
    url: str
    host: str
    port: int
    _server: Any = field(default=None, repr=False, compare=False)
    _thread: Any = field(default=None, repr=False, compare=False)
    _stopped: bool = field(default=False, repr=False, compare=False)
    _lock: Any = field(default_factory=threading.Lock, repr=False, compare=False)

    def shutdown(self) -> None:
        with self._lock:
            if self._stopped:
                return
            self._stopped = True
        server = self._server
        thread = self._thread
        if server is not None:
            try:
                server.shutdown()
            except Exception:  # noqa: BLE001
                pass
            try:
                server.server_close()
            except Exception:  # noqa: BLE001
                pass
        if thread is not None and thread.is_alive():
            thread.join(timeout=5.0)

    def wait(self) -> None:
        thread = self._thread
        if thread is not None:
            thread.join()


class SaverLocal:
    """保存根目录辅助对象（保留旧名）。"""

    def __init__(self, root: os.PathLike | str):
        self.root = Path(os.fspath(root)).expanduser().resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        library.ensure_layout(self.root)


def serve_directory(root: os.PathLike | str, web_dir: os.PathLike | str, port: int = 666,
                    *, background: bool = False, host: str = "127.0.0.1") -> ServeHandle:
    """启动本地只读服务（不实例化 Acer）。"""
    from . import server as server_mod

    httpd, thread, actual_port = server_mod.start_server(root, web_dir, port=port, host=host)
    handle = ServeHandle(
        url=f"http://{host}:{actual_port}/",
        host=host,
        port=actual_port,
        _server=httpd,
        _thread=thread,
    )
    if background:
        return handle
    try:
        handle.wait()
    except KeyboardInterrupt:
        handle.shutdown()
    return handle


class AcSaver:
    """保存入口：资料库根目录、各类型 Saver 工厂、服务与维护命令。"""

    def __init__(self, acer, root: os.PathLike | str, config: Any = None):
        self.acer = acer
        self.root = Path(os.fspath(root)).expanduser().resolve()
        if library.legacy_layout_detected(self.root):
            raise RuntimeError(
                f"检测到旧 acsaver 保存库布局：{self.root}。请先运行 "
                "`python -m acfunsdk.saver migrate <old_root> <new_root>` 迁移后再使用。"
            )
        self.config = SaverConfig.from_value(config)
        self.root.mkdir(parents=True, exist_ok=True)
        library.ensure_layout(self.root)
        self._serve_handle: ServeHandle | None = None
        self._jobs: list[Any] = []
        self._closed = False

    def get_saver(self, obj: Any):
        """按页面对象类型返回对应 Saver；不支持的返回 None。"""
        name = obj.__class__.__name__
        if name == "AcVideo":
            from .video import VideoSaver
            return VideoSaver(self, obj)
        if name == "AcBangumi":
            from .bangumi import BangumiSaver
            return BangumiSaver(self, obj)
        if name == "AcArticle":
            from .article import ArticleSaver
            return ArticleSaver(self, obj)
        if name == "AcMoment":
            from .moment import MomentSaver
            return MomentSaver(self, obj)
        if name == "AcLiveUp":
            from .live import LiveSaver
            return LiveSaver(self, obj)
        if name == "AcUp":
            from .member import MemberSaver
            return MemberSaver(self, obj)
        return None

    def get(self, url: str):
        """解析 URL 并返回可 save_all() 的 Saver。"""
        obj = self.acer.get(url)
        if obj is None:
            raise SaverError(f"无法识别的 AcFun 地址: {url}")
        saver = self.get_saver(obj)
        if saver is None:
            raise SaverError(f"不支持保存的资源类型: {obj.__class__.__name__}")
        return saver

    def resource(self, rtype: int | str, rid: int | str):
        """按资源类型/ID 返回可 save_all() 的 Saver。"""
        obj = self.acer.acfun.resource(int(rtype), rid)
        saver = self.get_saver(obj)
        if saver is None:
            raise SaverError(f"不支持保存的资源类型: {obj.__class__.__name__}")
        return saver

    def serve(self, port: int = 666, *, background: bool = False) -> ServeHandle:
        """启动本地只读浏览服务；web 产物缺失时抛 WebAssetsError。"""
        if self._serve_handle is not None:
            return self._serve_handle
        from .webdist import resolve_web_dir
        web_dir = resolve_web_dir(self.root, self.config)
        if web_dir is None:
            raise WebAssetsError(
                "前端构建产物缺失：请先调用 sync_web() 下载，或配置 saver_config.web_path 指向本地 dist/"
            )
        handle = serve_directory(self.root, web_dir, port=port, background=True)
        self._serve_handle = handle
        if not background:
            try:
                handle.wait()
            except KeyboardInterrupt:
                handle.shutdown()
        return handle

    def shutdown(self) -> None:
        if self._serve_handle is not None:
            self._serve_handle.shutdown()
            self._serve_handle = None

    def register_job(self, job: Any) -> None:
        self._jobs.append(job)

    def close(self) -> None:
        self.shutdown()
        for job in list(self._jobs):
            try:
                job.stop()
            except Exception:  # noqa: BLE001
                pass
        self._jobs.clear()
        self._closed = True

    def sync_web(self, manifest_url: str | None = None, manifest_sha256: str | None = None) -> dict:
        from .webdist import sync_web
        return sync_web(self.root, self.config, manifest_url=manifest_url, manifest_sha256=manifest_sha256)

    def rebuild_index(self) -> dict:
        return library.rebuild_index(self.root)

    def verify(self) -> dict:
        return library.verify(self.root)


__all__ = [
    "SaverConfig", "SaveResult", "ServeHandle", "SaverLocal", "AcSaver", "serve_directory",
]
