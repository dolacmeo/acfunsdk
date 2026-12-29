# coding=utf-8
"""WebSocket 认证与房间快照数据对象（内部使用，不对外导出）。"""
from __future__ import annotations

from dataclasses import dataclass

__all__ = ('WsAuth', 'RoomSnapshot')

__author__ = 'dolacmeo'


@dataclass(frozen=True)
class WsAuth:
    """一次 WebSocket 连接所需的只读认证快照。"""
    uid: int
    did: str
    is_logined: bool
    ssecurity: str
    visitor_st: str = ''
    api_st: str = ''

    @property
    def service_token(self) -> str:
        """登录态返回 api_st，访客态返回 visitor_st。"""
        return self.api_st if self.is_logined else self.visitor_st


@dataclass(frozen=True)
class RoomSnapshot:
    """直播进房所需的房间快照，来源于 AcLiveUp 与 LiveItem。"""
    uid: int
    live_id: str
    create_time: int
    is_open: bool
    enter_room_attach: str
    tickets: tuple[str, ...]
    author_uid: int = 0
