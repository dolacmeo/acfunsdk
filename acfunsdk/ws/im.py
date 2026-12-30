# coding=utf-8
"""私信 WebSocket：AcIM 客户端、请求响应、推送事件与内容解码。"""
from __future__ import annotations

# mypy: disable-error-code=attr-defined
import base64
import collections
import logging
import queue
import random
import threading
import time
from dataclasses import dataclass, field
from typing import Any

from ..exceptions import NotInCar
from ._adapters import AcerCredentialAdapter, AcerImageUploader
from .acws import AcWebSocket
from ._proto import (
    SessionListRequest_pb2, SessionListResponse_pb2, SyncCookie_pb2, SessionCreateRequest_pb2, SessionCreateResponse_pb2, SessionRemoveRequest_pb2, SendMessageResponse_pb2,
    PullOldRequest_pb2, PullOldResponse_pb2, Message_pb2, Image_pb2, Text_pb2,
    ClientConfigGetRequest_pb2,
)
from .codec import _next_client_seq as _next_global_client_seq, message_to_dict
from .connection import Connection
from .exceptions import WSClosed, WSConnectionError, WSProtocolError, WSRemoteError, WSTimeoutError

__author__ = 'dolacmeo'

__all__ = ('IMEvent', 'AcIM')

logger = logging.getLogger(__name__)

_SENTINEL = object()
_PREBUFFER_MAX = 256
_PUSH_UNHANDLED = (
    'Push.Sesssion', 'Push.SyncSession', 'Push.DataUpdate', 'Push.Message.PassThrough',
    'Push.Channel.Message', 'Push.Group.Message', 'Push.Channel.BasicInfo.Changed',
)


@dataclass(frozen=True)
class IMEvent:
    """一条私信事件：command/seq_id/payload/raw_data/received_at。"""
    command: str
    seq_id: int = 0
    payload: Any = None
    raw_data: Any = None
    received_at: float = field(default_factory=time.time)


