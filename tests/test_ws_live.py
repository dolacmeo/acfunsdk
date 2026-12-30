# coding=utf-8
"""直播 WebSocket 离线测试。"""
from __future__ import annotations

import base64
import gzip
import time

import pytest

from acfunsdk.ws._proto import (
    ZtLiveScMessage_pb2, ZtLiveScActionSignal_pb2, ZtLiveActionSignalItem_pb2,
    CommonActionSignalComment_pb2, ZtLiveCsCmd_pb2, ZtLiveScStatusChanged_pb2,
)
from acfunsdk.ws.auth import RoomSnapshot, WsAuth
from acfunsdk.ws.live import AcLiveRoom, LiveEvent
from acfunsdk.ws.codec import decode_frame
from acfunsdk.ws.reader import AcLiveReader
from tests.ws_helpers import FakeServer, make_downstream_frame


def make_auth():
    return WsAuth(uid=123, did='web_test', is_logined=False,
                  ssecurity=base64.standard_b64encode(b'0' * 16).decode('ascii'),
                  visitor_st='visitor')


class AuthProvider:
    def __init__(self, auth): self._auth = auth
    def auth(self): return self._auth


class RoomProvider:
    def __init__(self, room): self.room = room
    def snapshot(self): return self.room
    def refresh(self): return self.room


class GiftProvider:
    def gifts(self): return {}


def make_room():
    return RoomSnapshot(uid=123, live_id='live-1', create_time=1700000000000, is_open=True,
                        enter_room_attach='attach', tickets=('t1', 't2'), author_uid=123)


def comment_push_frame(server: FakeServer, text: str = '你好', header_seq: int = 900):
    comment = CommonActionSignalComment_pb2.CommonActionSignalComment()
    comment.content = text
    comment.sendTimeMs = 1700000000000
    comment.userInfo.userId = 7
    comment.userInfo.nickname = '观众'
    item = ZtLiveActionSignalItem_pb2.ZtLiveActionSignalItem()
    item.signalType = 'CommonActionSignalComment'
    item.payload.append(comment.SerializeToString())
    action = ZtLiveScActionSignal_pb2.ZtLiveScActionSignal()
    action.item.append(item)
    push = ZtLiveScMessage_pb2.ZtLiveScMessage()
    push.messageType = 'ZtLiveScActionSignal'
    push.compressionType = 1
    push.payload = action.SerializeToString()
    return make_downstream_frame('Push.ZtLiveInteractive.Message', push.SerializeToString(),
                                 seq_id=header_seq, key=server.sess_key, key_mode=2, instance_id=7)


def test_live_start_event_and_push_ack():
    auth = make_auth()
    server = FakeServer(auth, role='live')
    server.heartbeat_interval_ms = 60000
    room = AcLiveRoom(auth_provider=AuthProvider(auth), room_provider=RoomProvider(make_room()),
                      gift_provider=GiftProvider(), transport_factory=server.factory,
                      request_timeout=1.0, auto_reconnect=False)
    room.start()
    assert room.connected and room.is_open
    ack = {}
    server.on_push_ack = lambda header, up: ack.update(header_seq=int(header.seqId), up_seq=int(up.seqId))
    before_seq = room._conn.protos.seq_id
    server.transports[0].push(comment_push_frame(server))
    event = next(e for e in room.events() if e.kind == 'action')
    assert isinstance(event, LiveEvent)
    assert event.kind == 'action' and event.signal == 'CommonActionSignalComment'
    assert event.payload['content'] == '你好'
    assert event.payload['userInfo']['nickname'] == '观众'
    assert ack == {'header_seq': 900, 'up_seq': before_seq + 1}
    assert room._conn.protos.seq_id == before_seq
    room.close()


def test_live_reader_instance_isolation_and_filters():
    r1 = AcLiveReader(output_temp='{user}:{content}', time_tans=False, type_name=False)
    r2 = AcLiveReader(output_temp='{content}', time_tans=False, type_name=False)
    event = LiveEvent(kind='action', signal='CommonActionSignalComment',
                      payload={'content': 'hi', 'userInfo': {'userId': 1, 'nickname': 'u'}, 'sendTimeMs': 1},
                      message_type='ZtLiveScActionSignal')
    assert r1([event]) == ['<1@u>:💬hi']
    assert r2.temps == []
    filtered = AcLiveReader(filters={'signal': ['CommonActionSignalLike']})
    filtered.recv([event])
    assert filtered.output() == []
    filtered2 = AcLiveReader(filters={'mtype': ['ZtLiveScStateSignal']})
    filtered2.recv([event])
    assert filtered2.output() == []


def test_live_offline_room_raises_runtime_error():
    auth = make_auth()
    server = FakeServer(auth, role='live')
    offline = RoomSnapshot(uid=123, live_id='', create_time=1, is_open=False, enter_room_attach='', tickets=())
    room = AcLiveRoom(auth_provider=AuthProvider(auth), room_provider=RoomProvider(offline),
                      gift_provider=GiftProvider(), transport_factory=server.factory, auto_reconnect=False)
    with pytest.raises(RuntimeError):
        room.start()


