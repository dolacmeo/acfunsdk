# coding=utf-8
# mypy: disable-error-code=attr-defined
"""直播 WebSocket：房间会话、事件队列、心跳、重连与旧版兼容封装。"""
from __future__ import annotations

import base64
import logging
import os
import queue
import threading
import time
import zlib
from dataclasses import dataclass, field
from typing import Any

from ._adapters import AcerCredentialAdapter, LiveRoomAdapter
from .auth import RoomSnapshot
from ._proto import (
    ZtLiveCsCmd_pb2, ZtLiveCsEnterRoom_pb2, ZtLiveScMessage_pb2,
    ZtLiveScStatusChanged_pb2,
)
from .codec import GZIP_LIMIT, ProtosMap, message_to_dict, parse_signal_payload
from .connection import Connection
from .exceptions import WSClosed, WSProtocolError, WSRemoteError, WSTimeoutError
from .reader import AcLiveReader

__author__ = 'dolacmeo'

__all__ = ('LiveEvent', 'AcLiveRoom', 'AcLiveScreen', 'AcLiveDanmaku')

logger = logging.getLogger(__name__)

_SENTINEL = object()


def _decompress_gzip(data: bytes) -> bytes:
    """限制解压大小，避免 gzip 炸弹。"""
    try:
        obj = zlib.decompressobj(16 + zlib.MAX_WBITS)
        out = obj.decompress(data, GZIP_LIMIT + 1)
        if len(out) > GZIP_LIMIT or obj.unconsumed_tail:
            raise WSProtocolError('直播推送解压后超过 8 MiB 限制')
        out += obj.flush()
        if len(out) > GZIP_LIMIT:
            raise WSProtocolError('直播推送解压后超过 8 MiB 限制')
        return out
    except WSProtocolError:
        raise
    except Exception as exc:
        raise WSProtocolError(f'直播推送 gzip 解压失败: {exc}') from exc


@dataclass(frozen=True)
class LiveEvent:
    """一条直播事件：kind/signal/payload/raw_data/received_at。"""
    kind: str
    signal: str
    payload: Any = None
    raw_data: Any = None
    received_at: float = field(default_factory=time.time)
    message_type: str = ''

    @property
    def signal_path(self) -> str:
        """完整 signal 路径，供 AcLiveReader 使用。"""
        if self.message_type and '.' not in self.signal:
            return f'{self.message_type}.{self.signal}'
        return self.signal