class AcIM(AcWebSocket):
    """私信 WebSocket 客户端：会话列表、历史消息、发送与推送事件。"""

    def __init__(self, acer=None, ws_links: list[str] | None = None, *, auth_provider=None,
                 image_uploader=None, request_timeout: float = 10.0, auto_reconnect: bool = True,
                 max_queue_size: int = 0, origin: str | None = None, reconnect_delay: float = 2.0,
                 max_reconnect_attempts: int = 5, transport_factory=None, on_event=None,
                 user_agent: str | None = None, cookie: str | None = None):
        self.acer = acer
        self.ws_links = list(ws_links) if ws_links is not None else None
        self.auth_provider = auth_provider
        self.image_uploader = image_uploader
        self.request_timeout = float(request_timeout)
        self.auto_reconnect = bool(auto_reconnect)
        self.max_queue_size = int(max_queue_size or 0)
        self.origin = origin
        self.user_agent = user_agent
        self.cookie = cookie
        self.reconnect_delay = float(reconnect_delay)
        self.max_reconnect_attempts = int(max_reconnect_attempts or 0)
        self.transport_factory = transport_factory
        self.on_event = on_event
        self._events: queue.Queue = queue.Queue()
        self._prebuffer: collections.deque = collections.deque(maxlen=_PREBUFFER_MAX)
        self._events_enabled = on_event is not None
        self._sentinel_sent = False
        self._start_lock = threading.Lock()
        self._close_lock = threading.RLock()
        self._reconnect_lock = threading.Lock()
        self._event_lock = threading.RLock()
        self._stop_event = threading.Event()
        self._connecting = False
        self._endpoint_index = 0
        self._close_generation = 0
        self._closing = False
        self._fatal = False
        self._started = False
        self._connected = False
        self._ready = False
        self._conn: Connection | None = None
        self._dispatcher_thread: threading.Thread | None = None
        self._reconnect_thread: threading.Thread | None = None
        self._reader_thread: threading.Thread | None = None
        self._reader_thread_queue: queue.Queue | None = None
        self._reader_queue: queue.Queue = queue.Queue()
        self._closed_event = threading.Event()
        self._ready_event = threading.Event()
        self._sessions: dict | None = None
        self._session_list_retried = False
        self._status = 'Stopped'
        self._client_seq = 0
        self._dropped = 0
        self._last_backpressure = 0.0
        self._reader_dropped = 0
        self._finalizing = False
        self._session_request_inflight = False
        self._last_fatal_error: WSRemoteError | None = None
        self.tasks = {}
        self.commands = {}
        if self.acer is not None:
            self._ensure_providers()

    @property
    def ready(self) -> bool:
        """首次会话列表是否已经到达。"""
        return self._ready

    @property
    def sessions(self) -> dict | None:
        """最近一次会话列表响应（原始 dict）。"""
        return self._sessions

    @property
    def status(self) -> str:
        """当前连接状态描述。"""
        return self._status

    @property
    def connected(self) -> bool:
        """WebSocket 注册是否完成。"""
        return self._connected

    @property
    def dropped_events(self) -> int:
        """因队列上限丢弃的事件数。"""
        return self._dropped

    def _ensure_providers(self):
        if self.auth_provider is None and self.acer is not None:
            self.auth_provider = AcerCredentialAdapter(self.acer, stable_did=True)
        if self.image_uploader is None and self.acer is not None:
            self.image_uploader = AcerImageUploader(self.acer)

    def _set_status(self, state: str, detail: str = '', code: int = 0):
        self._status = state
        self._emit(IMEvent(command='status', payload={'state': state, 'detail': detail, 'errorCode': code}))

    @staticmethod
    def _classify_error(code: int) -> str:
        if code in (10004, 10025, 10026, 10027, 10028, 10032):
            return 'LoginRequired'
        if code in (10002, 10020):
            return 'Disabled'
        return 'Failed'

    def _handle_remote_error(self, exc: WSRemoteError, *, emit_event: bool = True, raw=None):
        """统一处理远端错误码：更新状态、发事件，LoginRequired/Disabled 置 fatal 并关闭。"""
        code = int(exc.code or 0)
        state = self._classify_error(code)
        fatal = state in ('LoginRequired', 'Disabled')
        if fatal:
            self._fatal = True
            self._last_fatal_error = exc
        self._status = state
        if emit_event and not self._closing:
            self._emit(IMEvent(command='error', seq_id=int(exc.seq_id or 0),
                               payload={'errorCode': code, 'errorMsg': str(exc)}, raw_data=raw))
            self._emit(IMEvent(command='status', payload={'state': state, 'detail': str(exc), 'errorCode': code}))
        if fatal:
            self._finalize_terminal(error=exc)

    def start(self, timeout: float | None = None):
        """启动私信连接并等待 Basic.Register 完成；未登录抛 NotInCar。"""
        with self._start_lock:
            return self._start(timeout)

    def _start(self, timeout: float | None = None):
        with self._close_lock:
            need_wait = self._finalizing and not self._closed_event.is_set()
        if need_wait:
            self._closed_event.wait(5.0)
        if self._started and self._conn is not None and self._conn.is_open:
            return self
        if self._reconnect_thread is not None and self._reconnect_thread.is_alive():
            wait_timeout = self.request_timeout if timeout is None else timeout
            deadline = time.monotonic() + wait_timeout
            while self._reconnect_thread.is_alive() and time.monotonic() < deadline:
                if self._closing or self._closed_event.is_set():
                    raise WSClosed('WebSocket 已关闭')
                if self._conn is not None and self._conn.is_open:
                    return self
                self._reconnect_thread.join(0.05)
            if self._closing or self._closed_event.is_set():
                raise WSClosed('WebSocket 已关闭')
            if self._conn is not None and self._conn.is_open:
                return self
            raise WSTimeoutError('等待私信重连完成超时')
        close_generation = self._close_generation
        self._ensure_providers()
        if self.auth_provider is None:
            raise RuntimeError('缺少私信认证信息')
        auth = self.auth_provider.auth()
        if not auth.is_logined:
            raise NotInCar('先登录啊！')
        with self._close_lock:
            if self._close_generation != close_generation:
                raise WSClosed('WebSocket 已关闭')
            self._closing = False
            self._fatal = False
            self._started = True
            old_dispatcher = self._dispatcher_thread
            if old_dispatcher is not None and old_dispatcher.is_alive():
                self._close_events()
                if old_dispatcher is not threading.current_thread():
                    old_dispatcher.join(timeout=1.0)
            self._events = queue.Queue()
            self._reader_queue = queue.Queue()
            self._reader_thread_queue = None
            self._prebuffer.clear()
            self._finalizing = False
            self._session_request_inflight = False
            self._last_fatal_error = None
            self._sentinel_sent = False
            self._stop_event.clear()
            self._closed_event.clear()
            self._ready_event.clear()
            self._ready = False
            self._connected = False
            self._connecting = True
            self._status = 'Connecting'
        self._start_dispatcher()
        state = None
        try:
            self._connect_and_register(timeout=timeout)
        except Exception as exc:
            if isinstance(exc, WSRemoteError):
                state = self._classify_error(exc.code or 0)
                if state in ('LoginRequired', 'Disabled'):
                    self._fatal = True
                self._status = state
            if not isinstance(exc, WSClosed):
                code = int(getattr(exc, 'code', 0) or 0)
                self._emit(IMEvent(command='error', payload={'errorCode': code, 'errorMsg': str(exc)}))
                if state is not None:
                    self._emit(IMEvent(command='status', payload={
                        'state': state, 'detail': str(exc), 'errorCode': code}))
            self._started = False
            self._connecting = False
            self.close()
            if state is not None:
                self._status = state
            raise
        if self._closing or self._closed_event.is_set():
            error = self._last_fatal_error or WSClosed('WebSocket 已关闭')
            self._started = False
            raise error
        self._start_dispatcher()
        return self

    def _connect_and_register(self, timeout: float | None = None):
        if self._closing:
            raise WSClosed('WebSocket 已关闭')
        self._ready = False
        self._ready_event.clear()
        self._sessions = None
        auth = self.auth_provider.auth()
        conn = Connection(auth, role='im', ws_links=self.ws_links, origin=self.origin,
                          request_timeout=self.request_timeout, transport_factory=self.transport_factory,
                          start_index=self._endpoint_index, user_agent=self.user_agent,
                          cookie=self.cookie)
        conn.set_on_downstream(self._handle_downstream)
        conn.set_on_close(self._handle_connection_close)
        conn.set_on_response(self._enqueue_reader)
        conn.set_on_register(self._enqueue_reader)
        self._conn = conn
        self._connecting = True
        try:
            conn.start(timeout=timeout)
        finally:
            self._endpoint_index = conn._attempt
        if self._closing:
            conn.close()
            raise WSClosed('WebSocket 已关闭')
        self._connecting = False
        self._connected = True
        self._session_list_retried = False
        self._set_status('Registered')
        self._send_auto_handshake()

    def _send_auto_handshake(self):
        conn = self._conn
        if conn is None:
            return
        try:
            config = ClientConfigGetRequest_pb2.ClientConfigGetRequest()
            config.version = 1
            conn.send_command('Basic.ClientConfigGet', config)
            session_req = SessionListRequest_pb2.SessionListRequest()
            session_req.categoryId = 0
            conn.send_command('Message.Session', session_req)
        except WSConnectionError:
            raise
        except Exception as exc:
            raise WSConnectionError(f'发送 IM 初始化命令失败: {exc}') from exc

    def _start_dispatcher(self):
        if self.on_event is None:
            return
        if self._dispatcher_thread is not None and self._dispatcher_thread.is_alive():
            return
        self._dispatcher_thread = threading.Thread(target=self._dispatch_loop, name='acfunsdk-im-events', daemon=True)
        self._dispatcher_thread.start()

    def _dispatch_loop(self):
        while True:
            item = self._events.get()
            if item is _SENTINEL:
                return
            if isinstance(item, Exception):
                continue
            try:
                self.on_event(item)
            except Exception:
                logger.exception('私信事件回调异常')

    def _reader_overridden(self) -> bool:
        return getattr(self.reader, '__func__', None) is not AcIM.reader

    def _ensure_reader_thread(self):
        reader_queue = self._reader_queue
        thread = self._reader_thread
        if (thread is not None and thread.is_alive()
                and self._reader_thread_queue is reader_queue):
            return
        thread = threading.Thread(target=self._reader_loop, args=(reader_queue,),
                                  name='acfunsdk-im-reader', daemon=True)
        self._reader_thread = thread
        self._reader_thread_queue = reader_queue
        thread.start()

    def _reader_loop(self, reader_queue: queue.Queue):
        while True:
            item = reader_queue.get()
            if item is _SENTINEL:
                return
            try:
                self.reader(*item)
            except Exception:
                logger.exception('私信兼容回调 reader 异常')

    def _put_reader(self, item):
        if self._reader_queue.qsize() >= 1024:
            try:
                self._reader_queue.get_nowait()
                self._reader_dropped += 1
            except queue.Empty:
                pass
        self._reader_queue.put(item)

    def _enqueue_reader(self, header, payload):
        if self._closing or self._closed_event.is_set():
            return
        if not self._reader_overridden():
            return
        seq_id = int(getattr(header, 'seqId', 0) or 0)
        command = getattr(payload, 'command', '')
        result = None
        try:
            if self._conn is not None:
                _, command, result = self._conn.protos.decode_payload(header, payload)
        except Exception:
            result = None
        self._put_reader((seq_id, command, result))
        self._ensure_reader_thread()

    def _handle_downstream(self, header, payload):
        if self._closing:
            return
        self._dispatch_downstream(header, payload)
        if self._closing:
            return
        self._enqueue_reader(header, payload)

    def reader(self, seq_id: int, command, result):
        """兼容旧接口：收到下行消息后在独立线程调用，默认不处理。"""
        pass

    def _dispatch_downstream(self, header, payload):
        command = getattr(payload, 'command', '')
        seq_id = int(getattr(header, 'seqId', 0) or 0)
        error_code = int(getattr(payload, 'errorCode', 0) or 0)
        if error_code:
            exc = WSRemoteError(getattr(payload, 'errorMsg', '') or f'error {error_code}', code=error_code,
                                command=command, seq_id=seq_id)
            self._handle_remote_error(exc, emit_event=True, raw=message_to_dict(payload))
            return
        if command == 'Message.Session':
            if self._session_request_inflight:
                return
            msg = SessionListResponse_pb2.SessionListResponse()
            try:
                msg.ParseFromString(payload.payloadData)
            except Exception as exc:
                self._emit(IMEvent(command='error', seq_id=seq_id, payload={'error': str(exc)}))
                return
            data = message_to_dict(msg)
            self._sessions = data
            self._ready = True
            self._ready_event.set()
            self._set_status('Ready', f"{len(msg.sessions)} conversation(s)")
            if not msg.sessions and not self._session_list_retried:
                self._session_list_retried = True
                try:
                    req = SessionListRequest_pb2.SessionListRequest()
                    req.categoryId = 0
                    if msg.HasField('syncCookie'):
                        req.syncCookie.CopyFrom(msg.syncCookie)
                    else:
                        req.syncCookie.CopyFrom(SyncCookie_pb2.SyncCookie())
                    if self._conn is not None:
                        self._conn.send_command('Message.Session', req)
                except Exception:
                    logger.debug('重试 IM 会话列表失败', exc_info=True)
            return
        if command == 'Message.PullOld':
            msg = PullOldResponse_pb2.PullOldResponse()
            try:
                msg.ParseFromString(payload.payloadData)
            except Exception as exc:
                self._emit(IMEvent(command='error', seq_id=seq_id, payload={'error': str(exc)}))
                return
            for item in msg.messages:
                self._emit_message(item, command)
            return
        if command == 'Push.Message':
            msg = Message_pb2.Message()
            try:
                msg.ParseFromString(payload.payloadData)
            except Exception as exc:
                self._emit(IMEvent(command='error', seq_id=seq_id, payload={'error': str(exc)}))
                return
            self._emit_message(msg, command)
            return
        if command in ('Basic.KeepAlive', 'Basic.Ping', 'Basic.ClientConfigGet', 'Basic.Unregister'):
            return
        if command in _PUSH_UNHANDLED or command.startswith('Push.Channel.') or command.startswith('Push.Group.'):
            self._emit(IMEvent(command=command, seq_id=seq_id, payload=None,
                               raw_data=base64.standard_b64encode(payload.payloadData).decode('ascii')))
            return
        self._emit(IMEvent(command=command or 'unknown', seq_id=seq_id, payload=None,
                           raw_data=base64.standard_b64encode(payload.payloadData).decode('ascii')))

    def _emit_message(self, msg, command: str):
        content_type = int(msg.contentType)
        if content_type == 100:
            return
        data = message_to_dict(msg)
        from_uid = int(getattr(msg.fromUser, 'uid', 0) or 0)
        to_uid = int(getattr(msg.toUser, 'uid', 0) or 0)
        my_uid = int(self.auth_provider.auth().uid) if self.auth_provider is not None else 0
        payload = {
            'contentType': content_type, 'message': data,
            'sessionUid': str(to_uid if from_uid == my_uid else from_uid),
        }
        try:
            if content_type == 0:
                text = Text_pb2.Text()
                text.ParseFromString(msg.content)
                payload['text'] = text.text
            elif content_type == 1:
                image = Image_pb2.Image()
                image.ParseFromString(msg.content)
                payload['image'] = message_to_dict(image)
        except Exception:
            payload['content_raw'] = base64.standard_b64encode(bytes(msg.content)).decode('ascii')
        if 'text' not in payload and 'image' not in payload and 'content_raw' not in payload:
            payload['content_raw'] = base64.standard_b64encode(bytes(msg.content)).decode('ascii')
        self._emit(IMEvent(command=command, seq_id=int(msg.seqId), payload=payload, raw_data=data))

    def _enable_events(self):
        with self._event_lock:
            if self._events_enabled:
                return
            self._events_enabled = True
            buffered = list(self._prebuffer)
            self._prebuffer.clear()
            for item in buffered:
                if isinstance(item, Exception):
                    self._events.put(item)
                elif item is _SENTINEL:
                    self._events.put(_SENTINEL)
                else:
                    self._queue_event_locked(item)

    def _queue_event(self, event):
        with self._event_lock:
            self._queue_event_locked(event)

    def _queue_event_locked(self, event):
        if self.max_queue_size > 0:
            while self._events.qsize() >= self.max_queue_size:
                try:
                    evicted = self._events.get_nowait()
                except queue.Empty:
                    break
                if not (isinstance(evicted, IMEvent) and evicted.command == 'status'
                        and isinstance(evicted.payload, dict)
                        and evicted.payload.get('state') == 'WSBackpressure'):
                    self._dropped += 1
        self._events.put(event)
        # max_queue_size==1 时保留最新事件，不插入背压标记（丢弃数见 dropped_events）。
        if (self.max_queue_size > 1 and self._dropped
                and time.monotonic() - self._last_backpressure >= 1.0):
            self._last_backpressure = time.monotonic()
            while self._events.qsize() >= self.max_queue_size:
                try:
                    evicted = self._events.get_nowait()
                except queue.Empty:
                    break
                if not (isinstance(evicted, IMEvent) and evicted.command == 'status'
                        and isinstance(evicted.payload, dict)
                        and evicted.payload.get('state') == 'WSBackpressure'):
                    self._dropped += 1
            self._events.put(IMEvent(command='status', payload={
                'state': 'WSBackpressure', 'detail': '', 'errorCode': 0, 'dropped': self._dropped}))

    def _emit(self, event: IMEvent):
        if self._closing:
            return
        with self._event_lock:
            if not self._events_enabled:
                self._prebuffer.append(event)
                return
            self._queue_event_locked(event)

    def _handle_connection_close(self):
        self._connected = False
        self._ready = False
        self._ready_event.clear()
        if self._closing or self._fatal:
            self._closed_event.set()
            return
        if self._connecting:
            return
        if self.auto_reconnect:
            self._trigger_reconnect()
            return
        self._set_status('Stopped')
        self._finalize_terminal()

    def _trigger_reconnect(self) -> bool:
        if self._closing or self._fatal or not self.auto_reconnect:
            return False
        with self._reconnect_lock:
            if self._closing or self._fatal or not self.auto_reconnect:
                return False
            if self._reconnect_thread is not None and self._reconnect_thread.is_alive():
                return False
            thread = threading.Thread(target=self._reconnect_loop, name='acfunsdk-im-reconnect', daemon=True)
            self._reconnect_thread = thread
            thread.start()
            return True

    def _close_current_connection(self):
        conn = self._conn
        if conn is not None:
            try:
                conn.set_on_close(None)
                conn.set_on_downstream(None)
                conn.set_on_response(None)
                conn.set_on_register(None)
                conn.close()
            except Exception:
                pass

    def _reconnect_loop(self):
        attempt = 0
        while not self._closing and not self._fatal:
            if self.max_reconnect_attempts and attempt >= self.max_reconnect_attempts:
                error = WSConnectionError(f'私信重连尝试耗尽（{attempt} 次）')
                self._close_current_connection()
                self._connected = False
                self._connecting = False
                self._emit(IMEvent(command='error', payload={'errorCode': 0, 'errorMsg': str(error)}))
                self._set_status('Failed', 'reconnect attempts exhausted')
                self._finalize_terminal(error=error)
                return
            delay = self.reconnect_delay * (2 ** attempt)
            if delay > 0:
                delay = min(delay * random.uniform(0.7, 1.3), 32.0)
            if self._stop_event.wait(delay) or self._closing or self._fatal:
                return
            attempt += 1
            if self._closing or self._fatal:
                return
            self._set_status('Reconnecting', f'attempt {attempt} after {delay:g}s')
            try:
                self._close_current_connection()
                self._connect_and_register(timeout=self.request_timeout)
                if self._closing:
                    self._close_current_connection()
                    return
                self._start_dispatcher()
                return
            except WSRemoteError as exc:
                state = self._classify_error(exc.code or 0)
                if state in ('LoginRequired', 'Disabled'):
                    self._fatal = True
                    self._close_current_connection()
                    self._connected = False
                    self._connecting = False
                    self._status = state
                    self._emit(IMEvent(command='error', payload={
                        'errorCode': int(exc.code or 0), 'errorMsg': str(exc)}))
                    self._emit(IMEvent(command='status', payload={
                        'state': state, 'detail': str(exc), 'errorCode': int(exc.code or 0)}))
                    self._finalize_terminal(error=exc)
                    return
                self._close_current_connection()
                self._connected = False
                self._connecting = False
                logger.debug('IM 重连失败: %s', exc)
            except Exception as exc:
                self._close_current_connection()
                self._connected = False
                self._connecting = False
                logger.debug('IM 重连失败: %s', exc)

    def events(self):
        """逐条产出私信推送/事件；关闭或进入终态时正常结束；不可恢复错误会抛出 WS 异常。"""
        if self.on_event is not None:
            raise ValueError('已设置 on_event 回调，不能同时使用 events()')
        self._enable_events()
        return self._iter_events()

    def _iter_events(self):
        start_error: Exception | None = None
        if not self._started and not self._closing and not self._closed_event.is_set():
            try:
                self.start()
            except Exception as exc:
                start_error = exc
        while True:
            try:
                item = self._events.get(timeout=0.2)
            except queue.Empty:
                if start_error is not None:
                    raise start_error from None
                if self._closing or self._fatal:
                    return
                continue
            if item is _SENTINEL:
                if start_error is not None:
                    raise start_error
                return
            if isinstance(item, Exception):
                raise item
            yield item

    def _close_events(self):
        with self._event_lock:
            if self._sentinel_sent:
                return
            self._sentinel_sent = True
            if self._events_enabled:
                self._events.put(_SENTINEL)
            else:
                self._prebuffer.append(_SENTINEL)

    def _cleanup_resources(self, conn):
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass
        if self._reader_thread is not None and self._reader_thread.is_alive():
            (self._reader_thread_queue or self._reader_queue).put(_SENTINEL)
        for thread in (self._dispatcher_thread, self._reconnect_thread, self._reader_thread):
            if thread is not None and thread.is_alive() and thread is not threading.current_thread():
                thread.join(timeout=1.0)
        self._started = False
        self._connected = False
        self._ready = False
        self._closed_event.set()

    def _finalize_terminal(self, error: Exception | None = None):
        with self._close_lock:
            if self._finalizing:
                return
            self._finalizing = True
            self._closing = True
            self._stop_event.set()
            if self._connecting:
                self._connected = False
            with self._event_lock:
                if error is not None:
                    if self._events_enabled:
                        self._events.put(error)
                    else:
                        self._prebuffer.append(error)
                self._close_events()
            conn = self._conn
            if conn is not None:
                conn.set_on_close(None)
                conn.set_on_downstream(None)
                conn.set_on_response(None)
                conn.set_on_register(None)
        self._cleanup_resources(conn)

    def close(self):
        """关闭私信会话，尽力发送 Unregister 并释放连接。"""
        with self._close_lock:
            if self._finalizing:
                return
            self._finalizing = True
            self._close_generation += 1
            if self._status not in ('Stopped', 'LoginRequired', 'Disabled'):
                self._set_status('Stopped')
            self._closing = True
            self._stop_event.set()
            conn = self._conn
            if conn is not None and conn.is_open:
                try:
                    seq, cmd, frame = conn.protos.Unregister_Request()
                    conn.send_frame(seq, cmd, frame)
                except Exception:
                    pass
            self._close_events()
            if conn is not None:
                conn.set_on_close(None)
                conn.set_on_downstream(None)
                conn.set_on_response(None)
                conn.set_on_register(None)
        self._cleanup_resources(conn)

    def _request(self, command: str, payload, expected: list[str] | tuple[str, ...] | None = None):
        if self._fatal and self._last_fatal_error is not None and self._closing:
            raise self._last_fatal_error
        self.start()
        conn = self._conn
        if conn is None:
            raise WSClosed('私信连接未启动')
        try:
            return conn.request(command, payload, expected_commands=expected or (command,))
        except WSRemoteError as exc:
            self._handle_remote_error(exc)
            raise
        except WSClosed as exc:
            if self._last_fatal_error is not None:
                raise self._last_fatal_error from exc
            raise

    def get_sessions(self, refresh: bool = False):
        """获取私信会话列表；已就绪时返回最近一次结果，refresh=True 强制重新请求。"""
        self.start()
        if not refresh:
            if self._ready and self._sessions is not None:
                return self._sessions
            # 等待自动握手首次拉取的会话列表到达，避免重复请求
            deadline = time.monotonic() + self.request_timeout
            while time.monotonic() < deadline and not self._closing:
                if self._ready and self._sessions is not None:
                    return self._sessions
                self._ready_event.wait(0.05)
            if self._ready and self._sessions is not None:
                return self._sessions
            if self._closing or self._fatal:
                raise self._last_fatal_error or WSClosed('WebSocket 已关闭')
        self._session_request_inflight = True
        try:
            req = SessionListRequest_pb2.SessionListRequest()
            req.categoryId = 0
            resp = self._request('Message.Session', req, ('Message.Session',))
            msg = SessionListResponse_pb2.SessionListResponse()
            try:
                msg.ParseFromString(resp.payloadData)
            except Exception as exc:
                raise WSProtocolError(f'SessionListResponse 解析失败: {exc}') from exc
            data = message_to_dict(msg)
            self._sessions = data
            self._ready = True
            self._ready_event.set()
            if not msg.sessions and not self._session_list_retried:
                self._session_list_retried = True
                req2 = SessionListRequest_pb2.SessionListRequest()
                req2.categoryId = 0
                if msg.HasField('syncCookie'):
                    req2.syncCookie.CopyFrom(msg.syncCookie)
                else:
                    req2.syncCookie.CopyFrom(SyncCookie_pb2.SyncCookie())
                resp2 = self._request('Message.Session', req2, ('Message.Session',))
                msg2 = SessionListResponse_pb2.SessionListResponse()
                try:
                    msg2.ParseFromString(resp2.payloadData)
                except Exception as exc:
                    raise WSProtocolError(f'SessionListResponse 解析失败: {exc}') from exc
                data = message_to_dict(msg2)
                self._sessions = data
            self._set_status('Ready', f"{len(data.get('sessions', []))} conversation(s)")
            return data
        finally:
            self._session_request_inflight = False

    def open_session(self, uid: int):
        """创建与指定用户的私信会话，返回会话信息 dict。"""
        req = SessionCreateRequest_pb2.SessionCreateRequest()
        req.chatTarget.targetId = str(uid)
        req.chatTarget.targetType = 0
        resp = self._request('Session.Create', req, ('Session.Create',))
        msg = SessionCreateResponse_pb2.SessionCreateResponse()
        try:
            msg.ParseFromString(resp.payloadData)
        except Exception as exc:
            raise WSProtocolError(f'SessionCreateResponse 解析失败: {exc}') from exc
        return message_to_dict(msg)

    def close_session(self, uid: int) -> bool:
        """关闭与指定用户的私信会话。"""
        req = SessionRemoveRequest_pb2.SessionRemoveRequest()
        req.targetId = int(uid)
        req.strTargetId = str(uid)
        self._request('Message.SessionRemove', req, ('Message.SessionRemove',))
        return True

    def pull_messages(self, uid: int, min_seq: int, max_seq: int, count: int = 20):
        """按目标用户拉取历史私信，返回 PullOldResponse dict。"""
        req = PullOldRequest_pb2.PullOldRequest()
        req.target.appId = 0
        req.target.uid = int(uid)
        req.targetId = int(uid)
        req.strTargetId = str(uid)
        req.minSeq = int(min_seq)
        req.maxSeq = int(max_seq)
        req.count = int(count)
        resp = self._request('Message.PullOld', req, ('Message.PullOld',))
        msg = PullOldResponse_pb2.PullOldResponse()
        try:
            msg.ParseFromString(resp.payloadData)
        except Exception as exc:
            raise WSProtocolError(f'PullOldResponse 解析失败: {exc}') from exc
        for item in msg.messages:
            self._emit_message(item, 'Message.PullOld')
        return message_to_dict(msg)

    def _next_client_seq(self) -> int:
        return _next_global_client_seq()

    def _send_message(self, uid: int, content: bytes, content_type: int):
        req = Message_pb2.Message()
        req.clientSeqId = self._next_client_seq()
        req.timestampMs = int(time.time() * 1000)
        req.fromUser.appId = 13
        req.fromUser.uid = int(self.auth_provider.auth().uid)
        req.targetId = int(uid)
        req.toUser.appId = 13
        req.toUser.uid = int(uid)
        req.contentType = content_type
        req.content = content
        req.strTargetId = str(uid)
        resp = self._request('Message.Send', req, ('Message.Send',))
        msg = SendMessageResponse_pb2.SendMessageResponse()
        try:
            msg.ParseFromString(resp.payloadData)
        except Exception as exc:
            raise WSProtocolError(f'SendMessageResponse 解析失败: {exc}') from exc
        return message_to_dict(msg)

    def send_text(self, uid: int, content: str):
        """向指定用户发送文本私信，返回 SendMessageResponse dict（clientSeqId/messageTimestamp/seqId/content 等）。"""
        text = Text_pb2.Text()
        text.text = content
        return self._send_message(uid, text.SerializeToString(), 0)

    def send_image(self, uid: int, image_data: bytes):
        """上传并向指定用户发送图片私信，返回 SendMessageResponse dict（clientSeqId/messageTimestamp/seqId/content 等）。"""
        self.start()
        self._ensure_providers()
        if self.image_uploader is None:
            raise RuntimeError('缺少图片上传适配器')
        upload = self.image_uploader.upload(int(uid), image_data)
        uri = upload.get('uri') if isinstance(upload, dict) else None
        if not uri:
            raise WSRemoteError(f'私信图片上传失败: {upload}', command='im_image_upload')
        image = Image_pb2.Image()
        image.uri = uri
        image.width = 300
        image.height = 300
        image.contentLength = len(image_data)
        return self._send_message(uid, image.SerializeToString(), 1)

    def im_pull_message(self, uid: int, minSeq: int, maxSeq: int, count: int = 10):
        """按目标用户拉取历史私信（旧版参数名与默认 count=10 兼容）。"""
        return self.pull_messages(uid, minSeq, maxSeq, count)

    # 旧版 AcIM 方法名保留为兼容别名
    im_get_sessions = get_sessions
    im_session_start = open_session
    im_session_close = close_session
    im_send = send_text
    im_send_image = send_image

    @property
    def is_close(self) -> bool:  # type: ignore[override]
        """兼容旧属性：会话是否已关闭。"""
        return not self._started or self._closing

    @property
    def is_register_done(self) -> bool:  # type: ignore[override]
        """兼容旧属性：是否已完成注册。"""
        return self._connected

    @property
    def ws_link(self):  # type: ignore[override]
        """兼容旧属性：当前 WebSocket 地址。"""
        conn = self._conn
        if conn is not None and conn.ws_links:
            idx = max(0, conn._attempt - 1) % len(conn.ws_links)
            return conn.ws_links[idx]
        return None

    @property
    def protos(self):  # type: ignore[override]
        """兼容旧属性：当前连接的协议编解码器。"""
        return self._conn.protos if self._conn is not None else None

    def join(self, timeout: float | None = None):
        """等待私信会话关闭。"""
        return self._closed_event.wait(timeout)

    def run(self):
        """兼容旧入口：启动并阻塞运行，直到会话关闭。"""
        self.start()
        self._closed_event.wait()
        return self

    def restart(self):
        """兼容旧入口：关闭后重新运行。"""
        self.close()
        return self.run()

    def task(self, seq_id: int, command, content):
        """兼容旧入口：发送已编码帧并记录 tasks/commands。"""
        if self._closing or self._conn is None:
            return False
        now = time.time()
        self.tasks[str(seq_id)] = {'send': {'command': command, 'content': content, 'time': now}}
        self.commands.setdefault(command, []).append({'seqId': str(seq_id), 'way': 'send', 'time': now})
        self._conn.send_frame(seq_id, command, content)
        return True

    def ans_task(self, seq_id: int, command, result):
        """兼容旧入口：转交 reader 回调。"""
        if self._reader_overridden():
            self._put_reader((seq_id, command, result))
            self._ensure_reader_thread()
        else:
            self.reader(seq_id, command, result)

    def __enter__(self):
        self.start()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.close()
        return False
