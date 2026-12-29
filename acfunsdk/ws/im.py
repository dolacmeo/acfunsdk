# coding=utf-8
"""私信 WebSocket：AcIM 客户端、请求响应、推送事件与内容解码。"""
from __future__ import annotations

# mypy: disable-error-code=attr-defined
import base64
import logging
import queue
import threading
import time
from dataclasses import dataclass, field
from typing import Any

from ..exceptions import NotInCar
from ._adapters import AcerCredentialAdapter, AcerImageUploader
from ._proto import (
    SessionListRequest_pb2, SessionListResponse_pb2, SyncCookie_pb2, SessionCreateRequest_pb2, SessionCreateResponse_pb2, SessionRemoveRequest_pb2,
    PullOldRequest_pb2, PullOldResponse_pb2, Message_pb2, Image_pb2, Text_pb2,
    ClientConfigGetRequest_pb2,
)
from .codec import _next_client_seq as _next_global_client_seq, message_to_dict
from .connection import Connection
from .exceptions import WSClosed, WSRemoteError, WSTimeoutError

__author__ = 'dolacmeo'

__all__ = ('IMEvent', 'AcIM')

logger = logging.getLogger(__name__)

_SENTINEL = object()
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


class AcIM:
    """私信 WebSocket 客户端：会话列表、历史消息、发送与推送事件。"""

    def __init__(self, acer=None, ws_links: list[str] | None = None, *, auth_provider=None,
                 image_uploader=None, request_timeout: float = 10.0, auto_reconnect: bool = True,
                 max_queue_size: int = 0, origin: str | None = None, reconnect_delay: float = 2.0,
                 max_reconnect_attempts: int = 5, transport_factory=None, on_event=None):
        self.acer = acer
        self.ws_links = list(ws_links) if ws_links is not None else None
        self.auth_provider = auth_provider
        self.image_uploader = image_uploader
        self.request_timeout = float(request_timeout)
        self.auto_reconnect = bool(auto_reconnect)
        self.max_queue_size = int(max_queue_size or 0)
        self.origin = origin
        self.reconnect_delay = float(reconnect_delay)
        self.max_reconnect_attempts = int(max_reconnect_attempts)
        self.transport_factory = transport_factory
        self.on_event = on_event
        self._events: queue.Queue = queue.Queue()
        self._sentinel_sent = False
        self._start_lock = threading.Lock()
        self._close_lock = threading.RLock()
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
        self._closed_event = threading.Event()
        self._ready_event = threading.Event()
        self._sessions: dict | None = None
        self._session_list_retried = False
        self._status = 'Stopped'
        self._client_seq = 0
        self._dropped = 0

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

    def start(self, timeout: float | None = None):
        """启动私信连接并等待 Basic.Register 完成；未登录抛 NotInCar。"""
        with self._start_lock:
            return self._start(timeout)

    def _start(self, timeout: float | None = None):
        if self._started and self._conn is not None and self._conn.is_open:
            return self
        if self._reconnect_thread is not None and self._reconnect_thread.is_alive():
            wait_timeout = self.request_timeout if timeout is None else timeout
            if self._reconnect_thread is not threading.current_thread():
                self._reconnect_thread.join(wait_timeout)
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
            self._sentinel_sent = False
            self._stop_event.clear()
            self._closed_event.clear()
            self._ready_event.clear()
            self._ready = False
            self._connected = False
            self._connecting = True
            self._status = 'Connecting'
        try:
            self._connect_and_register(timeout=timeout)
        except Exception as exc:
            if isinstance(exc, WSRemoteError):
                state = self._classify_error(exc.code or 0)
                if state in ('LoginRequired', 'Disabled'):
                    self._fatal = True
                self._status = state
            self._started = False
            self._connecting = False
            self.close()
            raise
        self._start_dispatcher()
        return self

    def _connect_and_register(self, timeout: float | None = None):
        self._ready = False
        self._ready_event.clear()
        self._sessions = None
        auth = self.auth_provider.auth()
        conn = Connection(auth, role='im', ws_links=self.ws_links, origin=self.origin,
                          request_timeout=self.request_timeout, transport_factory=self.transport_factory,
                          start_index=self._endpoint_index)
        conn.set_on_downstream(self._handle_downstream)
        conn.set_on_close(self._handle_connection_close)
        self._conn = conn
        self._connecting = True
        conn.start(timeout=timeout)
        self._endpoint_index = conn._attempt
        if self._closing:
            conn.close()
            raise WSClosed('WebSocket 已关闭')
        self._connecting = False
        self._connected = True
        self._status = 'Registered'
        self._session_list_retried = False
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
        except Exception:
            logger.debug('发送 IM 初始化命令失败', exc_info=True)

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

    def _handle_downstream(self, header, payload):
        self._dispatch_downstream(header, payload)
        self.reader(int(getattr(header, 'seqId', 0) or 0), getattr(payload, 'command', ''), payload)

    def reader(self, seq_id: int, command, result):
        """兼容旧接口：收到下行消息后调用，默认不处理。"""
        pass

    def _dispatch_downstream(self, header, payload):
        command = getattr(payload, 'command', '')
        seq_id = int(getattr(header, 'seqId', 0) or 0)
        error_code = int(getattr(payload, 'errorCode', 0) or 0)
        if error_code:
            state = self._classify_error(error_code)
            fatal = state in ('LoginRequired', 'Disabled')
            if fatal:
                self._fatal = True
            self._set_status(state, getattr(payload, 'errorMsg', '') or '', error_code)
            self._emit(IMEvent(command='error', seq_id=seq_id,
                               payload={'errorCode': error_code, 'errorMsg': getattr(payload, 'errorMsg', '')},
                               raw_data=message_to_dict(payload)))
            if fatal:
                self.close()
            return
        if command == 'Message.Session':
            msg = SessionListResponse_pb2.SessionListResponse()
            msg.ParseFromString(payload.payloadData)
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
                    req.syncCookie.CopyFrom(SyncCookie_pb2.SyncCookie())
                    if self._conn is not None:
                        self._conn.send_command('Message.Session', req)
                except Exception:
                    logger.debug('重试 IM 会话列表失败', exc_info=True)
            return
        if command == 'Message.PullOld':
            msg = PullOldResponse_pb2.PullOldResponse()
            msg.ParseFromString(payload.payloadData)
            for item in msg.messages:
                self._emit_message(item, command)
            return
        if command == 'Push.Message':
            msg = Message_pb2.Message()
            msg.ParseFromString(payload.payloadData)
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
        my_uid = self.auth_provider.auth().uid if self.auth_provider is not None else 0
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

    def _emit(self, event: IMEvent):
        if self._closing:
            return
        if self.max_queue_size > 0 and self._events.qsize() >= self.max_queue_size:
            try:
                self._events.get_nowait()
                self._dropped += 1
            except queue.Empty:
                pass
        self._events.put(event)

    def _handle_connection_close(self):
        self._connected = False
        self._ready = False
        self._ready_event.clear()
        if self._connecting:
            return
        if self._closing or self._fatal:
            self._closed_event.set()
            return
        if self.auto_reconnect:
            self._trigger_reconnect()
        else:
            self._set_status('Stopped')
            self._closing = True
            self._close_events()
            self._closed_event.set()

    def _trigger_reconnect(self):
        if self._closing or self._fatal or not self.auto_reconnect:
            return
        if self._reconnect_thread is not None and self._reconnect_thread.is_alive():
            return
        self._reconnect_thread = threading.Thread(target=self._reconnect_loop, name='acfunsdk-im-reconnect', daemon=True)
        self._reconnect_thread.start()

    def _close_current_connection(self):
        conn = self._conn
        if conn is not None:
            try:
                conn.set_on_close(None)
                conn.close()
            except Exception:
                pass

    def _reconnect_loop(self):
        for attempt in range(self.max_reconnect_attempts):
            if self._closing or self._fatal:
                return
            delay = self.reconnect_delay * (2 ** attempt)
            if self._stop_event.wait(delay) or self._closing or self._fatal:
                return
            self._set_status('Reconnecting', f'attempt {attempt + 1} after {delay:g}s')
            try:
                old = self._conn
                if old is not None:
                    old.set_on_close(None)
                    old.close()
                self._connect_and_register(timeout=self.request_timeout)
                if self._closing:
                    old = self._conn
                    if old is not None:
                        old.set_on_close(None)
                        old.close()
                    return
                self._start_dispatcher()
                self._set_status('Registered')
                return
            except Exception as exc:
                self._close_current_connection()
                self._connected = False
                self._connecting = False
                logger.debug('IM 重连失败: %s', exc)
        if not self._closing and not self._fatal:
            self._close_current_connection()
            self._set_status('Failed', 'reconnect attempts exhausted')
            self._closing = True
            self._close_events()
            self._closed_event.set()

    def events(self):
        """逐条产出私信推送/事件；关闭或进入终态时正常结束。"""
        if self.on_event is not None:
            raise ValueError('已设置 on_event 回调，不能同时使用 events()')
        if not self._started and not self._closing and not self._closed_event.is_set():
            self.start()
        while True:
            try:
                item = self._events.get(timeout=0.2)
            except queue.Empty:
                if self._closing or self._fatal:
                    return
                continue
            if item is _SENTINEL:
                return
            if isinstance(item, Exception):
                raise item
            yield item

    def _close_events(self):
        if not self._sentinel_sent:
            self._sentinel_sent = True
            self._events.put(_SENTINEL)

    def close(self):
        """关闭私信会话，尽力发送 Unregister 并释放连接。"""
        with self._close_lock:
            if self._closing and self._closed_event.is_set() and (self._conn is None or not self._conn.is_open):
                return
            self._close_generation += 1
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
                conn.close()
            for thread in (self._dispatcher_thread, self._reconnect_thread):
                if thread is not None and thread.is_alive() and thread is not threading.current_thread():
                    thread.join(timeout=1.5)
            self._started = False
            self._connected = False
            self._ready = False
            self._closed_event.set()

    def _request(self, command: str, payload, expected: list[str] | tuple[str, ...] | None = None):
        self.start()
        conn = self._conn
        if conn is None:
            raise WSClosed('私信连接未启动')
        return conn.request(command, payload, expected_commands=expected or (command,))

    def get_sessions(self):
        """获取私信会话列表；未连接时自动注册并拉取。"""
        self.start()
        req = SessionListRequest_pb2.SessionListRequest()
        req.categoryId = 0
        resp = self._request('Message.Session', req, ('Message.Session',))
        msg = SessionListResponse_pb2.SessionListResponse()
        msg.ParseFromString(resp.payloadData)
        data = message_to_dict(msg)
        self._sessions = data
        self._ready = True
        self._ready_event.set()
        if not msg.sessions:
            req2 = SessionListRequest_pb2.SessionListRequest()
            req2.categoryId = 0
            req2.syncCookie.CopyFrom(SyncCookie_pb2.SyncCookie())
            resp2 = self._request('Message.Session', req2, ('Message.Session',))
            msg2 = SessionListResponse_pb2.SessionListResponse()
            msg2.ParseFromString(resp2.payloadData)
            data = message_to_dict(msg2)
            self._sessions = data
        self._set_status('Ready', f"{len(data.get('sessions', []))} conversation(s)")
        return data

    def open_session(self, uid: int):
        """创建与指定用户的私信会话，返回会话信息 dict。"""
        req = SessionCreateRequest_pb2.SessionCreateRequest()
        req.chatTarget.targetId = str(uid)
        req.chatTarget.targetType = 0
        resp = self._request('Session.Create', req, ('Session.Create',))
        msg = SessionCreateResponse_pb2.SessionCreateResponse()
        msg.ParseFromString(resp.payloadData)
        return message_to_dict(msg)

    def close_session(self, uid: int) -> bool:
        """关闭与指定用户的私信会话。"""
        req = SessionRemoveRequest_pb2.SessionRemoveRequest()
        req.targetId = int(uid)
        req.strTargetId = str(uid)
        self._request('Message.SessionRemove', req, ('Message.SessionRemove',))
        return True

    def pull_messages(self, uid: int, min_seq: int, max_seq: int, count: int = 10):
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
        msg.ParseFromString(resp.payloadData)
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
        req.fromUser.uid = self.auth_provider.auth().uid
        req.targetId = int(uid)
        req.toUser.appId = 13
        req.toUser.uid = int(uid)
        req.contentType = content_type
        req.content = content
        req.strTargetId = str(uid)
        resp = self._request('Message.Send', req, ('Message.Send',))
        msg = Message_pb2.Message()
        msg.ParseFromString(resp.payloadData)
        data = message_to_dict(msg)
        data.setdefault('contentType', 0)
        return data

    def send_text(self, uid: int, content: str):
        """向指定用户发送文本私信，返回发送结果 dict。"""
        text = Text_pb2.Text()
        text.text = content
        return self._send_message(uid, text.SerializeToString(), 0)

    def send_image(self, uid: int, image_data: bytes):
        """上传并向指定用户发送图片私信，返回发送结果 dict。"""
        if self.image_uploader is None:
            raise RuntimeError('缺少图片上传适配器')
        upload = self.image_uploader.upload(int(uid), image_data)
        uri = upload.get('uri')
        if not uri:
            raise WSRemoteError(f'私信图片上传失败: {upload}', command='im_image_upload')
        image = Image_pb2.Image()
        image.uri = uri
        image.width = 300
        image.height = 300
        image.contentLength = len(image_data)
        return self._send_message(uid, image.SerializeToString(), 1)

    def im_pull_message(self, uid: int, minSeq: int, maxSeq: int, count: int = 10):
        """按目标用户拉取历史私信（旧版参数名兼容）。"""
        return self.pull_messages(uid, minSeq, maxSeq, count)

    # 旧版 AcIM 方法名保留为兼容别名
    im_get_sessions = get_sessions
    im_session_start = open_session
    im_session_close = close_session
    im_send = send_text
    im_send_image = send_image

    def __enter__(self):
        self.start()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.close()
        return False
