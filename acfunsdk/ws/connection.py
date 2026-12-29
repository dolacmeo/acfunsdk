# coding=utf-8
"""WebSocket 连接管理：后台线程、注册握手、请求响应关联与推送分发。"""
from __future__ import annotations

import logging
import threading
import time
from typing import Any, Callable

import websocket

from ..source import AcSource
from .auth import WsAuth
from .codec import ProtosMaker, decode_frame
from .exceptions import WSClosed, WSConnectionError, WSProtocolError, WSRemoteError, WSTimeoutError
from ._proto import RegisterResponse_pb2

__author__ = 'dolacmeo'

__all__ = ('WebSocketTransport', 'Connection')

logger = logging.getLogger(__name__)


class WebSocketTransport:
    """基于 websocket-client 的同步传输；run() 阻塞，send()/close() 可从其他线程调用。"""

    def __init__(self, url: str, origin: str = 'https://live.acfun.cn', user_agent: str = 'kuaishou 1.9.0.200'):
        self.url = url
        self.origin = origin
        self.user_agent = user_agent
        self.ws = None

    def run(self, on_open, on_message, on_error, on_close):
        """启动 WebSocketApp 事件循环，直到连接关闭。"""
        headers = [f'Origin: {self.origin}', f'User-Agent: {self.user_agent}']
        self.ws = websocket.WebSocketApp(
            self.url, header=headers,
            on_open=lambda ws: on_open(),
            on_message=lambda ws, message: on_message(message),
            on_error=lambda ws, error: on_error(error),
            on_close=lambda ws, code, message: on_close(code, message),
        )
        self.ws.run_forever(ping_interval=0, ping_timeout=None, skip_utf8_validation=True)

    def send(self, data: bytes):
        """发送一个二进制帧。"""
        if self.ws is None:
            raise WSClosed('WebSocket 尚未连接')
        self.ws.send(data, opcode=websocket.ABNF.OPCODE_BINARY)

    def close(self):
        """关闭底层 WebSocket。"""
        ws = self.ws
        if ws is not None:
            try:
                ws.close()
            except Exception:
                pass