class AcLiveRoom:
    """直播 WebSocket 房间会话：进入房间、接收事件、心跳与重连。"""

    _queue_events = True

    def __init__(self, acer=None, ws_links: list[str] | None = None, *, auth_provider=None,
                 room_provider=None, gift_provider=None, on_event=None, filters=None,
                 auto_reconnect: bool = True, log_path=None, request_timeout: float = 10.0,
                 max_queue_size: int = 0, origin: str | None = None, reconnect_delay: float = 1.0,
                 max_reconnect_attempts: int = 0, transport_factory=None):
        self.acer = acer
        self.ws_links = list(ws_links) if ws_links is not None else None
        self.auth_provider = auth_provider
        self.room_provider = room_provider
        self.gift_provider = gift_provider
        self.on_event = on_event
        self.filters = filters
        self.auto_reconnect = bool(auto_reconnect)
        self.log_path = log_path
        self.request_timeout = float(request_timeout)
        self.max_queue_size = int(max_queue_size or 0)
        self.origin = origin
        self.reconnect_delay = float(reconnect_delay)
        self.max_reconnect_attempts = int(max_reconnect_attempts or 0)
        self.transport_factory = transport_factory
        self.live_obj: Any = None
        self.live_reader: AcLiveReader | None = None
        self._events: queue.Queue = queue.Queue()
        self._sentinel_sent = False
        self._closing = False
        self._terminal = False
        self._started = False
        self._connected = False
        self._is_open = False
        self._conn: Connection | None = None
        self._room: RoomSnapshot | None = None
        self._ticket_index = 0
        self._ticket_invalid_count = 0
        self._heartbeat_stop = threading.Event()
        self._heartbeat_generation = 0
        self._start_lock = threading.Lock()
        self._close_lock = threading.RLock()
        self._stop_event = threading.Event()
        self._connecting = False
        self._endpoint_index = 0
        self._ticket_refresh_count = 0
        self._last_backpressure = 0.0
        self._close_generation = 0
        self._reenter_pending = False
        self._heartbeat_thread: threading.Thread | None = None
        self._heartbeat_interval = 10.0
        self._heartbeat_seq = 0
        self._last_heartbeat_ack = 0.0
        self._dispatcher_thread: threading.Thread | None = None
        self._reconnect_thread: threading.Thread | None = None
        self._closed_event = threading.Event()
        self._entered_event = threading.Event()
        self._connect_error: Exception | None = None
        self._last_error_code = 0
        self._dropped = 0
        self._log_reader: AcLiveReader | None = None
        self._log_file = None
        self._log_lock = threading.Lock()
        if self.log_path:
            self._log_reader = AcLiveReader(
                gift={}, output_temp='{time}\t{user}\t{content}',
                filters={'mtype': ['ZtLiveScActionSignal'], 'signal': ['CommonActionSignalComment']},
                time_tans=False, userid_only=True, type_name=False,
            )

    @property
    def connected(self) -> bool:
        """WebSocket 注册是否完成。"""
        return self._connected

    @property
    def is_open(self) -> bool:
        """是否已收到 EnterRoomAck 且未关闭。"""
        return self._is_open

    @property
    def dropped_events(self) -> int:
        """因队列上限丢弃的事件数。"""
        return self._dropped

    def _ensure_providers(self):
        if self.auth_provider is None and self.acer is not None:
            self.auth_provider = AcerCredentialAdapter(self.acer)
        if self.room_provider is None and self.live_obj is not None:
            self.room_provider = LiveRoomAdapter(self.live_obj)
        if self.gift_provider is None and self.live_obj is not None:
            self.gift_provider = LiveRoomAdapter(self.live_obj)

    def _current_ticket(self) -> str:
        if self._room is None or not self._room.tickets:
            return ''
        return self._room.tickets[self._ticket_index % len(self._room.tickets)]

    def start(self, timeout: float | None = None):
        """启动直播会话并等待 EnterRoomAck；未开播/无票/连接失败抛异常。"""
        with self._start_lock:
            return self._start(timeout)

    def _start(self, timeout: float | None = None):
        if self._started and self._conn is not None and self._conn.is_open:
            return self
        if self._reconnect_thread is not None and self._reconnect_thread.is_alive():
            wait_timeout = self.request_timeout if timeout is None else timeout
            if self._entered_event.wait(wait_timeout) and self._conn is not None and self._conn.is_open:
                return self
            raise WSTimeoutError('等待直播重连完成超时')
        close_generation = self._close_generation
        self._ensure_providers()
        if self.room_provider is None:
            raise RuntimeError('缺少直播间信息，请通过 AcLiveUp.watch() 或 enter_room(uid) 创建会话')
        room = self.room_provider.snapshot()
        if not room.is_open:
            raise RuntimeError('直播未开启')
        if not room.tickets:
            room = self.room_provider.refresh()
        if not room.is_open:
            raise RuntimeError('直播未开启')
        if not room.tickets:
            raise RuntimeError('直播进房票据为空')
        with self._close_lock:
            if self._close_generation != close_generation:
                raise WSClosed('WebSocket 已关闭')
            self._room = room
            self._ticket_index = 0
            self._ticket_invalid_count = 0
            self._ticket_refresh_count = 0
            self._closing = False
            self._terminal = False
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
            self._entered_event.clear()
            self._heartbeat_stop.clear()
            self._connecting = True
        self._is_open = False
        self._connected = False
        self._connect_error = None
        try:
            self._connect_and_enter(timeout=timeout)
        except Exception:
            self._started = False
            self._connecting = False
            self.close()
            raise
        self._start_dispatcher()
        if self.log_path:
            self._open_log_file()
        return self

    def _connect_and_enter(self, timeout: float | None = None, reconnect_count: int = 0, last_error_code: int = 0):
        if self._closing:
            raise WSClosed('WebSocket 已关闭')
        auth = self.auth_provider.auth()
        conn = Connection(auth, role='live', ws_links=self.ws_links, origin=self.origin,
                          request_timeout=self.request_timeout, transport_factory=self.transport_factory,
                          start_index=self._endpoint_index)
        conn.set_on_downstream(self._handle_downstream)
        conn.set_on_close(self._handle_connection_close)
        self._conn = conn
        self._entered_event.clear()
        self._connect_error = None
        self._connecting = True
        conn.start(timeout=timeout)
        self._endpoint_index = conn._attempt
        if self._closing:
            conn.close()
            raise WSClosed('WebSocket 已关闭')
        self._connected = True
        seq, cmd, frame = conn.protos.KeepAlive_Request()
        conn.send_frame(seq, cmd, frame)
        room = self._room
        assert room is not None
        ticket = self._current_ticket()
        conn.protos.set_live_context(room, ticket)
        seq, cmd, frame = conn.protos.ZtLiveCsEnterRoom_Request(room, ticket, reconnect_count, last_error_code)
        conn.send_frame(seq, cmd, frame)
        wait_timeout = self.request_timeout if timeout is None else timeout
        if not self._entered_event.wait(wait_timeout):
            raise WSTimeoutError('等待 EnterRoomAck 超时')
        if self._connect_error is not None:
            raise self._connect_error
        if self._closing:
            conn.close()
            raise WSClosed('WebSocket 已关闭')
        self._connecting = False
        self._is_open = True

    def _start_dispatcher(self):
        if self.on_event is None:
            return
        if self._dispatcher_thread is not None and self._dispatcher_thread.is_alive():
            return
        self._dispatcher_thread = threading.Thread(target=self._dispatch_loop, name='acfunsdk-ws-events', daemon=True)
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
                logger.exception('直播事件回调异常')

    def _open_log_file(self):
        if self._log_file is not None or self._room is None:
            return
        try:
            os.makedirs(self.log_path, exist_ok=True)
            filename = f'{self._room.uid}_{self._room.create_time}.log'
            self._log_file = open(os.path.join(self.log_path, filename), 'a', encoding='utf8')
        except OSError:
            logger.exception('无法打开直播评论日志')

    def _handle_downstream(self, header, payload):
        command = getattr(payload, 'command', '')
        error_code = int(getattr(payload, 'errorCode', 0) or 0)
        if error_code:
            self._last_error_code = error_code
            if self._connecting or not self._entered_event.is_set():
                self._connect_error = WSRemoteError(
                    getattr(payload, 'errorMsg', '') or f'error {error_code}',
                    code=error_code, command=command, seq_id=int(getattr(header, 'seqId', 0) or 0),
                )
                self._entered_event.set()
            self._emit(LiveEvent(kind='error', signal=command or 'error',
                                 payload={'errorCode': error_code, 'errorMsg': getattr(payload, 'errorMsg', '')},
                                 raw_data=message_to_dict(payload)))
            return
        if command == 'Global.ZtLiveInteractive.CsCmd':
            self._handle_global_command(header, payload)
            return
        if command == 'Push.ZtLiveInteractive.Message':
            self._handle_push(header, payload)
            return
        if command in ('Basic.KeepAlive', 'Basic.Ping', 'Basic.ClientConfigGet', 'Basic.Unregister'):
            return
        self._emit(LiveEvent(kind='raw', signal=command, payload=None,
                             raw_data=base64.standard_b64encode(payload.payloadData).decode('ascii'),
                             message_type=command))

    def _handle_global_command(self, header, payload):
        cmd_ack = ZtLiveCsCmd_pb2.ZtLiveCsCmdAck()
        try:
            cmd_ack.ParseFromString(payload.payloadData)
        except Exception as exc:
            self._emit(LiveEvent(kind='error', signal='CsCmdAck', payload={'error': str(exc)}))
            return
        if int(cmd_ack.errorCode):
            self._last_error_code = int(cmd_ack.errorCode)
            error = WSRemoteError(
                cmd_ack.errorMsg or f'CsCmd error {int(cmd_ack.errorCode)}',
                code=int(cmd_ack.errorCode), command='Global.ZtLiveInteractive.CsCmd',
                seq_id=int(getattr(header, 'seqId', 0) or 0),
            )
            if not self._entered_event.is_set() or self._reenter_pending:
                self._connect_error = error
                self._entered_event.set()
            self._emit(LiveEvent(kind='error', signal=cmd_ack.cmdAckType or 'CsCmdAck',
                                 payload={'errorCode': int(cmd_ack.errorCode), 'errorMsg': cmd_ack.errorMsg},
                                 raw_data=message_to_dict(cmd_ack)))
            if self._reenter_pending:
                self._reenter_pending = False
                self._is_open = False
                self._trigger_reconnect('enter room error')
            return
        ack_type = cmd_ack.cmdAckType
        if ack_type == 'ZtLiveCsEnterRoomAck':
            ack = ZtLiveCsEnterRoom_pb2.ZtLiveCsEnterRoomAck()
            ack.ParseFromString(cmd_ack.payload)
            interval_ms = int(ack.heartbeatIntervalMs or 0)
            self._heartbeat_interval = interval_ms / 1000.0 if interval_ms > 0 else 10.0
            self._last_heartbeat_ack = time.monotonic()
            self._ticket_invalid_count = 0
            self._ticket_refresh_count = 0
            self._reenter_pending = False
            self._connecting = False
            self._is_open = True
            self._entered_event.set()
            self._start_heartbeat()
            self._emit(LiveEvent(kind='status', signal='entered', payload=message_to_dict(ack),
                                 raw_data=message_to_dict(ack), message_type='LiveCmd'))
        elif ack_type == 'ZtLiveCsHeartbeatAck':
            self._last_heartbeat_ack = time.monotonic()
        elif ack_type == 'ZtLiveCsUserExitAck':
            pass

    def _handle_push(self, header, payload):
        seq_id = int(getattr(header, 'seqId', 0) or 0)
        try:
            if self._conn is not None and self._conn.is_open:
                self._conn.send_ack(seq_id)
        except Exception:
            logger.debug('直播 Push Ack 发送失败', exc_info=True)
        try:
            push = ZtLiveScMessage_pb2.ZtLiveScMessage()
            push.ParseFromString(payload.payloadData)
            msg_type = push.messageType
            raw_payload = bytes(push.payload)
            if int(push.compressionType) == 2:
                raw_payload = _decompress_gzip(raw_payload)
            if msg_type in ('ZtLiveScActionSignal', 'ZtLiveScStateSignal', 'ZtLiveScNotifySignal'):
                self._handle_signal_container(seq_id, msg_type, raw_payload)
            elif msg_type == 'ZtLiveScStatusChanged':
                self._handle_status_changed(raw_payload)
            elif msg_type == 'ZtLiveScTicketInvalid':
                self._handle_ticket_invalid(raw_payload)
            else:
                self._emit(LiveEvent(kind='raw', signal=msg_type, payload=None,
                                     raw_data=base64.standard_b64encode(raw_payload).decode('ascii'),
                                     message_type=msg_type))
                self.output(seq_id, f'LivePush.{msg_type}', [{'signal': msg_type, 'payload': None}])
        except Exception as exc:
            logger.exception('直播推送解析失败')
            self._emit(LiveEvent(kind='error', signal='push_parse', payload={'error': str(exc)}))

    def _handle_signal_container(self, seq_id, msg_type, raw_payload):
        container_cls = ProtosMap.live_messages.get(msg_type)
        if container_cls is None:
            return
        container = container_cls()
        container.ParseFromString(raw_payload)
        kind = {'ZtLiveScActionSignal': 'action', 'ZtLiveScStateSignal': 'state',
                'ZtLiveScNotifySignal': 'notify'}.get(msg_type, 'raw')
        raw_events = []
        for item in container.item:
            signal = item.signalType
            payloads = item.payload
            if isinstance(payloads, (bytes, bytearray)):
                payloads = [bytes(payloads)]
            for payload_bytes in payloads:
                try:
                    parsed = parse_signal_payload(msg_type, signal, bytes(payload_bytes))
                except Exception:
                    parsed = None
                raw_event = {'signal': f'{msg_type}.{signal}', 'payload': parsed}
                raw_events.append(raw_event)
                if parsed is None:
                    parsed_for_event = None
                    raw_data = {'message_type': msg_type, 'signal': signal,
                                'payload_b64': base64.standard_b64encode(bytes(payload_bytes)).decode('ascii')}
                else:
                    parsed_for_event = parsed
                    raw_data = {'message_type': msg_type, 'signal': signal, 'payload': parsed}
                self._emit(LiveEvent(kind=kind, signal=signal, payload=parsed_for_event,
                                     raw_data=raw_data, message_type=msg_type))
        self.output(seq_id, f'LivePush.{msg_type}', raw_events)

    def _handle_status_changed(self, raw_payload):
        msg = ZtLiveScStatusChanged_pb2.ZtLiveScStatusChanged()
        msg.ParseFromString(raw_payload)
        payload = message_to_dict(msg)
        status_type = int(msg.type)
        signal = {1: 'LIVE_CLOSED', 2: 'NEW_LIVE_OPENED', 3: 'LIVE_URL_CHANGED', 4: 'LIVE_BANNED'}.get(status_type, str(status_type))
        self._emit(LiveEvent(kind='status', signal=signal, payload=payload, raw_data=payload,
                             message_type='ZtLiveScStatusChanged'))
        if status_type in (1, 4):
            self._terminal = True
            self._is_open = False
            self.close()

    def _handle_ticket_invalid(self, raw_payload):
        self._ticket_invalid_count += 1
        self._emit(LiveEvent(kind='status', signal='ZtLiveScTicketInvalid', payload={},
                             raw_data={}, message_type='ZtLiveScTicketInvalid'))
        if self._room is None or self.room_provider is None:
            return
        if self._ticket_invalid_count >= max(1, len(self._room.tickets)):
            if self._ticket_refresh_count >= 2:
                self._emit(LiveEvent(kind='error', signal='ticket_refresh', payload={'error': 'ticket refresh exhausted'}))
                self._terminal = True
                self.close()
                return
            self._ticket_refresh_count += 1
            try:
                self._room = self.room_provider.refresh()
                self._ticket_index = 0
                self._ticket_invalid_count = 0
            except Exception as exc:
                self._emit(LiveEvent(kind='error', signal='ticket_refresh', payload={'error': str(exc)}))
                self._terminal = True
                self.close()
                return
            if self._room is None or not self._room.is_open or not self._room.tickets:
                self._emit(LiveEvent(kind='error', signal='ticket_refresh', payload={'error': '直播已结束或没有可用票'}))
                self._terminal = True
                self.close()
                return
        else:
            self._ticket_index = (self._ticket_index + 1) % max(1, len(self._room.tickets))
        if self._conn is not None and self._conn.is_open:
            ticket = self._current_ticket()
            self._conn.protos.set_live_context(self._room, ticket)
            self._reenter_pending = True
            self._is_open = False
            self._entered_event.clear()
            self._connect_error = None
            seq, cmd, frame = self._conn.protos.ZtLiveCsEnterRoom_Request(self._room, ticket)
            self._conn.send_frame(seq, cmd, frame)

    def _start_heartbeat(self):
        self._heartbeat_generation += 1
        generation = self._heartbeat_generation
        old_stop = self._heartbeat_stop
        old_stop.set()
        old_thread = self._heartbeat_thread
        if old_thread is not None and old_thread.is_alive() and old_thread is not threading.current_thread():
            old_thread.join(timeout=0.5)
        stop_event = threading.Event()
        self._heartbeat_stop = stop_event
        self._heartbeat_thread = threading.Thread(
            target=self._heartbeat_loop, args=(generation, stop_event),
            name='acfunsdk-ws-heartbeat', daemon=True,
        )
        self._heartbeat_thread.start()

    def _heartbeat_loop(self, generation: int, stop_event: threading.Event):
        while not stop_event.wait(self._heartbeat_interval):
            if generation != self._heartbeat_generation:
                return
            if self._closing or self._terminal:
                return
            conn = self._conn
            if conn is None or not conn.is_open:
                return
            try:
                self._heartbeat_seq += 1
                seq, cmd, frame = conn.protos.ZtLiveCsHeartbeat_Request(self._heartbeat_seq)
                conn.send_frame(seq, cmd, frame)
                if self._heartbeat_seq % 5 == 4:
                    seq, cmd, frame = conn.protos.KeepAlive_Request()
                    conn.send_frame(seq, cmd, frame)
                timeout = self._heartbeat_interval * 2 + 5
                if self._last_heartbeat_ack and time.monotonic() - self._last_heartbeat_ack > timeout:
                    raise WSTimeoutError('直播心跳 Ack 超时')
            except Exception as exc:
                self._emit(LiveEvent(kind='error', signal='heartbeat', payload={'error': str(exc)}))
                self._trigger_reconnect(str(exc))
                return

    def _handle_connection_close(self):
        self._connected = False
        self._is_open = False
        self._heartbeat_stop.set()
        if not self._connecting:
            self._entered_event.clear()
            self._reenter_pending = False
        if self._connecting:
            if self._connect_error is None:
                self._connect_error = WSClosed('WebSocket 已关闭')
            self._entered_event.set()
            return
        if self._closing or self._terminal:
            return
        if self.auto_reconnect:
            self._trigger_reconnect('connection closed')
        else:
            self._terminal = True
            self._closing = True
            self._emit(LiveEvent(kind='status', signal='closed', payload={}))
            self._close_events()
            self._closed_event.set()

    def _trigger_reconnect(self, reason: str = ''):
        if self._closing or self._terminal or not self.auto_reconnect:
            return
        if self._reconnect_thread is not None and self._reconnect_thread.is_alive():
            return
        self._reconnect_thread = threading.Thread(target=self._reconnect_loop, args=(reason,),
                                                 name='acfunsdk-ws-reconnect', daemon=True)
        self._reconnect_thread.start()

    def _close_current_connection(self):
        conn = self._conn
        if conn is not None:
            try:
                conn.set_on_close(None)
                conn.close()
            except Exception:
                pass

    def _reconnect_loop(self, reason: str):
        attempt = 0
        while not self._closing and not self._terminal:
            if self.max_reconnect_attempts and attempt >= self.max_reconnect_attempts:
                self._close_current_connection()
                self._connected = False
                self._is_open = False
                self._connecting = False
                self._terminal = True
                self._closing = True
                self._emit(LiveEvent(kind='error', signal='reconnect', payload={'error': 'reconnect attempts exhausted'}))
                self._close_events()
                self._closed_event.set()
                return
            delay = min(self.reconnect_delay * (2 ** attempt), 30.0)
            if self._stop_event.wait(delay) or self._closing:
                return
            attempt += 1
            if self._closing or self._terminal:
                return
            self._emit(LiveEvent(kind='status', signal='reconnecting', payload={'attempt': attempt, 'reason': reason}))
            try:
                old = self._conn
                if old is not None:
                    old.set_on_close(None)
                    old.close()
                self._ensure_providers()
                if self.room_provider is not None:
                    try:
                        self._room = self.room_provider.refresh()
                    except Exception:
                        self._room = self.room_provider.snapshot()
                if self._room is None or not self._room.is_open or not self._room.tickets:
                    raise RuntimeError('直播已结束或没有可用票')
                self._connect_and_enter(timeout=self.request_timeout, reconnect_count=attempt,
                                        last_error_code=self._last_error_code)
                if self._closing:
                    old = self._conn
                    if old is not None:
                        old.set_on_close(None)
                        old.close()
                    return
                self._start_dispatcher()
                self._emit(LiveEvent(kind='status', signal='reconnected', payload={'attempt': attempt}))
                return
            except Exception as exc:
                self._close_current_connection()
                self._emit(LiveEvent(kind='status', signal='reconnect_failed', payload={'attempt': attempt, 'error': str(exc)}))
                self._connected = False
                self._is_open = False
                self._connecting = False

    def _emit(self, event: LiveEvent):
        if self._closing:
            return
        if self.log_path and event.signal == 'CommonActionSignalComment':
            self._write_log(event)
        if event.kind not in ('status', 'error') and isinstance(self.filters, dict):
            mtypes = self.filters.get('mtype')
            signals = self.filters.get('signal')
            if mtypes is not None and event.message_type not in mtypes:
                return
            if signals is not None and event.signal not in signals:
                return
        if not self._queue_events:
            return
        if self.max_queue_size > 0 and self._events.qsize() >= self.max_queue_size:
            try:
                self._events.get_nowait()
                self._dropped += 1
            except queue.Empty:
                pass
        if self.max_queue_size > 0 and self._dropped and time.monotonic() - self._last_backpressure >= 1.0:
            self._last_backpressure = time.monotonic()
            self._events.put(LiveEvent(kind='status', signal='WSBackpressure', payload={'dropped': self._dropped}))
        self._events.put(event)

    def _write_log(self, event: LiveEvent):
        if self._log_reader is None or self._closing:
            return
        try:
            lines = self._log_reader.recv([event]) or self._log_reader.output()
            if not lines:
                return
            if self._log_file is None:
                self._open_log_file()
            if self._log_file is not None:
                with self._log_lock:
                    self._log_file.write('\n' + '\n'.join(lines))
                    self._log_file.flush()
        except Exception:
            logger.exception('写入直播评论日志失败')

    def reader(self, seq_id: int, command, result):
        """兼容旧接口：收到下行消息时调用，默认不处理。"""
        pass

    def output(self, seq_id, command, result):
        """兼容旧接口：收到直播推送时调用，默认不输出。"""
        pass

    def events(self):
        """逐条产出直播事件；关闭或进入终态时正常结束。"""
        if self.on_event is not None:
            raise ValueError('已设置 on_event 回调，不能同时使用 events()')
        if not self._started and not self._closing and not self._closed_event.is_set():
            self.start()
        while True:
            try:
                item = self._events.get(timeout=0.2)
            except queue.Empty:
                if self._closing or self._terminal:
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
        """关闭直播会话，尽力发送 UserExit/Unregister 并释放连接。"""
        with self._close_lock:
            if self._closing and self._closed_event.is_set() and (self._conn is None or not self._conn.is_open):
                return
            self._close_generation += 1
            self._closing = True
            self._is_open = False
            self._heartbeat_stop.set()
            self._stop_event.set()
            if self._connecting:
                if self._connect_error is None:
                    self._connect_error = WSClosed('WebSocket 已关闭')
                self._entered_event.set()
            conn = self._conn
            if conn is not None and conn.is_open:
                try:
                    if self._room is not None and self._current_ticket():
                        seq, cmd, frame = conn.protos.ZtLiveCsUserExit_Request(self._room, self._current_ticket())
                        conn.send_frame(seq, cmd, frame)
                    seq, cmd, frame = conn.protos.Unregister_Request()
                    conn.send_frame(seq, cmd, frame)
                except Exception:
                    pass
            self._close_events()
            if conn is not None:
                conn.set_on_close(None)
                conn.close()
            for thread in (self._heartbeat_thread, self._dispatcher_thread, self._reconnect_thread):
                if thread is not None and thread.is_alive() and thread is not threading.current_thread():
                    thread.join(timeout=1.5)
            if self._log_file is not None:
                try:
                    self._log_file.close()
                except Exception:
                    pass
                self._log_file = None
            self._started = False
            self._connected = False
            self._closed_event.set()

    def join(self, timeout: float | None = None):
        """等待会话关闭；timeout 为 None 时一直等待。"""
        return self._closed_event.wait(timeout)

    def __enter__(self):
        self.start()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.close()
        return False

    def enter_room(self, uid: int, *args, **kwargs):
        """兼容旧接口：加载直播间、启动并阻塞运行，返回是否成功。"""
        if self.acer is None:
            raise RuntimeError('AcLiveRoom.enter_room() 需要 Acer 实例')
        self.live_obj = self.acer.acfun.AcLiveUp(uid)
        self.live_obj.loading() if getattr(self.live_obj, 'live', None) is None else None
        if getattr(self.live_obj, 'live', None) is None or not self.live_obj.live.is_open:
            return False
        self._ensure_providers()
        register = getattr(self.acer, '_register_ws_session', None)
        if callable(register):
            register(self)
        self.start()
        self.join()
        return True