def test_live_gzip_push_and_status_closed():
    auth = make_auth()
    server = FakeServer(auth, role='live')
    server.heartbeat_interval_ms = 60000
    room = AcLiveRoom(auth_provider=AuthProvider(auth), room_provider=RoomProvider(make_room()),
                      gift_provider=GiftProvider(), transport_factory=server.factory,
                      request_timeout=1.0, auto_reconnect=False)
    room.start()
    comment = CommonActionSignalComment_pb2.CommonActionSignalComment(content='gzip', sendTimeMs=1)
    comment.userInfo.userId = 7
    comment.userInfo.nickname = 'u'
    item = ZtLiveActionSignalItem_pb2.ZtLiveActionSignalItem(signalType='CommonActionSignalComment')
    item.payload.append(comment.SerializeToString())
    action = ZtLiveScActionSignal_pb2.ZtLiveScActionSignal()
    action.item.append(item)
    push = ZtLiveScMessage_pb2.ZtLiveScMessage(messageType='ZtLiveScActionSignal', compressionType=2,
                                               payload=gzip.compress(action.SerializeToString()))
    server.transports[0].push(make_downstream_frame('Push.ZtLiveInteractive.Message', push.SerializeToString(),
                                 seq_id=901, key=server.sess_key, key_mode=2, instance_id=7))
    event = next(e for e in room.events() if e.kind == 'action')
    assert event.payload['content'] == 'gzip'
    status = ZtLiveScStatusChanged_pb2.ZtLiveScStatusChanged(type=1)
    status_push = ZtLiveScMessage_pb2.ZtLiveScMessage(messageType='ZtLiveScStatusChanged', compressionType=1,
                                                      payload=status.SerializeToString())
    server.transports[0].push(make_downstream_frame('Push.ZtLiveInteractive.Message', status_push.SerializeToString(),
                                 seq_id=902, key=server.sess_key, key_mode=2, instance_id=7))
    status_event = next(e for e in room.events() if e.kind == 'status' and e.signal == 'LIVE_CLOSED')
    assert status_event.payload['type'] == 'LIVE_CLOSED'
    assert room.join(1.0)


def test_live_heartbeat_sequence_and_keepalive():
    auth = make_auth()
    server = FakeServer(auth, role='live')
    server.heartbeat_interval_ms = 5
    room = AcLiveRoom(auth_provider=AuthProvider(auth), room_provider=RoomProvider(make_room()),
                      gift_provider=GiftProvider(), transport_factory=server.factory,
                      request_timeout=1.0, auto_reconnect=False)
    room.start()
    time.sleep(0.16)
    transport = server.transports[0]
    heartbeats = 0
    keepalives = 0
    for raw in list(transport.sent):
        try:
            header, up = decode_frame(raw, auth, server.sess_key, 'upstream')
        except Exception:
            continue
        if up.command == 'Basic.KeepAlive':
            keepalives += 1
        elif up.command == 'Global.ZtLiveInteractive.CsCmd':
            cmd = ZtLiveCsCmd_pb2.ZtLiveCsCmd()
            cmd.ParseFromString(up.payloadData)
            if cmd.cmdType == 'ZtLiveCsHeartbeat':
                heartbeats += 1
    assert heartbeats >= 5
    assert keepalives >= 1
    room.close()


def test_live_reconnects_after_transport_close():
    auth = make_auth()
    server = FakeServer(auth, role='live')
    server.heartbeat_interval_ms = 60000
    room = AcLiveRoom(auth_provider=AuthProvider(auth), room_provider=RoomProvider(make_room()),
                      gift_provider=GiftProvider(), transport_factory=server.factory,
                      request_timeout=1.0, auto_reconnect=True, reconnect_delay=0.01,
                      max_reconnect_attempts=3)
    room.start()
    assert len(server.transports) == 1
    server.transports[0].close()
    deadline = time.time() + 2.0
    while time.time() < deadline and (len(server.transports) < 2 or not room.is_open):
        time.sleep(0.02)
    assert len(server.transports) >= 2
    assert room.is_open
    room.close()


def test_live_watch_log_path(tmp_path):
    auth = make_auth()
    server = FakeServer(auth, role='live')
    server.heartbeat_interval_ms = 60000
    room = AcLiveRoom(auth_provider=AuthProvider(auth), room_provider=RoomProvider(make_room()),
                      gift_provider=GiftProvider(), transport_factory=server.factory,
                      request_timeout=1.0, auto_reconnect=False, log_path=str(tmp_path))
    room.start()
    server.transports[0].push(comment_push_frame(server, text='日志评论'))
    event = next(e for e in room.events() if e.kind == 'action')
    assert event.signal == 'CommonActionSignalComment'
    room.close()
    log_file = tmp_path / '123_1700000000000.log'
    assert log_file.exists()
    content = log_file.read_text(encoding='utf8')
    assert '日志评论' in content and '\t' in content

