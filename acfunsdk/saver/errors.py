# coding=utf-8
"""acfunsdk.saver 异常层级。"""
from __future__ import annotations


class SaverError(Exception):
    """Saver 运行期错误基类。"""


class SaverConfigError(SaverError):
    """Saver 配置/目录布局错误。"""


class FfmpegNotFoundError(SaverError):
    """需要 ffmpeg 但未找到可执行文件。"""


class DownloadError(SaverError):
    """媒体下载失败。"""


class SavePartialError(SaverError):
    """部分分 P/资源保存失败；result 保存 SaveResult。"""

    def __init__(self, message: str, result=None):
        super().__init__(message)
        self.result = result


class WebAssetsError(SaverError):
    """前端构建产物缺失/校验失败。"""


__all__ = [
    "SaverError", "SaverConfigError", "FfmpegNotFoundError",
    "DownloadError", "SavePartialError", "WebAssetsError",
]
