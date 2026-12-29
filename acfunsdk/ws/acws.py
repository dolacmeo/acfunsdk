# coding=utf-8
"""AcWebSocket 兼容入口：保留旧版 run/close/restart/task 使用方式。"""
from __future__ import annotations

import logging
import threading

from ._adapters import AcerCredentialAdapter
from .codec import message_to_dict
from .connection import Connection

__author__ = 'dolacmeo'

__all__ = ('AcWebSocket',)

logger = logging.getLogger(__name__)


class AcWebSocket:
    """底层 WebSocket 兼容类：注册连接后阻塞运行，供旧代码/高级用法使用。"""

    def __init__(self, acer, ws_links: list[str] | None = None, origin: str | None = None,
                 role: str = 'live', **kwargs):
        self.acer = acer
        self.ws_links = ws_links
        self.origin = origin
        self.role = role
        self.kwargs = kwargs
        self.ws_link = None
        self.tasks: dict = {}
        self.commands: dict = {}
        self.is_register_done = False
        self.is_close = True
        self._conn: Connection | None = None
        self._closed_event = threading.Event()
        self._auth_provider = AcerCredentialAdapter(acer)
        self.protos = None

    def run(self):
        """启动并阻塞运行，直到连接关闭。"""
        auth = self._auth_provider.auth()
        self._closed_event.clear()
        self.is_close = False
        conn = Connection(auth, role=self.role, ws_links=self.ws_links, origin=self.origin,
                          request_timeout=float(self.kwargs.get('request_timeout', 10.0)),
                          transport_factory=self.kwargs.get('transport_factory'))
        conn.set_on_downstream(self._on_downstream)
        conn.set_on_close(self._on_close)
        self._conn = conn
        self.protos = conn.protos
        self.ws_link = conn.ws_links[0] if conn.ws_links else None
        register = getattr(self.acer, '_register_ws_session', None)
        if callable(register):
            register(self)
        try:
            conn.start()
            self.is_register_done = True
            try:
                seq, cmd, frame = conn.protos.ClientConfigGet_Request()
                conn.send_frame(seq, cmd, frame)
                seq, cmd, frame = conn.protos.KeepAlive_Request()
                conn.send_frame(seq, cmd, frame)
            except Exception:
                pass
            self._closed_event.wait()
        finally:
            self.is_close = True
            self.is_register_done = False
            self._closed_event.set()
        return self

    def _on_downstream(self, header, payload):
        command = getattr(payload, 'command', '')
        seq_id = int(getattr(header, 'seqId', 0) or 0)
        try:
            result = message_to_dict(payload)
        except Exception:
            result = None
        self.ans_task(seq_id, command, result)

    def _on_close(self):
        self.is_close = True
        self.is_register_done = False
        self._closed_event.set()

    def task(self, seq_id: int, command, content):
        """发送已编码帧；兼容旧签名。"""
        if self.is_close or self._conn is None:
            return False
        self.tasks[str(seq_id)] = {'command': command, 'content': content}
        self.commands.setdefault(command, []).append({'seqId': str(seq_id), 'way': 'send'})
        self._conn.send_frame(seq_id, command, content)
        return True

    def ans_task(self, seq_id: int, command, result):
        """兼容旧接口：收到下行消息后转交 reader。"""
        self.reader(seq_id, command, result)

    def reader(self, seq_id: int, command, result):
        """兼容旧接口：默认不处理，可由子类覆盖。"""
        pass

    def close(self):
        """关闭连接；若已注册则尽力发送 Unregister。"""
        conn = self._conn
        if conn is not None and conn.is_open:
            try:
                seq, cmd, frame = conn.protos.Unregister_Request()
                conn.send_frame(seq, cmd, frame)
            except Exception:
                pass
        if conn is not None:
            conn.set_on_close(None)
            conn.close()
        self.is_close = True
        self.is_register_done = False
        self._closed_event.set()

    def restart(self):
        """关闭后重新运行。"""
        self.close()
        return self.run()