class AcLiveScreen(AcLiveRoom):
    """直播屏幕输出：使用 AcLiveReader 格式化并打印直播事件。"""

    _queue_events = False

    def enter_room(self, uid: int, msg_temp: str | None = None, filters: dict | None = None):  # type: ignore[override]
        """兼容旧接口：加载直播间并阻塞打印事件。"""
        if self.acer is None:
            raise RuntimeError('AcLiveScreen.enter_room() 需要 Acer 实例')
        self.live_obj = self.acer.acfun.AcLiveUp(uid)
        self.live_obj.loading() if getattr(self.live_obj, 'live', None) is None else None
        if getattr(self.live_obj, 'live', None) is None or not self.live_obj.live.is_open:
            return False
        gifts = self.live_obj.gift_list() if hasattr(self.live_obj, 'gift_list') else {}
        self.live_reader = AcLiveReader(gift=gifts if isinstance(gifts, dict) else {},
                                        output_temp=msg_temp, filters=filters)
        self._ensure_providers()
        register = getattr(self.acer, '_register_ws_session', None)
        if callable(register):
            register(self)
        self.start()
        self.join()
        return True

    def display(self, data: list):
        """格式化并打印一组直播事件。"""
        if self.live_reader is None:
            return None
        result = self.live_reader(data)
        for item in result:
            print(item)
        return True

    def output(self, seq_id, command, result):
        """收到直播推送时调用 display，把格式化结果打印出来。"""
        if command.startswith('LivePush.') and result:
            self.display(result)


