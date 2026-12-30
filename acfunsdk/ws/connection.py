# coding=utf-8
# mypy: disable-error-code=attr-defined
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

DEFAULT_ORIGIN = 'https://live.acfun.cn'
DEFAULT_USER_AGENT = 'kuaishou 1.9.0.200'
CLOSE_WAIT_SECONDS = 0.2


def _default_links() -> list[str]:
    links = list(getattr(AcSource, 'websocket_links', []) or [])
    for item in list(getattr(AcSource, 'websocket_fallback_links', []) or []):
        if item not in links:
            links.append(item)
    return links


class WebSocketTransport:
    """基于 websocket-client 的同步传输；run() 阻塞，send()/close() 可从其他线程调用。"""

    def __init__(self, url: str, origin: str | None = None, user_agent: str | None = None,
                 cookie: str | None = None):
        self.url = url
        self.origin = origin or getattr(AcSource, 'websocket_origin', None) or DEFAULT_ORIGIN
        self.user_agent = user_agent or getattr(AcSource, 'websocket_user_agent', None) or DEFAULT_USER_AGENT
        self.cookie = cookie
        self.ws = None
        self._close_requested = False
        self._close_lock = threading.Lock()

    def run(self, on_open, on_message, on_error, on_close):
        """启动 WebSocketApp 事件循环，直到连接关闭（单个 Origin 头，关闭 WS 层 ping）。"""
        headers = [f'User-Agent: {self.user_agent}']

        def _on_open(ws):
            on_open()
            if self._close_requested:
                try:
                    ws.close(timeout=CLOSE_WAIT_SECONDS)
                except Exception:
                    pass

        self.ws = websocket.WebSocketApp(
            self.url, header=headers, cookie=self.cookie,
            on_open=_on_open,
            on_message=lambda ws, message: on_message(message),
            on_error=lambda ws, error: on_error(error),
            on_close=lambda ws, code, message: on_close(code, message),
        )
        # ping_interval=0 关闭 WS 层 ping；ping_timeout 仅作为 Dispatcher 的 select 轮询上限，
        # 使 Linux 上 close() 后读取线程也能在有界时间内退出（不会等默认 10 秒）。
        self.ws.run_forever(ping_interval=0, ping_timeout=0.5, skip_utf8_validation=True,
                            origin=self.origin, suppress_origin=False)

    def send(self, data: bytes):
        """发送一个二进制帧。"""
        ws = self.ws
        if ws is None or getattr(ws, 'sock', None) is None:
            raise WSClosed('WebSocket 尚未连接')
        ws.send(data, opcode=websocket.ABNF.OPCODE_BINARY)

    def close(self):
        """关闭底层 WebSocket；最多等待 CLOSE_WAIT_SECONDS 秒的 close 帧，避免对端不回包时长时间阻塞。"""
        self._close_requested = True
        ws = self.ws
        if ws is None:
            return
        with self._close_lock:
            try:
                ws.close(timeout=CLOSE_WAIT_SECONDS)
            except Exception:
                try:
                    sock = getattr(ws, 'sock', None)
                    if sock is not None:
                        sock.shutdown()
                except Exception:
                    pass


