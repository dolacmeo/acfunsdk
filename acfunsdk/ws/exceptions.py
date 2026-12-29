# coding=utf-8
"""WebSocket 异常：沿用 acfunsdk 现有异常语义。"""
from __future__ import annotations

from ..exceptions import AcExploded, TingBuDong

__all__ = (
    'WSConnectionError',
    'WSClosed',
    'WSTimeoutError',
    'WSProtocolError',
    'WSRemoteError',
)

__author__ = 'dolacmeo'


class WSConnectionError(AcExploded):
    """WebSocket 连接失败（继承 AcExploded，可按现有网络异常捕获）。"""


class WSClosed(WSConnectionError):
    """WebSocket 会话已关闭。"""


class WSTimeoutError(WSConnectionError):
    """WebSocket 请求超时。"""


class WSProtocolError(TingBuDong):
    """WebSocket 帧或协议数据无法解析（继承 TingBuDong）。"""


class WSRemoteError(WSProtocolError):
    """服务端返回错误码或业务错误。"""

    def __init__(self, message: str, code: int | None = None, command: str | None = None, seq_id: int | None = None):
        super().__init__(message)
        self.code = code
        self.command = command
        self.seq_id = seq_id