class AcLiveDanmaku(AcLiveRoom):
    """直播弹幕落盘：只过滤评论并追加写入 {uid}_{createTime}.log。"""

    _queue_events = False

    log_file_path: str | None = None

    def enter_room(self, uid: int, log_path):  # type: ignore[override]
        """兼容旧接口：加载直播间并阻塞记录评论日志。"""
        if self.acer is None:
            raise RuntimeError('AcLiveDanmaku.enter_room() 需要 Acer 实例')
        self.live_obj = self.acer.acfun.AcLiveUp(uid)
        self.live_obj.loading() if getattr(self.live_obj, 'live', None) is None else None
        if getattr(self.live_obj, 'live', None) is None or not self.live_obj.live.is_open:
            return False
        create_time = getattr(self.live_obj, 'raw_data', {}).get('createTime', 0)
        self.log_file_path = os.path.join(log_path, f'{uid}_{create_time}.log')
        self.live_reader = AcLiveReader(
            output_temp='{time}\t{user}\t{content}',
            filters={'mtype': ['ZtLiveScActionSignal'], 'signal': ['CommonActionSignalComment']},
            time_tans=False, userid_only=True, type_name=False,
        )
        self._ensure_providers()
        register = getattr(self.acer, '_register_ws_session', None)
        if callable(register):
            register(self)
        self.start()
        self.join()
        return True

    def output(self, seq_id, command, result):
        """收到直播推送时调用 reader，并把评论行追加写入日志文件。"""
        if command.startswith('LivePush.') and result and self.live_reader is not None:
            data = self.live_reader(result)
            if not data:
                return None
            with open(self.log_file_path, 'a', encoding='utf8') as log:
                log.write('\n' + '\n'.join(data))
            return True
