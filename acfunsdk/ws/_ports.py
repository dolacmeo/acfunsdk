# coding=utf-8
"""WebSocket 与 SDK 其余部分之间的内部端口协议（不对外导出）。"""
from __future__ import annotations

from typing import Protocol

from .auth import RoomSnapshot, WsAuth

__all__ = ('CredentialProvider', 'RoomProvider', 'GiftProvider', 'ImageUploader')

__author__ = 'dolacmeo'


class CredentialProvider(Protocol):
    """提供当前 WebSocket 连接所需的凭据快照。"""
    def auth(self) -> WsAuth: ...


class RoomProvider(Protocol):
    """提供并刷新直播房间快照。"""
    def snapshot(self) -> RoomSnapshot: ...
    def refresh(self) -> RoomSnapshot: ...


class GiftProvider(Protocol):
    """提供直播礼物字典。"""
    def gifts(self) -> dict: ...


class ImageUploader(Protocol):
    """上传私信图片并返回上传接口响应。"""
    def upload(self, target_uid: int, image_data: bytes) -> dict: ...
