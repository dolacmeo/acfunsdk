# coding=utf-8
"""WebSocket 端口默认适配器：只通过鸭子类型访问 Acer/页面对象。"""
from __future__ import annotations

import base64
import getpass
import hashlib
import socket

import filetype

from ..source import AcSource
from .auth import RoomSnapshot, WsAuth
from .exceptions import WSRemoteError

__all__ = ('AcerCredentialAdapter', 'LiveRoomAdapter', 'AcerImageUploader')

__author__ = 'dolacmeo'


class AcerCredentialAdapter:
    """把现有 Acer 的登录态转换为 WsAuth 快照。"""

    def __init__(self, acer, stable_did: bool = False):
        self.acer = acer
        self.stable_did = stable_did

    @staticmethod
    def _stable_did() -> str:
        """生成跨进程稳定的 web_ 设备标识（参考最新 IM 实现）。"""
        seed = f'{socket.gethostname()}|{getpass.getuser()}'.encode('utf-8')
        return 'web_' + hashlib.sha256(seed).hexdigest()[:16]

    def auth(self) -> WsAuth:
        """读取当前 Acer 的 uid/did/tokens，统一把 uid 转为 int。"""
        tokens = getattr(self.acer, 'tokens', {}) or {}
        uid = getattr(self.acer, 'uid', None)
        try:
            uid_int = int(uid) if uid is not None and uid != '' else 0
        except (TypeError, ValueError):
            uid_int = 0
        return WsAuth(
            uid=uid_int,
            did=self._stable_did() if self.stable_did else str(getattr(self.acer, 'did', '') or ''),
            is_logined=bool(getattr(self.acer, 'is_logined', False)),
            ssecurity=str(tokens.get('ssecurity', '') or ''),
            visitor_st=str(tokens.get('visitor_st', '') or ''),
            api_st=str(tokens.get('api_st', '') or ''),
        )


class LiveRoomAdapter:
    """把 AcLiveUp 的房间/票/礼物接口适配为 RoomProvider/GiftProvider。"""

    def __init__(self, live_up):
        self.live_up = live_up

    def snapshot(self) -> RoomSnapshot:
        """读取 AcLiveUp.raw_data 与 LiveItem 字段生成快照。"""
        up = self.live_up
        raw = getattr(up, 'raw_data', {}) or {}
        live = getattr(up, 'live', None)
        uid = getattr(up, 'uid', 0)
        try:
            uid_int = int(uid)
        except (TypeError, ValueError):
            uid_int = 0
        if live is None:
            return RoomSnapshot(uid=uid_int, live_id='', create_time=int(raw.get('createTime', 0) or 0),
                                is_open=False, enter_room_attach='', tickets=(), author_uid=uid_int)
        tickets = tuple(str(x) for x in (getattr(live, 'availableTickets', None) or []))
        return RoomSnapshot(
            uid=uid_int,
            live_id=str(getattr(live, 'liveId', '') or ''),
            create_time=int(raw.get('createTime', 0) or 0),
            is_open=bool(getattr(live, 'is_open', False)),
            enter_room_attach=str(getattr(live, 'enterRoomAttach', '') or ''),
            tickets=tickets,
            author_uid=uid_int,
        )

    def refresh(self) -> RoomSnapshot:
        """重新加载直播间信息并返回新快照。"""
        self.live_up.loading()
        return self.snapshot()

    def gifts(self) -> dict:
        """读取礼物字典；未开播或失败时返回空字典。"""
        if getattr(self.live_up, 'live', None) is None:
            return {}
        gifts = self.live_up.gift_list()
        return gifts if isinstance(gifts, dict) else {}


class AcerImageUploader:
    """通过 Acer 的 HTTP 客户端上传私信图片。"""

    def __init__(self, acer):
        self.acer = acer

    def upload(self, target_uid: int, image_data: bytes) -> dict:
        """上传图片并返回解析后的 JSON 响应。"""
        md5_hex = hashlib.md5(image_data).digest()
        mime = filetype.guess_mime(image_data)
        ext = filetype.guess_extension(image_data)
        if not mime or not ext:
            raise WSRemoteError('无法识别的图片格式', command='im_image_upload')
        headers = {
            'Content-Type': mime,
            'Content-MD5': base64.standard_b64encode(md5_hex).decode('ascii'),
            'file-type': ext,
            'target': str(target_uid),
            'download-verify-type': '1',
        }
        params = self.acer.update_token({'kpn': 'ACFUN_APP'})
        try:
            resp = self.acer.client.post(AcSource.apis['im_image_upload'], params=params,
                                         headers=headers, data=image_data)
        except Exception as exc:
            raise WSRemoteError(f'私信图片上传失败: {exc}', command='im_image_upload') from exc
        if resp.status_code != 200:
            raise WSRemoteError(f'私信图片上传 HTTP {resp.status_code}', command='im_image_upload')
        try:
            data = resp.json()
        except ValueError as exc:
            raise WSRemoteError('私信图片上传响应不是 JSON', command='im_image_upload') from exc
        if not isinstance(data, dict):
            raise WSRemoteError('私信图片上传响应格式错误', command='im_image_upload')
        return data