class Connection:
    """一条 WebSocket 连接的生命周期与请求/响应管理。"""

    def __init__(self, auth: WsAuth, *, role: str = 'live', ws_links: list[str] | tuple[str, ...] | None = None,
                 origin: str | None = None, request_timeout: float = 10.0,
                 transport_factory: Callable[[str, str], object] | None = None, start_index: int = 0,
                 user_agent: str | None = None, cookie: str | None = None):
        self.auth = auth
        self.role = role
        self.ws_links = list(ws_links) if ws_links is not None else _default_links()
        if not self.ws_links:
            raise WSConnectionError('没有可用的 WebSocket 地址')
        self.origin = origin or getattr(AcSource, 'websocket_origin', None) or DEFAULT_ORIGIN
        self.user_agent = user_agent or getattr(AcSource, 'websocket_user_agent', None) or DEFAULT_USER_AGENT
        self.cookie = cookie
        self.request_timeout = float(request_timeout)
        if transport_factory is not None:
            self.transport_factory = transport_factory
        else:
            self.transport_factory = lambda url, origin: WebSocketTransport(
                url, origin, self.user_agent, self.cookie)
        self.protos = ProtosMaker(auth, role=role)
        self.on_downstream: Callable | None = None
        self.on_close: Callable | None = None
        self.on_register: Callable | None = None
        self.on_response: Callable | None = None
        self.on_send: Callable | None = None
        self._transport: Any = None
        self._thread: threading.Thread | None = None
        self._lock = threading.RLock()
        self._start_lock = threading.Lock()
        self._pending: dict[int, dict[str, Any]] = {}
        self._registered = threading.Event()
        self._closed = threading.Event()
        self._closing = False
        self._starting = False
        self._connect_error: Exception | None = None
        self._close_notified = False
        self._attempt = int(start_index)
        self._generation = 0
        self._close_epoch = 0

    @property
    def is_open(self) -> bool:
        """注册完成且连接未关闭时为 True。"""
        return (self._registered.is_set() and not self._closed.is_set()
                and self._connect_error is None and not self._closing)

    def set_on_downstream(self, callback: Callable | None):
        """设置未被 pending 匹配的下行消息回调。"""
        self.on_downstream = callback

    def set_on_close(self, callback: Callable | None):
        """设置连接关闭回调。"""
        self.on_close = callback

    def set_on_register(self, callback: Callable | None):
        """设置 Basic.Register 响应回调（兼容层用）。"""
        self.on_register = callback

    def set_on_response(self, callback: Callable | None):
        """设置命中 pending 的响应回调（兼容层 reader 用）。"""
        self.on_response = callback

    def set_on_send(self, callback: Callable | None):
        """设置握手帧发送记录回调（兼容层 tasks/commands 记账用）。"""
        self.on_send = callback

    def start(self, timeout: float | None = None):
        """启动连接并等待 Basic.Register 完成；失败抛出 WS 异常。"""
        with self._start_lock:
            return self._start(timeout)

    def _start(self, timeout: float | None = None):
        with self._lock:
            if self._thread is not None and self._thread.is_alive() and self.is_open:
                return self
            self._closing = False
            self._closed.clear()
            self._registered.clear()
            self._connect_error = None
            self._close_notified = False
            self._starting = True
            start_epoch = self._close_epoch
        total = self.request_timeout if timeout is None else float(timeout)
        deadline = time.monotonic() + total
        last_error: Exception | None = None
        try:
            total_links = len(self.ws_links)
            for idx in range(total_links):
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    last_error = last_error or WSTimeoutError('等待 WebSocket 注册响应超时')
                    break
                attempts_left = max(1, total_links - idx)
                attempt_timeout = remaining / attempts_left
                with self._lock:
                    if self._closing or self._close_epoch != start_epoch:
                        raise WSClosed('WebSocket 已关闭')
                    self._generation += 1
                    gen = self._generation
                    self._registered.clear()
                    self._closed.clear()
                    self._connect_error = None
                    self._close_notified = False
                    url = self.ws_links[self._attempt % len(self.ws_links)]
                    self._attempt += 1
                    try:
                        transport = self.transport_factory(url, self.origin)
                    except Exception as exc:
                        last_error = WSConnectionError(f'创建 WebSocket 传输失败: {exc}')
                        continue
                    self._transport = transport
                    thread = threading.Thread(target=self._run_transport, args=(transport, gen),
                                              name='acfunsdk-ws', daemon=True)
                    self._thread = thread
                    thread.start()
                if self._registered.wait(attempt_timeout):
                    with self._lock:
                        if self._closing or self._close_epoch != start_epoch:
                            raise WSClosed('WebSocket 已关闭')
                        if self._connect_error is None:
                            self._starting = False
                            return self
                        last_error = self._connect_error
                else:
                    last_error = WSTimeoutError('等待 WebSocket 注册响应超时')
                self._abort_attempt(transport, thread, gen)
                if isinstance(last_error, WSRemoteError):
                    # 业务/鉴权拒绝：换端点没有意义，直接抛出
                    break
            if last_error is None:
                last_error = WSConnectionError('WebSocket 连接失败')
            raise last_error
        finally:
            with self._lock:
                self._starting = False

    def _run_transport(self, transport, gen: int):
        try:
            transport.run(
                lambda: self._handle_open(gen),
                lambda message: self._handle_message(message, gen),
                lambda error: self._handle_error(error, gen),
                lambda code=None, message=None: self._handle_close(code, message, gen),
            )
        except Exception as exc:
            logger.debug('WebSocket transport stopped: %s', exc)
            if gen == self._generation and not self._closing:
                self._connect_error = WSConnectionError(str(exc))
                self._registered.set()
        finally:
            self._mark_closed(gen)

    def _notify(self, callback: Callable | None, header, payload):
        if callback is None:
            return
        try:
            callback(header, payload)
        except Exception:
            logger.exception('WebSocket 下行回调异常')

    def _handle_open(self, gen: int):
        if gen != self._generation or self._closing or self._closed.is_set():
            return
        try:
            seq, command, frame = self.protos.BasicRegister_Request()
            if self.on_send is not None:
                try:
                    self.on_send(seq, command, frame)
                except Exception:
                    logger.exception('WebSocket on_send 回调异常')
            self._send_raw(frame)
        except Exception as exc:
            if gen == self._generation:
                self._connect_error = exc if isinstance(exc, (WSClosed, WSConnectionError, WSProtocolError)) else WSConnectionError(str(exc))
                self._registered.set()

    def _handle_message(self, raw, gen: int):
        if gen != self._generation or self._closing or self._closed.is_set():
            return
        if isinstance(raw, str):
            raw = raw.encode('utf-8')
        try:
            header, payload = decode_frame(raw, self.auth, self.protos.session_key, 'downstream')
        except Exception as exc:
            logger.warning('WebSocket 解码失败: %s', exc)
            if not self._registered.is_set():
                self._connect_error = exc if isinstance(exc, WSProtocolError) else WSProtocolError(str(exc))
                self._registered.set()
            return
        command = getattr(payload, 'command', '')
        seq_id = int(getattr(header, 'seqId', 0) or 0)
        error_code = int(getattr(payload, 'errorCode', 0) or 0)
        error_msg = getattr(payload, 'errorMsg', '') or ''
        if command == 'Basic.Register':
            if error_code:
                self._connect_error = WSRemoteError(error_msg or f'Register error {error_code}',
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
            self._notify(self.on_register, header, payload)
            if not self._closing:
                self._registered.set()
            return
        if not self._registered.is_set() and error_code:
            # 真实网关可能在 Register 拒绝时返回 command="" 的错误帧，仅 PacketHeader.seqId 回显
            self._connect_error = WSRemoteError(error_msg or f'Register error {error_code}',
                                                code=error_code, command=command or 'Basic.Register',
                                                seq_id=seq_id)
            self._registered.set()
            return
        is_push = command.startswith('Push.')
        pending = None
        if not is_push:
            with self._lock:
                pending = self._pending.pop(seq_id, None)
        if pending is not None:
            if error_code:
                pending['error'] = WSRemoteError(error_msg or f'error {error_code}',
                                                 code=error_code, command=command, seq_id=seq_id)
            elif pending['commands'] and command not in pending['commands']:
                pending['error'] = WSProtocolError(
                    f'响应命令不匹配: 期望 {pending["commands"]}，收到 {command}')
            else:
                pending['result'] = payload
            pending['event'].set()
            self._notify(self.on_response, header, payload)
            return
        self._notify(self.on_downstream, header, payload)

    def _handle_error(self, error, gen: int):
        if gen != self._generation or self._closing:
            return
        if not self._closing:
            self._connect_error = WSConnectionError(str(error))
            self._registered.set()
        self._fail_pending(self._connect_error or WSConnectionError(str(error)))

    def _handle_close(self, code=None, message=None, gen: int = 0):
        if gen != self._generation or self._closing:
            return
        if not self._closing and self._connect_error is None:
            self._connect_error = WSConnectionError(f'WebSocket 已关闭: {code} {message or ""}')
            self._registered.set()
        self._mark_closed(gen)

    def _mark_closed(self, gen: int):
        with self._lock:
            if gen != self._generation:
                return
            self._closed.set()
            if not self._registered.is_set():
                if self._connect_error is None:
                    self._connect_error = WSClosed('WebSocket 已关闭')
                self._registered.set()
            notify = (not self._close_notified) and not self._starting and not self._closing
            if notify:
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
        if self._closing or self._closed.is_set():
            raise WSClosed('WebSocket 已关闭')
        transport = self._transport
        if transport is None:
            raise WSClosed('WebSocket 尚未连接')
        try:
            transport.send(frame)
        except WSClosed:
            raise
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

    @staticmethod
    def _safe_close_transport(transport):
        try:
            transport.close()
        except Exception:
            pass

    def _abort_attempt(self, transport, thread, gen: int):
        """结束一次失败的连接尝试；close 放后台执行，避免 close 成本侵蚀后续端点预算。"""
        if transport is not None:
            closer = threading.Thread(target=self._safe_close_transport, args=(transport,),
                                      name='acfunsdk-ws-abort', daemon=True)
            closer.start()
            closer.join(timeout=0.05)
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=0.1)
        self._mark_closed(gen)

    def close(self):
        """关闭连接并唤醒所有等待中的请求。"""
        with self._lock:
            self._close_epoch += 1
            self._closing = True
            gen = self._generation
            transport = self._transport
            thread = self._thread
            # 保留回调：Connection.start() 支持 close() 后复用；迟到的旧帧已由
            # generation/_closing 检查拦截，不需要清空回调。
        if transport is not None:
            try:
                transport.close()
            except Exception:
                pass
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=1.0)
        with self._lock:
            if self._generation == gen:
                self._transport = None
                self._thread = None
                self._starting = False
        self._mark_closed(gen)