def test_live_enter_room_error_raises_remote_error():
    from acfunsdk.ws.exceptions import WSRemoteError
    auth = make_auth()
    server = FakeServer(auth, role='live')
    server.enter_room_error = 10028
    room = AcLiveRoom(auth_provider=AuthProvider(auth), room_provider=RoomProvider(make_room()),
                      gift_provider=GiftProvider(), transport_factory=server.factory,
                      request_timeout=1.0, auto_reconnect=False)
    with pytest.raises(WSRemoteError) as exc_info:
        room.start()
    assert exc_info.value.code == 10028


class FailingTransport:
    def __init__(self, url, origin):
        self.url = url
        self.origin = origin

    def run(self, on_open, on_message, on_error, on_close):
        on_error(ConnectionError('first host failed'))
        on_close(1006, 'failed')

    def send(self, data):
        raise ConnectionError('not connected')

    def close(self):
        pass


def test_live_endpoint_fallback():
    auth = make_auth()
    server = FakeServer(auth, role='live')
    server.heartbeat_interval_ms = 60000
    calls = []

    def factory(url, origin):
        calls.append(url)
        if len(calls) == 1:
            return FailingTransport(url, origin)
        return server.factory(url, origin)

    room = AcLiveRoom(auth_provider=AuthProvider(auth), room_provider=RoomProvider(make_room()),
                      gift_provider=GiftProvider(), transport_factory=factory,
                      request_timeout=2.0, auto_reconnect=False)
    room.start()
    assert len(calls) == 2 and calls[0] != calls[1]
    assert room.is_open
    room.close()


def test_live_close_wakes_start_waiting_enter_room():
    import threading
    auth = make_auth()

    def factory(url, origin):
        transport = FakeTransport(url, origin, lambda t, data: None)
        return transport

    from tests.ws_helpers import FakeTransport
    room = AcLiveRoom(auth_provider=AuthProvider(auth), room_provider=RoomProvider(make_room()),
                      gift_provider=GiftProvider(), transport_factory=factory,
                      request_timeout=5.0, auto_reconnect=False)
    errors = []

    def run():
        try:
            room.start(timeout=5.0)
        except Exception as exc:
            errors.append(exc)

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    time.sleep(0.05)
    room.close()
    thread.join(1.0)
    assert not thread.is_alive()
    assert errors


def test_live_close_during_snapshot_prevents_start():
    from acfunsdk.ws.exceptions import WSClosed
    auth = make_auth()
    holder = {}

    class ClosingRoomProvider(RoomProvider):
        def snapshot(self):
            holder['room'].close()
            return make_room()

    server = FakeServer(auth, role='live')
    room = AcLiveRoom(auth_provider=AuthProvider(auth), room_provider=ClosingRoomProvider(make_room()),
                      gift_provider=GiftProvider(), transport_factory=server.factory,
                      request_timeout=1.0, auto_reconnect=False)
    holder['room'] = room
    with pytest.raises(WSClosed):
        room.start()


def test_live_backpressure_event_emitted():
    auth = make_auth()
    server = FakeServer(auth, role='live')
    server.heartbeat_interval_ms = 60000
    room = AcLiveRoom(auth_provider=AuthProvider(auth), room_provider=RoomProvider(make_room()),
                      gift_provider=GiftProvider(), transport_factory=server.factory,
                      request_timeout=1.0, auto_reconnect=False, max_queue_size=2)
    room.start()
    room._enable_events()
    while not room._events.empty():
        room._events.get_nowait()
    room._last_backpressure = 0.0
    room._emit(LiveEvent(kind='action', signal='A', payload={}, message_type='M'))
    room._emit(LiveEvent(kind='action', signal='B', payload={}, message_type='M'))
    room._emit(LiveEvent(kind='action', signal='C', payload={}, message_type='M'))
    items = list(room._events.queue)
    assert any(e.signal == 'WSBackpressure' for e in items)
    assert any(e.signal == 'C' for e in items)
    assert room.dropped_events == 2
    assert len(items) <= room.max_queue_size
    room.close()


def test_live_reconnect_exhaustion_closes_connections():
    auth = make_auth()
    server = FakeServer(auth, role='live')
    server.heartbeat_interval_ms = 60000
    room = AcLiveRoom(auth_provider=AuthProvider(auth), room_provider=RoomProvider(make_room()),
                      gift_provider=GiftProvider(), transport_factory=server.factory,
                      request_timeout=1.0, auto_reconnect=True, reconnect_delay=0.01,
                      max_reconnect_attempts=1)
    room.start()
    server.enter_room_error = 10028
    server.transports[0].close()
    deadline = time.time() + 2.0
    while time.time() < deadline and not room._closed_event.is_set():
        time.sleep(0.02)
    assert room._closed_event.is_set()
    assert all(t._stop.is_set() for t in server.transports)
    room.close()
    assert room._conn is None or not room._conn.is_open