class Connection:
    """一条 WebSocket 连接的生命周期与请求/响应管理。"""

    def __init__(self, auth: WsAuth, *, role: str = 'live', ws_links: list[str] | tuple[str, ...] | None = None,
                 origin: str | None = None, request_timeout: float = 10.0,
                 transport_factory: Callable[[str, str], object] | None = None, start_index: int = 0):
        self.auth = auth
        self.role = role
        self.ws_links = list(ws_links or getattr(AcSource, 'websocket_links', []))
        if not self.ws_links:
            raise WSConnectionError('没有可用的 WebSocket 地址')
        self.origin = origin or 'https://live.acfun.cn'
        self.request_timeout = float(request_timeout)
        self.transport_factory = transport_factory or (lambda url, origin: WebSocketTransport(url, origin))
        self.protos = ProtosMaker(auth, role=role)
        self.on_downstream: Callable | None = None
        self.on_close: Callable | None = None
        self._transport: Any = None
        self._thread: threading.Thread | None = None
        self._lock = threading.RLock()
        self._pending: dict[int, dict[str, Any]] = {}
        self._registered = threading.Event()
        self._closed = threading.Event()
        self._closing = False
        self._connect_error: Exception | None = None
        self._close_notified = False
        self._attempt = int(start_index)

    @property
    def is_open(self) -> bool:
        """注册完成且连接未关闭时为 True。"""
        return self._registered.is_set() and not self._closed.is_set() and self._connect_error is None

    def set_on_downstream(self, callback: Callable | None):
        """设置未被 pending 匹配的下行消息回调。"""
        self.on_downstream = callback

    def set_on_close(self, callback: Callable | None):
        """设置连接关闭回调。"""
        self.on_close = callback

    def start(self, timeout: float | None = None):
        """启动连接并等待 Basic.Register 完成；失败抛出 WS 异常。"""
        with self._lock:
            if self._thread is not None and self._thread.is_alive() and self.is_open:
                return self
        total = self.request_timeout if timeout is None else timeout
        deadline = time.monotonic() + total
        saved_on_close = self.on_close
        self.on_close = None
        last_error: Exception | None = None
        try:
            for _ in range(len(self.ws_links)):
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    last_error = last_error or WSTimeoutError('等待 WebSocket 注册响应超时')
                    break
                with self._lock:
                    if self._closing:
                        raise WSClosed('WebSocket 已关闭')
                    self._registered.clear()
                    self._closed.clear()
                    self._closing = False
                    self._close_notified = False
                    self._connect_error = None
                    url = self.ws_links[self._attempt % len(self.ws_links)]
                    self._attempt += 1
                    try:
                        self._transport = self.transport_factory(url, self.origin)
                    except Exception as exc:
                        last_error = WSConnectionError(f'创建 WebSocket 传输失败: {exc}')
                        continue
                    self._thread = threading.Thread(target=self._run_transport, name='acfunsdk-ws', daemon=True)
                    self._thread.start()
                if self._registered.wait(remaining):
                    if self._connect_error is None:
                        return self
                    last_error = self._connect_error
                else:
                    last_error = WSTimeoutError('等待 WebSocket 注册响应超时')
                self._abort_attempt()
            if last_error is None:
                last_error = WSConnectionError('WebSocket 连接失败')
            raise last_error
        finally:
            self.on_close = saved_on_close

    def _run_transport(self):
        try:
            self._transport.run(self._handle_open, self._handle_message, self._handle_error, self._handle_close)
        except Exception as exc:
            logger.debug('WebSocket transport stopped: %s', exc)
            if not self._closing:
                self._connect_error = WSConnectionError(str(exc))
                self._registered.set()
        finally:
            self._mark_closed()

    def _handle_open(self):
        try:
            seq, command, frame = self.protos.BasicRegister_Request()
            self._send_raw(frame)
        except Exception as exc:
            self._connect_error = exc if isinstance(exc, (WSClosed, WSConnectionError, WSProtocolError)) else WSConnectionError(str(exc))
            self._registered.set()

    def _handle_message(self, raw):
        if isinstance(raw, str):
            raw = raw.encode('utf-8')
        try:
            header, payload = decode_frame(raw, self.auth, self.protos.session_key, 'downstream')
        except Exception as exc:
            logger.debug('WebSocket 解码失败: %s', exc)
            if not self._registered.is_set():
                self._connect_error = exc if isinstance(exc, WSProtocolError) else WSProtocolError(str(exc))
                self._registered.set()
            return
        command = getattr(payload, 'command', '')
        seq_id = int(getattr(header, 'seqId', 0) or 0)
        error_code = int(getattr(payload, 'errorCode', 0) or 0)
        if command == 'Basic.Register':
            if error_code:
                self._connect_error = WSRemoteError(getattr(payload, 'errorMsg', '') or f'Register error {error_code}',
                                                    code=error_code, command=command, seq_id=seq_id)
                self._registered.set()
                return
            try:
                reg = RegisterResponse_pb2.RegisterResponse()
                reg.ParseFromString(payload.payloadData)
                self.protos.apply_register(reg, header)
            except Exception as exc:
                self._connect_error = WSProtocolError(f'RegisterResponse 解析失败: {exc}')
                self._registered.set()
                return
            self._registered.set()
            return
        with self._lock:
            pending = self._pending.get(seq_id)
            if pending is not None and pending['commands'] and command not in pending['commands']:
                pending = None
            elif pending is not None:
                self._pending.pop(seq_id, None)
        if pending is not None:
            if error_code:
                pending['error'] = WSRemoteError(getattr(payload, 'errorMsg', '') or f'error {error_code}',
                                                 code=error_code, command=command, seq_id=seq_id)
            elif pending['commands'] and command not in pending['commands']:
                pending['error'] = WSProtocolError(f'响应命令不匹配: 期望 {pending["commands"]}，收到 {command}')
            else:
                pending['result'] = payload
            pending['event'].set()
            return
        if self.on_downstream is not None:
            try:
                self.on_downstream(header, payload)
            except Exception:
                logger.exception('WebSocket 下行回调异常')

    def _handle_error(self, error):
        if not self._closing:
            self._connect_error = WSConnectionError(str(error))
            self._registered.set()
        self._fail_pending(self._connect_error or WSConnectionError(str(error)))

    def _handle_close(self, code=None, message=None):
        if not self._closing and self._connect_error is None:
            self._connect_error = WSConnectionError(f'WebSocket 已关闭: {code} {message or ""}')
            self._registered.set()
        self._mark_closed()

    def _mark_closed(self):
        with self._lock:
            self._closed.set()
            if not self._registered.is_set():
                if self._connect_error is None:
                    self._connect_error = WSClosed('WebSocket 已关闭')
                self._registered.set()
            notify = not self._close_notified
            self._close_notified = True
        self._fail_pending(WSClosed('WebSocket 已关闭'))
        if notify and self.on_close is not None:
            try:
                self.on_close()
            except Exception:
                logger.exception('WebSocket 关闭回调异常')

    def _fail_pending(self, error: Exception):
        with self._lock:
            pending_items = list(self._pending.values())
            self._pending.clear()
        for pending in pending_items:
            if pending['error'] is None:
                pending['error'] = error
            pending['event'].set()

    def _send_raw(self, frame: bytes):
        transport = self._transport
        if transport is None:
            raise WSClosed('WebSocket 尚未连接')
        try:
            transport.send(frame)
        except Exception as exc:
            raise WSConnectionError(f'发送 WebSocket 帧失败: {exc}') from exc

    def send_command(self, command: str, payload=None, **kwargs):
        """发送一条不等待响应的命令，返回 (seq_id, command)。"""
        seq, cmd, frame = self.protos.encode(command, payload, **kwargs)
        self._send_raw(frame)
        return seq, cmd

    def send_frame(self, seq: int, command: str, frame: bytes):
        """发送已经构造好的帧（用于 Push Ack 等显式 seq 场景）。"""
        self._send_raw(frame)
        return seq, command

    def send_ack(self, header_seq_id: int):
        """发送直播推送 Ack：回显 header seqId，不新增/不递增 seq。"""
        seq, cmd, frame = self.protos.PushAck_Request(header_seq_id)
        self._send_raw(frame)
        return seq, cmd

    def request(self, command: str, payload=None, *, expected_commands: list[str] | tuple[str, ...] | None = None,
                timeout: float | None = None, **kwargs):
        """发送请求并等待匹配 seqId/command 的下行响应，返回 DownstreamPayload。"""
        seq, cmd, frame = self.protos.encode(command, payload, **kwargs)
        expected = tuple(expected_commands or (command,))
        pending: dict[str, Any] = {'event': threading.Event(), 'result': None, 'error': None, 'commands': expected}
        with self._lock:
            self._pending[seq] = pending
        try:
            self._send_raw(frame)
        except Exception:
            with self._lock:
                self._pending.pop(seq, None)
            raise
        wait_timeout = self.request_timeout if timeout is None else timeout
        if not pending['event'].wait(wait_timeout):
            with self._lock:
                self._pending.pop(seq, None)
            raise WSTimeoutError(f'等待 {command} 响应超时')
        if pending['error'] is not None:
            raise pending['error']
        return pending['result']

    def _abort_attempt(self):
        """结束一次失败的连接尝试，不改变 _closing 的外部关闭语义。"""
        transport = self._transport
        if transport is not None:
            try:
                transport.close()
            except Exception:
                pass
        thread = self._thread
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=2.0)
        self._mark_closed()

    def close(self):
        """关闭连接并唤醒所有等待中的请求。"""
        with self._lock:
            self._closing = True
            transport = self._transport
        if transport is not None:
            try:
                transport.close()
            except Exception:
                pass
        thread = self._thread
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=2.0)
        self._mark_closed()
        with self._lock:
            self._closing = True
