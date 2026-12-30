# coding=utf-8
"""acfunsdk.saver：内容保存、资料库、迁移、本地只读服务与 CLI。"""
from __future__ import annotations

from .core import AcSaver, SaverConfig, SaveResult, SaverLocal, ServeHandle
from .errors import (
    DownloadError, FfmpegNotFoundError, SaverConfigError, SaverError,
    SavePartialError, WebAssetsError,
)

__all__ = [
    "AcSaver", "SaverConfig", "SaveResult", "SaverLocal", "ServeHandle",
    "SaverError", "SaverConfigError", "FfmpegNotFoundError", "DownloadError",
    "SavePartialError", "WebAssetsError",
]
