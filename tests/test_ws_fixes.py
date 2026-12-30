# coding=utf-8
"""审查修复回归测试：连接层、编解码、直播状态机、IM、旧版兼容层。"""
from __future__ import annotations

import base64
import gzip
import inspect
import queue
import socket
import threading
import time
from types import SimpleNamespace

import pytest

from acfunsdk.ws._proto import (
    CommonActionSignalComment_pb2, DownstreamPayload_pb2, Message_pb2, PacketHeader_pb2,
    PullOldResponse_pb2, RegisterResponse_pb2, SessionListResponse_pb2, SessionListRequest_pb2,
    SyncCookie_pb2, Text_pb2, ZtLiveActionSignalItem_pb2, ZtLiveCsCmd_pb2,
    ZtLiveCsEnterRoom_pb2, ZtLiveScActionSignal_pb2, ZtLiveScMessage_pb2,
    ZtLiveScStatusChanged_pb2, ZtLiveScTicketInvalid_pb2, ChatSession_pb2,
    PullOldRequest_pb2, SendMessageResponse_pb2,
)
from acfunsdk.ws.auth import RoomSnapshot, WsAuth
from acfunsdk.ws.codec import (
    ProtosMaker, _decode_key, decode_frame, decompress_gzip, parse_signal_payload,
)
from acfunsdk.ws.connection import Connection, WebSocketTransport
from acfunsdk.ws.exceptions import (
    WSClosed, WSConnectionError, WSProtocolError, WSRemoteError,
)
from acfunsdk.ws.im import AcIM, IMEvent
from acfunsdk.ws.live import AcLiveRoom, LiveEvent
from acfunsdk.ws.reader import AcLiveReader
from tests.ws_helpers import FakeServer, FakeTransport, make_downstream_frame, service_key


def make_auth(is_logined=False):
    key = base64.standard_b64encode(b'0' * 16).decode('ascii')
    return WsAuth(uid=123, did='web_test', is_logined=is_logined, ssecurity=key,
                  visitor_st='visitor', api_st='api')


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


def raw_down_frame(command, error_code=0, err_msg='', payload_data=b'', hdr_seq=1, key=None,
                   mode=2, down_seq=0, flags=1, app_id=13, instance_id=7):
    down = DownstreamPayload_pb2.DownstreamPayload(
        command=command, seqId=down_seq, errorCode=error_code, errorMsg=err_msg,
        payloadData=payload_data)
    plain = down.SerializeToString()
    header = PacketHeader_pb2.PacketHeader(
        appId=app_id, instanceId=instance_id, decodedPayloadLen=len(plain),
        encryptionMode=mode, seqId=hdr_seq, kpn='ACFUN_APP')
    header.flags = flags
    if mode and key is not None:
        from acfunsdk.ws.codec import _aes_encrypt, FRAME_MAGIC
        body = _aes_encrypt(key, plain)
    else:
        from acfunsdk.ws.codec import FRAME_MAGIC
        body = plain
    hb = header.SerializeToString()
    return FRAME_MAGIC + len(hb).to_bytes(4, 'big') + len(body).to_bytes(4, 'big') + hb + body


def session_payload(empty=False):
    msg = SessionListResponse_pb2.SessionListResponse()
    msg.serverTime = 1700000000000
    if not empty:
        session = ChatSession_pb2.ChatSession()
        session.target.appId = 0
        session.target.uid = 55
        session.maxSeqId = 10
        session.targetId = 55
        session.strTargetId = '55'
        msg.sessions.append(session)
    return msg


def message_payload(text='hi'):
    content = Text_pb2.Text()
    content.text = text
    msg = Message_pb2.Message()
    msg.seqId = 12
    msg.clientSeqId = 99
    msg.timestampMs = 1700000000000
    msg.fromUser.appId = 13
    msg.fromUser.uid = 55
    msg.toUser.appId = 13
    msg.toUser.uid = 42
    msg.contentType = 0
    msg.content = content.SerializeToString()
    msg.strTargetId = '55'
    return msg.SerializeToString()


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


def ticket_invalid_frame(server: FakeServer, header_seq: int = 950):
    push = ZtLiveScMessage_pb2.ZtLiveScMessage()
    push.messageType = 'ZtLiveScTicketInvalid'
    push.compressionType = 1
    push.payload = ZtLiveScTicketInvalid_pb2.ZtLiveScTicketInvalid().SerializeToString()
    return make_downstream_frame('Push.ZtLiveInteractive.Message', push.SerializeToString(),
                                 seq_id=header_seq, key=server.sess_key, key_mode=2, instance_id=7)


class FakeUploader:
    def __init__(self): self.calls = []
    def upload(self, target_uid, image_data):
        self.calls.append((target_uid, image_data))
        return {'uri': 'image-uri-1'}


def make_im(server, uploader=None, auto_reconnect=False):
    auth = make_auth(True)
    return AcIM(auth_provider=AuthProvider(auth), image_uploader=uploader or FakeUploader(),
                transport_factory=server.factory, request_timeout=1.0,
                auto_reconnect=auto_reconnect)


def wait_until(predicate, timeout=2.0, interval=0.01):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if predicate():
            return True
        time.sleep(interval)
    return predicate()


# ---------------------------------------------------------------------------
# 连接层：错误路由 / 竞态 / close / 端点回退 / 握手
# ---------------------------------------------------------------------------

def test_register_error_with_empty_command_raises_remote_error():
    auth = make_auth(True)
    server = FakeServer(auth, role='im')
    skey = service_key(auth)

    def handler(transport, data):
        header, up = decode_frame(data, auth, None, 'upstream')
        if up.command == 'Basic.Register':
            transport.push(raw_down_frame('', 10004, 'token expired', b'', int(header.seqId), skey, mode=1))

    server.handle = handler
    im = make_im(server)
    with pytest.raises(WSRemoteError) as exc_info:
        im.start()
    assert exc_info.value.code == 10004
    assert im._fatal is True
    assert im.status == 'LoginRequired'
    im.close()


def test_pending_error_response_classified_and_stops_reconnect():
    auth = make_auth(True)
    server = FakeServer(auth, role='im')
    server.sessions_payload = session_payload().SerializeToString()

    def handler(transport, data):
        try:
            header, up = decode_frame(data, auth, server.sess_key, 'upstream')
        except Exception:
            header, up = decode_frame(data, auth, None, 'upstream')
        seq = int(header.seqId)
        if up.command == 'Message.Send':
            transport.push(raw_down_frame('Message.Send', 10004, 'token expired', b'', seq,
                                          server.sess_key, mode=2))
            return
        FakeServer.handle(server, transport, data)

    server.handle = handler
    im = make_im(server, auto_reconnect=True)
    im.start()
    assert im._ready_event.wait(1.0)
    with pytest.raises(WSRemoteError) as exc_info:
        im.send_text(55, 'hello')
    assert exc_info.value.code == 10004
    assert im._fatal is True
    assert im.status == 'LoginRequired'
    assert im._closing
    im.close()


def test_get_sessions_empty_command_error_raises_remote_error():
    auth = make_auth(True)
    server = FakeServer(auth, role='im')
    server.sessions_payload = session_payload().SerializeToString()
    fail = {'value': False}

    def handler(transport, data):
        try:
            header, up = decode_frame(data, auth, server.sess_key, 'upstream')
        except Exception:
            header, up = decode_frame(data, auth, None, 'upstream')
        seq = int(header.seqId)
        if fail['value'] and up.command == 'Message.Session':
            transport.push(raw_down_frame('', 10004, 'token expired', b'', seq,
                                          server.sess_key, mode=2))
            return
        FakeServer.handle(server, transport, data)

    server.handle = handler
    im = make_im(server)
    im.start()
    assert im._ready_event.wait(1.0)
    fail['value'] = True
    with pytest.raises(WSRemoteError) as exc_info:
        im.get_sessions(refresh=True)
    assert exc_info.value.code == 10004
    assert im._fatal is True
    assert im.status == 'LoginRequired'
    im.close()


def test_im_reconnect_register_auth_error_stops_immediately():
    auth = make_auth(True)
    server = FakeServer(auth, role='im')
    server.sessions_payload = session_payload().SerializeToString()
    reject = {'value': False}

    def handler(transport, data):
        try:
            header, up = decode_frame(data, auth, server.sess_key, 'upstream')
        except Exception:
            header, up = decode_frame(data, auth, None, 'upstream')
        if reject['value'] and up.command == 'Basic.Register':
            transport.push(raw_down_frame('', 10004, 'token expired', b'', int(header.seqId),
                                          service_key(auth), mode=1))
            return
        FakeServer.handle(server, transport, data)

    server.handle = handler
    im = AcIM(auth_provider=AuthProvider(auth), image_uploader=FakeUploader(),
              transport_factory=server.factory, request_timeout=1.0, auto_reconnect=True,
              reconnect_delay=0.01, max_reconnect_attempts=3)
    im.start()
    assert im._ready_event.wait(1.0)
    assert len(server.transports) == 1
    reject['value'] = True
    server.transports[0].close()
    assert wait_until(lambda: im._closed_event.is_set(), 2.0)
    assert len(server.transports) == 2  # 首次连接 + 一次重连尝试，不轮询多个端点
    assert im._fatal is True
    assert im.status == 'LoginRequired'
    im.close()


def test_connection_command_mismatch_raises_protocol_error_quickly():
    auth = make_auth(True)
    server = FakeServer(auth, role='im')
    seen_downstream = []

    def handler(transport, data):
        try:
            header, up = decode_frame(data, auth, server.sess_key, 'upstream')
        except Exception:
            header, up = decode_frame(data, auth, None, 'upstream')
        if up.command == 'Message.Send':
            transport.push(raw_down_frame('Basic.KeepAlive', 0, '', b'', int(header.seqId),
                                          server.sess_key, mode=2))
            return
        FakeServer.handle(server, transport, data)

    server.handle = handler
    conn = Connection(auth, role='im', transport_factory=server.factory, request_timeout=1.0)
    conn.set_on_downstream(lambda h, p: seen_downstream.append(p.command))
    conn.start()
    started = time.monotonic()
    with pytest.raises(WSProtocolError):
        conn.request('Message.Send', b'', expected_commands=('Message.Send',))
    assert time.monotonic() - started < 0.5
    assert seen_downstream == []
    conn.close()


def test_connection_concurrent_start_creates_single_transport():
    auth = make_auth(False)
    server = FakeServer(auth, role='live')
    conn = Connection(auth, role='live', transport_factory=server.factory, request_timeout=2.0)
    results = []

    def run():
        try:
            conn.start()
            results.append('ok')
        except Exception as exc:  # pragma: no cover
            results.append(repr(exc))

    threads = [threading.Thread(target=run) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(2.0)
    assert results == ['ok', 'ok']
    assert len(server.transports) == 1
    conn.close()


def test_connection_stale_attempt_does_not_clobber_new_connection():
    auth = make_auth(False)
    server = FakeServer(auth, role='live')

    class SlowFailTransport:
        def __init__(self, url, origin):
            self.url = url
            self.origin = origin
        def run(self, on_open, on_message, on_error, on_close):
            time.sleep(1.6)
            on_error(ConnectionError('late failure'))
            on_close(1006, 'late')
        def send(self, data):
            raise ConnectionError('not connected')
        def close(self):
            pass

    calls = []

    def factory(url, origin):
        calls.append(url)
        if len(calls) == 1:
            return SlowFailTransport(url, origin)
        return server.factory(url, origin)

    conn = Connection(auth, role='live', transport_factory=factory, request_timeout=2.0,
                      ws_links=['ws://a', 'ws://b'])
    conn.start(timeout=2.0)
    assert conn.is_open
    assert len(calls) == 2
    time.sleep(0.9)  # 等旧 attempt 的晚到失败发生（1.6s 之后）
    assert conn.is_open
    conn.close()


def test_connection_endpoint_blackhole_falls_back():
    auth = make_auth(False)
    server = FakeServer(auth, role='live')

    class BlackHoleTransport:
        def __init__(self, url, origin):
            self.stop = threading.Event()
        def run(self, on_open, on_message, on_error, on_close):
            self.stop.wait(5.0)
        def send(self, data):
            pass
        def close(self):
            self.stop.set()

    calls = []

    def factory(url, origin):
        calls.append(url)
        if len(calls) == 1:
            return BlackHoleTransport(url, origin)
        return server.factory(url, origin)

    conn = Connection(auth, role='live', transport_factory=factory, request_timeout=1.5,
                      ws_links=['ws://blackhole', 'ws://ok'])
    started = time.monotonic()
    conn.start(timeout=1.5)
    elapsed = time.monotonic() - started
    assert conn.is_open
    assert len(calls) == 2
    assert elapsed < 1.4
    conn.close()


def test_connection_close_is_reusable_and_send_after_close_raises():
    auth = make_auth(False)
    server = FakeServer(auth, role='live')
    conn = Connection(auth, role='live', transport_factory=server.factory, request_timeout=1.0)
    conn.start()
    assert len(server.transports) == 1
    conn.close()
    with pytest.raises(WSClosed):
        conn.send_command('Basic.KeepAlive', b'')
    conn.start()
    assert conn.is_open
    assert len(server.transports) == 2
    conn.close()


def test_connection_reuse_keeps_callbacks():
    auth = make_auth(False)
    server = FakeServer(auth, role='live')
    conn = Connection(auth, role='live', transport_factory=server.factory, request_timeout=1.0)
    registers = []
    downstream = []
    conn.set_on_register(lambda header, payload: registers.append(payload.command))
    conn.set_on_downstream(lambda header, payload: downstream.append(payload.command))
    conn.start()
    assert len(registers) == 1
    conn.close()
    conn.start()
    assert conn.is_open and len(registers) == 2
    frame = raw_down_frame('Basic.KeepAlive', 0, '', b'', 999, key=server.sess_key, mode=2)
    server.transports[-1].push(frame)
    assert downstream == ['Basic.KeepAlive']
    conn.close()


def _ws_stub_server(ignore_close=True):
    """最小本地 WebSocket 服务端：完成 101 握手后记录原始请求头，不回 close 帧。"""
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(('127.0.0.1', 0))
    srv.listen(1)
    port = srv.getsockname()[1]
    captured = {}
    stop = threading.Event()

    def handle(conn):
        try:
            data = b''
            while b'\r\n\r\n' not in data:
                chunk = conn.recv(4096)
                if not chunk:
                    return
                data += chunk
            captured['raw'] = data.decode('latin1')
            key = ''
            for line in data.decode('latin1').split('\r\n'):
                if line.lower().startswith('sec-websocket-key:'):
                    key = line.split(':', 1)[1].strip()
            accept = base64.b64encode(
                hashlib_sha1((key + '258EAFA5-E914-47DA-95CA-C5AB0DC85B11').encode()).digest()).decode()
            conn.sendall(('HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\n'
                          'Connection: Upgrade\r\nSec-WebSocket-Accept: ' + accept + '\r\n\r\n').encode('latin1'))
            conn.settimeout(0.2)
            while not stop.is_set():
                try:
                    chunk = conn.recv(1024)
                    if not chunk:
                        break
                except socket.timeout:
                    continue
        except Exception:
            pass
        finally:
            try:
                conn.close()
            except Exception:
                pass

    def acceptor():
        srv.settimeout(0.3)
        while not stop.is_set():
            try:
                conn, _ = srv.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            threading.Thread(target=handle, args=(conn,), daemon=True).start()

    threading.Thread(target=acceptor, daemon=True).start()
    return srv, port, stop, captured


def hashlib_sha1(data):
    import hashlib
    return hashlib.sha1(data)


def test_websocket_transport_single_origin_and_fast_close():
    srv, port, stop, captured = _ws_stub_server()
    transport = WebSocketTransport(f'ws://127.0.0.1:{port}/', origin='https://live.acfun.cn',
                                   user_agent='kuaishou 1.9.0.200')
    events = []
    thread = threading.Thread(target=lambda: transport.run(
        lambda: events.append('open'), lambda m: None, lambda e: None,
        lambda c, m: events.append(('close', c, m))), daemon=True)
    thread.start()
    assert wait_until(lambda: 'raw' in captured, 2.0)
    assert wait_until(lambda: 'open' in events, 2.0)
    raw = captured['raw']
    origin_lines = [line for line in raw.split('\r\n') if line.lower().startswith('origin:')]
    assert origin_lines == ['Origin: https://live.acfun.cn']
    assert 'User-Agent: kuaishou 1.9.0.200' in raw
    started = time.monotonic()
    transport.close()
    elapsed = time.monotonic() - started
    assert elapsed < 1.0
    assert thread.join(1.5) is None
    assert not thread.is_alive()
    stop.set()
    srv.close()


# ---------------------------------------------------------------------------
# Codec
# ---------------------------------------------------------------------------

def test_gzip_integrity_checks():
    raw = b'hello world ' * 50
    packed = gzip.compress(raw)
    assert decompress_gzip(packed) == raw
    assert decompress_gzip(packed + gzip.compress(b'tail')) == raw + b'tail'
    with pytest.raises(WSProtocolError):
        decompress_gzip(b'')
    with pytest.raises(WSProtocolError):
        decompress_gzip(packed[: len(packed) // 2])
    with pytest.raises(WSProtocolError):
        decompress_gzip(packed[:-4])
    with pytest.raises(WSProtocolError):
        decompress_gzip(packed + b'GARBAGE')
    with pytest.raises(WSProtocolError):
        decompress_gzip(gzip.compress(b'\0' * (8 * 1024 * 1024 + 1)))


def test_decode_key_strict_validation():
    key = b'0' * 16
    good = base64.standard_b64encode(key).decode('ascii')
    assert _decode_key(good) == key
    with pytest.raises(WSProtocolError):
        _decode_key(good + '!!!!')
    with pytest.raises(WSProtocolError):
        _decode_key(b'bad')
    with pytest.raises(WSProtocolError):
        _decode_key(123)


def test_encode_and_signal_payload_error_wrapping():
    auth = make_auth(False)
    maker = ProtosMaker(auth, role='live')
    maker.session_key = b'1' * 16
    with pytest.raises(WSProtocolError):
        maker.encode('X', {'a': 1})
    with pytest.raises(WSProtocolError):
        parse_signal_payload('ZtLiveScActionSignal', 'CommonActionSignalComment', b'\xff\xff')


def test_encoding_type_unknown_rejected():
    auth = make_auth(False)
    header = PacketHeader_pb2.PacketHeader(decodedPayloadLen=0, encryptionMode=0, seqId=1)
    header.encodingType = 2
    hb = header.SerializeToString()
    from acfunsdk.ws.codec import FRAME_MAGIC
    frame = FRAME_MAGIC + len(hb).to_bytes(4, 'big') + (0).to_bytes(4, 'big') + hb
    with pytest.raises(WSProtocolError):
        decode_frame(frame, auth, None, 'downstream')


def test_protos_maker_decode_register_and_cmdack_error():
    auth = make_auth(False)
    maker = ProtosMaker(auth, role='live')
    sess = b'1' * 16
    reg = RegisterResponse_pb2.RegisterResponse(sessKey=sess, instanceId=7)
    frame = raw_down_frame('Basic.Register', 0, '', reg.SerializeToString(), hdr_seq=1,
                           key=service_key(auth), mode=1)
    seq, command, result = maker.decode(frame)
    assert command == 'Basic.Register' and result['instanceId'] == '7'
    assert maker.session_key == sess and maker.instance_id == 7 and maker.app_id == 13
    ack = ZtLiveCsCmd_pb2.ZtLiveCsCmdAck(cmdAckType='ZtLiveCsEnterRoomAck', errorCode=10018,
                                         errorMsg='denied', payload=b'')
    frame2 = raw_down_frame('Global.ZtLiveInteractive.CsCmd', 0, '', ack.SerializeToString(),
                            hdr_seq=2, key=sess, mode=2)
    with pytest.raises(WSRemoteError) as exc_info:
        maker.decode(frame2)
    assert exc_info.value.code == 10018


def test_protos_maker_compat_signatures():
    key = base64.standard_b64encode(b'0' * 16).decode('ascii')
    acer_like = SimpleNamespace(uid=42, did='d', is_logined=False,
                                tokens={'ssecurity': key, 'visitor_st': 'v'})
    maker = ProtosMaker(acer_like, lambda *a: None)
    assert maker.auth.uid == 42
    maker.session_key = b'1' * 16
    seq, cmd, frame = maker.MessagePullOld_Request(55, minSeq=1, maxSeq=9, count=3)
    header, up = decode_frame(frame, maker.auth, maker.session_key, 'upstream')
    req = PullOldRequest_pb2.PullOldRequest()
    req.ParseFromString(up.payloadData)
    assert req.minSeq == 1 and req.maxSeq == 9 and req.count == 3
    room = make_room()
    maker.set_live_context(room, 't1')
    seq, cmd, frame = maker.ZtLiveCsHeartbeat_Request()
    header, up = decode_frame(frame, maker.auth, maker.session_key, 'upstream')
    inner = ZtLiveCsCmd_pb2.ZtLiveCsCmd()
    inner.ParseFromString(up.payloadData)
    hb = ZtLiveCsCmd_pb2  # noqa: F841
    assert inner.ticket == 't1'
    seq, cmd, frame = maker.ZtLiveInteractive_CsCmd('ZtLiveCsUserExit', None)
    assert cmd == 'Global.ZtLiveInteractive.CsCmd'
    seq, cmd, frame = maker.ZtLiveCsEnterRoom_Request(room)
    header, up = decode_frame(frame, maker.auth, maker.session_key, 'upstream')
    inner = ZtLiveCsCmd_pb2.ZtLiveCsCmd()
    inner.ParseFromString(up.payloadData)
    assert inner.ticket == 't1'
    uploader = FakeUploader()
    maker.image_uploader = uploader
    seq, cmd, frame = maker.MessageImage_Request(55, b'png-bytes')
    assert uploader.calls == [(55, b'png-bytes')]


# ---------------------------------------------------------------------------
# Live
# ---------------------------------------------------------------------------

def make_live_room(server, **kwargs):
    auth = make_auth(False)
    return AcLiveRoom(auth_provider=AuthProvider(auth), room_provider=RoomProvider(make_room()),
                      gift_provider=GiftProvider(), transport_factory=server.factory,
                      request_timeout=1.0, **kwargs)


def test_live_trigger_reconnect_is_atomic():
    auth = make_auth(False)
    server = FakeServer(auth, role='live')
    room = make_live_room(server, auto_reconnect=True, reconnect_delay=1.0)
    room.start()
    gate = threading.Event()
    calls = []
    orig = room._reconnect_loop

    def slow_loop(reason):
        calls.append(reason)
        gate.wait(2.0)

    room._reconnect_loop = slow_loop
    results = []
    threads = [threading.Thread(target=lambda: results.append(room._trigger_reconnect('x')))
               for _ in range(16)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(2.0)
    assert len(calls) == 1
    assert results.count(True) == len(threads)
    gate.set()
    room._reconnect_loop = orig
    room.close()


def test_live_ticket_invalid_reenter_failure_ends_session():
    auth = make_auth(False)
    server = FakeServer(auth, role='live')
    server.heartbeat_interval_ms = 60000
    room = make_live_room(server, auto_reconnect=False)
    room.start()
    events = room.events()
    server.enter_room_error = 10028
    server.transports[0].push(ticket_invalid_frame(server))
    seen = []
    with pytest.raises(WSRemoteError) as exc_info:
        for event in events:
            seen.append(event)
    assert exc_info.value.code == 10028
    assert any(e.kind == 'error' for e in seen)
    assert room.join(1.0)
    assert not room.is_open
    room.close()


def test_live_close_ignores_late_enter_room_ack():
    auth = make_auth(False)
    server = FakeServer(auth, role='live')
    server.heartbeat_interval_ms = 60000
    room = make_live_room(server, auto_reconnect=False)
    room.start()
    room.close()
    assert not room.is_open
    ack = ZtLiveCsEnterRoom_pb2.ZtLiveCsEnterRoomAck(heartbeatIntervalMs=5)
    cmd = ZtLiveCsCmd_pb2.ZtLiveCsCmdAck(cmdAckType='ZtLiveCsEnterRoomAck', payload=ack.SerializeToString())
    header = PacketHeader_pb2.PacketHeader(seqId=999)
    payload = DownstreamPayload_pb2.DownstreamPayload(
        command='Global.ZtLiveInteractive.CsCmd', seqId=999, payloadData=cmd.SerializeToString())
    room._handle_downstream(header, payload)
    time.sleep(0.05)
    assert not room.is_open
    assert room._closing
    assert room._heartbeat_thread is None or not room._heartbeat_thread.is_alive()


def test_live_reconnect_exhaustion_emits_error_event_and_raises():
    auth = make_auth(False)
    server = FakeServer(auth, role='live')
    server.heartbeat_interval_ms = 60000
    room = make_live_room(server, auto_reconnect=True, reconnect_delay=0.01,
                          max_reconnect_attempts=1)
    room.start()
    events_iter = room.events()
    server.enter_room_error = 19999
    server.transports[0].close()
    seen = []
    with pytest.raises(WSConnectionError):
        for event in events_iter:
            seen.append(event)
    assert any(e.kind == 'error' and e.signal == 'reconnect' for e in seen)
    assert any(e.kind == 'status' and e.signal == 'reconnect_failed' for e in seen)
    room.close()


def test_live_disconnect_without_reconnect_emits_closed_event():
    auth = make_auth(False)
    server = FakeServer(auth, role='live')
    server.heartbeat_interval_ms = 60000
    room = make_live_room(server, auto_reconnect=False)
    room.start()
    events_iter = room.events()
    server.transports[0].close()
    seen = list(events_iter)
    assert any(e.kind == 'status' and e.signal == 'closed' for e in seen)
    room.close()


def test_live_queue_prebuffer_bounded_without_consumer():
    auth = make_auth(False)
    server = FakeServer(auth, role='live')
    server.heartbeat_interval_ms = 60000
    room = make_live_room(server, auto_reconnect=False)
    room.start()
    for _ in range(600):
        room._emit(LiveEvent(kind='action', signal='A', payload={}, message_type='M'))
    assert room._events.qsize() == 0
    assert len(room._prebuffer) <= 256
    room.close()


def test_live_reader_compat_receives_legacy_commands():
    auth = make_auth(False)
    server = FakeServer(auth, role='live')
    server.heartbeat_interval_ms = 60000
    seen = []

    class ReaderRoom(AcLiveRoom):
        def reader(self, seq_id, command, result):
            seen.append((command, result))

    room = ReaderRoom(auth_provider=AuthProvider(auth), room_provider=RoomProvider(make_room()),
                      gift_provider=GiftProvider(), transport_factory=server.factory,
                      request_timeout=1.0, auto_reconnect=False)
    room.start()
    assert wait_until(lambda: any(cmd == 'LiveCmd.ZtLiveCsEnterRoomAck' for cmd, _ in seen), 1.0)
    server.transports[0].push(comment_push_frame(server))
    assert wait_until(lambda: any(cmd == 'LivePush.ZtLiveScActionSignal' for cmd, _ in seen), 1.0)
    payloads = [res for cmd, res in seen if cmd == 'LivePush.ZtLiveScActionSignal']
    assert payloads and payloads[0][0]['signal'] == 'ZtLiveScActionSignal.CommonActionSignalComment'
    assert payloads[0][0]['payload']['content'] == '你好'
    room.close()


def test_live_events_raises_valueerror_immediately_with_on_event():
    auth = make_auth(False)
    server = FakeServer(auth, role='live')
    room = AcLiveRoom(auth_provider=AuthProvider(auth), room_provider=RoomProvider(make_room()),
                      gift_provider=GiftProvider(), transport_factory=server.factory,
                      on_event=lambda e: None, auto_reconnect=False)
    with pytest.raises(ValueError):
        room.events()
    room.close()


def test_live_enter_room_rebuilds_provider_for_new_uid():
    created = []

    class FakeLive:
        is_open = True
        liveId = 'L'
        availableTickets = ['t']
        enterRoomAttach = 'a'

    class FakeUp:
        def __init__(self, acer, uid):
            self.uid = uid
            self.live = FakeLive()
            self.raw_data = {'createTime': 123}
            created.append(self)
        def loading(self):
            pass
        def gift_list(self):
            return {}

    class FakeAcFun:
        def AcLiveUp(self, uid):
            return FakeUp(acer, uid)

    class FakeAcer:
        acfun = FakeAcFun()
        def _register_ws_session(self, s):
            pass

    acer = FakeAcer()
    room = AcLiveRoom(acer=acer)
    room.start = lambda *a, **k: room
    room.join = lambda *a, **k: True
    assert room.enter_room(1) is True
    assert room.room_provider.live_up.uid == 1
    assert room.enter_room(2) is True
    assert room.room_provider.live_up.uid == 2


def test_reader_unix2string_invalid_long_value_no_crash():
    reader = AcLiveReader(output_temp='{time}', time_tans=True, type_name=False)
    assert reader._unix2string('not-a-timestamp-value') == 'not-a-timestamp-value'
    reader.recv([{'signal': 'ZtLiveScActionSignal.CommonActionSignalComment',
                  'payload': {'content': 'x', 'sendTimeMs': 'not-a-timestamp-value'}}])
    assert len(reader.output()) == 1


# ---------------------------------------------------------------------------
# IM
# ---------------------------------------------------------------------------

def test_im_pull_messages_defaults_and_im_aliases():
    sig_new = inspect.signature(AcIM.pull_messages)
    sig_old = inspect.signature(AcIM.im_pull_message)
    assert sig_new.parameters['count'].default == 20
    assert sig_old.parameters['count'].default == 10


def test_im_reader_runs_off_read_thread_and_receives_business_dict():
    auth = make_auth(True)
    server = FakeServer(auth, role='im')
    server.sessions_payload = session_payload().SerializeToString()

    class QueuedTransport(FakeTransport):
        """模拟真实 WebSocketApp：on_message 只在 run 线程内投递，send 不重入。"""
        def __init__(self, url, origin, handler):
            super().__init__(url, origin, handler)
            self._inbox = queue.Queue()
            self._run_thread = None
        def run(self, on_open, on_message, on_error, on_close):
            self._run_thread = threading.current_thread()
            self.callbacks = (on_open, on_message, on_error, on_close)
            on_open()
            while not self._stop.is_set():
                try:
                    frame = self._inbox.get(timeout=0.05)
                except queue.Empty:
                    continue
                on_message(frame)
            try:
                on_close(1000, 'closed')
            except Exception:
                pass
        def send(self, data):
            with self._lock:
                self.sent.append(data)
            self._inbox.put(('send', data))
        def push(self, frame):
            self._inbox.put(('msg', frame))

    def make_queued_factory():
        transports = []
        def factory(url, origin):
            t = QueuedTransport(url, origin, None)
            transports.append(t)
            # 在 run 线程里处理 send
            def run(on_open, on_message, on_error, on_close):
                t._run_thread = threading.current_thread()
                t.callbacks = (on_open, on_message, on_error, on_close)
                on_open()
                while not t._stop.is_set():
                    try:
                        item = t._inbox.get(timeout=0.05)
                    except queue.Empty:
                        continue
                    if item[0] == 'send':
                        server.handle(t, item[1])
                    else:
                        on_message(item[1])
                try:
                    on_close(1000, 'closed')
                except Exception:
                    pass
            t.run = run
            return t
        return factory, transports

    factory, transports = make_queued_factory()
    results = []
    seen = []

    class ReaderIM(AcIM):
        def reader(self, seq_id, command, result):
            seen.append((command, type(result).__name__))
            if command == 'Push.Message':
                try:
                    results.append(self.get_sessions())
                except Exception as exc:  # pragma: no cover
                    results.append(exc)

    im = ReaderIM(auth_provider=AuthProvider(auth), image_uploader=FakeUploader(),
                  transport_factory=factory, request_timeout=1.0, auto_reconnect=False)
    im.start()
    assert wait_until(lambda: im.ready, 1.0)
    frame = make_downstream_frame('Push.Message', message_payload('r'), seq_id=777,
                                  key=server.sess_key, key_mode=2, instance_id=7)
    transports[0].push(frame)
    assert wait_until(lambda: len(results) == 1, 1.5)
    assert isinstance(results[0], dict) and results[0]['sessions']
    assert any(cmd == 'Push.Message' and typ == 'dict' for cmd, typ in seen)
    assert any(cmd == 'Message.Session' and typ == 'dict' for cmd, typ in seen)
    im.close()


def test_im_sync_cookie_retry_uses_response_cookie():
    auth = make_auth(True)
    server = FakeServer(auth, role='im')
    sent_requests = []

    def handler(transport, data):
        try:
            header, up = decode_frame(data, auth, server.sess_key, 'upstream')
        except Exception:
            header, up = decode_frame(data, auth, None, 'upstream')
        seq = int(header.seqId)
        if up.command == 'Message.Session':
            req = SessionListRequest_pb2.SessionListRequest()
            req.ParseFromString(up.payloadData)
            sent_requests.append((req.HasField('syncCookie'), req.syncCookie.syncOffset))
            if req.HasField('syncCookie') and req.syncCookie.syncOffset == 123:
                resp = session_payload()
            else:
                resp = SessionListResponse_pb2.SessionListResponse(
                    syncCookie=SyncCookie_pb2.SyncCookie(syncOffset=123))
            transport.push(make_downstream_frame('Message.Session', resp.SerializeToString(),
                                                 seq_id=seq, key=server.sess_key, key_mode=2, instance_id=7))
            return
        FakeServer.handle(server, transport, data)

    server.handle = handler
    im = make_im(server)
    im.start()
    assert wait_until(lambda: im.ready and im.sessions and im.sessions.get('sessions'), 1.0)
    assert sent_requests[0] == (False, 0)
    assert sent_requests[1] == (True, 123)
    im.close()


def test_im_status_ready_survives_reconnect_and_close_stopped():
    auth = make_auth(True)
    server = FakeServer(auth, role='im')
    server.sessions_payload = session_payload().SerializeToString()
    im = AcIM(auth_provider=AuthProvider(auth), image_uploader=FakeUploader(),
              transport_factory=server.factory, request_timeout=1.0, auto_reconnect=True,
              reconnect_delay=0.01, max_reconnect_attempts=2)
    im.start()
    assert wait_until(lambda: im.ready, 1.0)
    assert im.status == 'Ready'
    server.transports[0].close()
    assert wait_until(lambda: len(server.transports) >= 2 and im.ready, 2.0)
    time.sleep(0.05)
    assert im.status == 'Ready'
    im.close()
    assert im.status == 'Stopped'


def test_im_queue_prebuffer_bounded_in_sync_mode():
    auth = make_auth(True)
    server = FakeServer(auth, role='im')
    server.sessions_payload = session_payload().SerializeToString()
    pull = PullOldResponse_pb2.PullOldResponse()
    for i in range(10):
        m = Message_pb2.Message(fromUser={'uid': 55}, toUser={'uid': 42}, contentType=0, seqId=i)
        m.content = Text_pb2.Text(text='hi').SerializeToString()
        pull.messages.append(m)
    server.pull_payload = pull.SerializeToString()
    im = make_im(server)
    im.start()
    for _ in range(30):
        im.pull_messages(55, 0, 10)
    assert im._events.qsize() == 0
    assert len(im._prebuffer) <= 256
    im.close()


def test_im_events_raises_valueerror_immediately_with_on_event():
    auth = make_auth(True)
    server = FakeServer(auth, role='im')
    im = AcIM(auth_provider=AuthProvider(auth), image_uploader=FakeUploader(),
              transport_factory=server.factory, on_event=lambda e: None, auto_reconnect=False)
    with pytest.raises(ValueError):
        im.events()
    im.close()


def test_im_send_image_before_start_initializes_providers():
    auth = make_auth(True)
    server = FakeServer(auth, role='im')
    server.sessions_payload = session_payload().SerializeToString()
    send_resp = SendMessageResponse_pb2.SendMessageResponse(
        clientSeqId=99, messageTimestamp=1700000000000, seqId=12, content=b'\x0a\x02hi')
    server.message_payload = send_resp.SerializeToString()

    class FakeResp:
        status_code = 200
        def json(self):
            return {'uri': 'image-uri-1'}

    class FakeClient:
        def post(self, url, params=None, headers=None, data=None):
            assert headers['target'] == '55'
            assert headers['file-type']
            return FakeResp()

    class FakeAcer:
        uid = 42
        did = 'web_did'
        is_logined = True
        tokens = {'api_st': 'api', 'ssecurity': auth.ssecurity, 'userId': '42'}
        client = FakeClient()
        def update_token(self, param):
            param = dict(param)
            param['acfun.midground.api_st'] = 'api'
            return param

    png = b'\x89PNG\r\n\x1a\n' + b'\x00' * 32
    im = AcIM(acer=FakeAcer(), transport_factory=server.factory, request_timeout=1.0,
              auto_reconnect=False)
    assert im.auth_provider is not None and im.image_uploader is not None
    sent = im.send_image(55, png)
    assert sent['seqId'] == '12'
    im.close()


# ---------------------------------------------------------------------------
# AcWebSocket 兼容层
# ---------------------------------------------------------------------------

def test_acwebsocket_compat_reader_business_result_and_keepalive():
    from acfunsdk.ws.acws import AcWebSocket
    key = base64.standard_b64encode(b'0' * 16).decode('ascii')
    auth = WsAuth(uid=1, did='web_test', is_logined=False, ssecurity=key, visitor_st='visitor')
    acer = SimpleNamespace(uid=1, did='web_test', is_logined=False,
                           tokens={'ssecurity': key, 'visitor_st': 'visitor'})
    server = FakeServer(auth, role='live')
    seen = []

    class ReaderWS(AcWebSocket):
        def reader(self, seq_id, command, result):
            seen.append((command, result))

    ws = ReaderWS(acer, transport_factory=server.factory, keepalive_interval=0.05)
    thread = threading.Thread(target=ws.run, daemon=True)
    thread.start()
    assert wait_until(lambda: ws.is_register_done, 2.0)
    assert wait_until(lambda: ws.protos.client_config is not None, 1.0)
    assert wait_until(lambda: any(cmd == 'Basic.ClientConfigGet' for cmd, _ in seen), 1.0)
    cfg = [res for cmd, res in seen if cmd == 'Basic.ClientConfigGet'][0]
    assert isinstance(cfg, dict)
    assert any(cmd == 'Basic.Register' for cmd, _ in seen)
    assert 'Basic.Register' in ws.commands
    assert any(v.get('send', {}).get('command') == 'Basic.Register' and 'time' in v['send']
               for v in ws.tasks.values())
    assert any(v.get('send', {}).get('command') == 'Basic.ClientConfigGet' and 'time' in v['send']
               for v in ws.tasks.values())
    assert 'time' in ws.commands['Basic.ClientConfigGet'][0]
    assert wait_until(lambda: sum(1 for c in ws.commands.get('Basic.KeepAlive', [])) >= 2, 1.5)
    ws.close()
    assert thread.join(2.0) is None and not thread.is_alive()


def test_live_events_generator_does_not_raise_after_close_without_start():
    auth = make_auth(False)
    server = FakeServer(auth, role='live')
    room = make_live_room(server, auto_reconnect=False)
    it = room.events()
    room.close()
    assert list(it) == []


# ---------------------------------------------------------------------------
# 再次审查补充回归
# ---------------------------------------------------------------------------

def test_live_restart_clears_prebuffer_sentinel():
    auth = make_auth(False)
    server = FakeServer(auth, role='live')
    server.heartbeat_interval_ms = 60000
    room = make_live_room(server, auto_reconnect=False)
    room.start()
    server.transports[0].push(comment_push_frame(server, text='first'))
    assert wait_until(lambda: len(room._prebuffer) >= 1, 1.0)
    room.close()
    assert any(item is not None for item in room._prebuffer)
    room.start()
    server.transports[-1].push(comment_push_frame(server, text='second', header_seq=901))
    events = room.events()
    seen = []
    deadline = time.time() + 2.0
    while time.time() < deadline:
        try:
            event = next(events)
        except StopIteration:
            break
        seen.append(event)
        if event.kind == 'action':
            break
    actions = [e for e in seen if e.kind == 'action']
    assert actions and actions[0].payload['content'] == 'second'
    room.close()


def test_im_restart_clears_prebuffer_sentinel():
    auth = make_auth(True)
    server = FakeServer(auth, role='im')
    server.sessions_payload = session_payload().SerializeToString()
    im = make_im(server)
    im.start()
    server.transports[0].push(make_downstream_frame('Push.Message', message_payload('one'), seq_id=777,
                                                    key=server.sess_key, key_mode=2, instance_id=7))
    assert wait_until(lambda: len(im._prebuffer) >= 1, 1.0)
    im.close()
    im.start()
    server.transports[-1].push(make_downstream_frame('Push.Message', message_payload('two'), seq_id=778,
                                                    key=server.sess_key, key_mode=2, instance_id=7))
    events = im.events()
    seen = []
    deadline = time.time() + 2.0
    while time.time() < deadline:
        try:
            event = next(events)
        except StopIteration:
            break
        seen.append(event)
        if event.command == 'Push.Message':
            break
    pushes = [e for e in seen if e.command == 'Push.Message']
    assert pushes and pushes[0].payload['text'] == 'two'
    im.close()


def test_finalize_terminal_is_idempotent():
    auth = make_auth(False)
    server = FakeServer(auth, role='live')
    server.heartbeat_interval_ms = 60000
    room = make_live_room(server, auto_reconnect=False)
    room.start()
    events = room.events()
    room._finalize_terminal(error=WSConnectionError('dup'))
    room._finalize_terminal(error=WSConnectionError('dup'))
    with pytest.raises(WSConnectionError):
        for _ in events:
            pass
    assert room._closed_event.is_set()
    room.close()


def test_live_ticket_refresh_single_thread_and_reenter():
    auth = make_auth(False)
    server = FakeServer(auth, role='live')
    server.heartbeat_interval_ms = 60000
    calls = []

    class SlowRefreshRoom(RoomProvider):
        def refresh(self):
            calls.append(1)
            time.sleep(0.15)
            return RoomSnapshot(uid=123, live_id='live-1', create_time=1700000000000, is_open=True,
                                enter_room_attach='attach', tickets=('t1',), author_uid=123)

    room = AcLiveRoom(auth_provider=AuthProvider(auth),
                      room_provider=SlowRefreshRoom(RoomSnapshot(
                          uid=123, live_id='live-1', create_time=1700000000000, is_open=True,
                          enter_room_attach='attach', tickets=('t1',), author_uid=123)),
                      gift_provider=GiftProvider(), transport_factory=server.factory,
                      request_timeout=1.0, auto_reconnect=False)
    room.start()
    for i in range(3):
        server.transports[0].push(ticket_invalid_frame(server, header_seq=950 + i))
    assert wait_until(lambda: room.is_open and len(calls) == 1, 2.0)
    assert len(calls) == 1
    assert not room._closing
    room.close()


def test_live_ticket_refresh_failure_ends_normally():
    auth = make_auth(False)
    server = FakeServer(auth, role='live')
    server.heartbeat_interval_ms = 60000

    class FailingRefreshRoom(RoomProvider):
        def refresh(self):
            raise RuntimeError('refresh boom')

    room = AcLiveRoom(auth_provider=AuthProvider(auth),
                      room_provider=FailingRefreshRoom(RoomSnapshot(
                          uid=123, live_id='live-1', create_time=1700000000000, is_open=True,
                          enter_room_attach='attach', tickets=('t1',), author_uid=123)),
                      gift_provider=GiftProvider(), transport_factory=server.factory,
                      request_timeout=1.0, auto_reconnect=False)
    room.start()
    events = room.events()
    server.transports[0].push(ticket_invalid_frame(server))
    seen = list(events)
    assert any(e.kind == 'error' and e.signal == 'ticket_refresh' for e in seen)
    assert room.join(1.0)
    room.close()


def test_live_close_wakes_start_waiting_reenter():
    auth = make_auth(False)
    server = FakeServer(auth, role='live')
    server.heartbeat_interval_ms = 60000
    ignore_reenter = {'value': False}

    def handler(transport, data):
        try:
            header, up = decode_frame(data, auth, server.sess_key, 'upstream')
        except Exception:
            header, up = decode_frame(data, auth, None, 'upstream')
        if ignore_reenter['value'] and up.command == 'Global.ZtLiveInteractive.CsCmd':
            cmd = ZtLiveCsCmd_pb2.ZtLiveCsCmd()
            cmd.ParseFromString(up.payloadData)
            if cmd.cmdType == 'ZtLiveCsEnterRoom':
                return
        FakeServer.handle(server, transport, data)

    server.handle = handler
    room = make_live_room(server, auto_reconnect=False)
    room.start()
    ignore_reenter['value'] = True
    server.transports[0].push(ticket_invalid_frame(server))
    assert wait_until(lambda: room._reenter_pending, 1.0)
    results = []

    def run():
        try:
            room.start(timeout=5.0)
            results.append('ok')
        except Exception as exc:
            results.append(exc)

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    time.sleep(0.05)
    started = time.monotonic()
    room.close()
    thread.join(1.0)
    assert not thread.is_alive()
    assert time.monotonic() - started < 1.0
    assert results and isinstance(results[0], WSClosed)


def test_im_fatal_push_error_raises_from_events_and_no_reader_leak():
    auth = make_auth(True)
    server = FakeServer(auth, role='im')
    server.sessions_payload = session_payload().SerializeToString()

    class ReaderIM(AcIM):
        def reader(self, seq_id, command, result):
            pass

    im = ReaderIM(auth_provider=AuthProvider(auth), image_uploader=FakeUploader(),
                  transport_factory=server.factory, request_timeout=1.0, auto_reconnect=False)
    im.start()
    assert wait_until(lambda: im.ready, 1.0)
    events = im.events()
    frame = raw_down_frame('Push.Message', 10004, 'token expired', b'', 777,
                           server.sess_key, mode=2)
    server.transports[0].push(frame)
    seen = []
    with pytest.raises(WSRemoteError) as exc_info:
        for event in events:
            seen.append(event)
    assert exc_info.value.code == 10004
    assert any(e.command == 'error' for e in seen)
    assert wait_until(lambda: im._reader_thread is None or not im._reader_thread.is_alive(), 1.0)
    im.close()


def test_im_connect_failure_via_events_yields_error_then_raises():
    auth = make_auth(True)
    server = FakeServer(auth, role='im')

    def handler(transport, data):
        header, up = decode_frame(data, auth, None, 'upstream')
        if up.command == 'Basic.Register':
            transport.push(raw_down_frame('', 10004, 'token expired', b'', int(header.seqId),
                                          service_key(auth), mode=1))

    server.handle = handler
    im = make_im(server)
    events = im.events()
    seen = []
    with pytest.raises(WSRemoteError) as exc_info:
        for event in events:
            seen.append(event)
    assert exc_info.value.code == 10004
    assert any(e.command == 'error' for e in seen)
    assert any(e.command == 'status' for e in seen)
    im.close()


def test_live_connect_failure_via_events_yields_error_then_raises():
    auth = make_auth(False)
    server = FakeServer(auth, role='live')
    server.enter_room_error = 10028
    room = make_live_room(server, auto_reconnect=False)
    events = room.events()
    seen = []
    with pytest.raises(WSRemoteError) as exc_info:
        for event in events:
            seen.append(event)
    assert exc_info.value.code == 10028
    assert any(e.kind == 'error' for e in seen)
    room.close()


def test_im_get_sessions_waits_for_auto_session_list():
    auth = make_auth(True)
    server = FakeServer(auth, role='im')
    server.sessions_payload = session_payload().SerializeToString()
    im = make_im(server)
    im.start()
    data = im.get_sessions()
    assert data['sessions']
    count = 0
    for transport in server.transports:
        for raw in transport.sent:
            try:
                header, up = decode_frame(raw, auth, server.sess_key, 'upstream')
            except Exception:
                continue
            if up.command == 'Message.Session':
                count += 1
    assert count == 1
    im.close()


# ---------------------------------------------------------------------------
# 连接层/AcWebSocket/ProtosMaker/IM 复审补充回归
# ---------------------------------------------------------------------------

def test_connection_on_register_close_makes_start_raise_closed():
    auth = make_auth(False)
    server = FakeServer(auth, role='live')
    conn = Connection(auth, role='live', transport_factory=server.factory, request_timeout=2.0)
    conn.set_on_register(lambda header, payload: conn.close())
    with pytest.raises(WSClosed):
        conn.start()
    assert not conn.is_open
    conn.close()


def test_connection_close_race_with_start_keeps_consistent_state():
    auth = make_auth(False)
    server = FakeServer(auth, role='live')
    original_factory = server.factory

    class SlowCloseTransport:
        def __init__(self, inner):
            self._inner = inner
        def run(self, on_open, on_message, on_error, on_close):
            self._inner.run(on_open, on_message, on_error, on_close)
        def send(self, data):
            self._inner.send(data)
        def close(self):
            time.sleep(0.15)
            self._inner.close()

    conn = Connection(auth, role='live',
                      transport_factory=lambda url, origin: SlowCloseTransport(original_factory(url, origin)),
                      request_timeout=2.0)
    conn.start()
    closer = threading.Thread(target=conn.close)
    closer.start()
    time.sleep(0.02)
    result = []

    def starter():
        try:
            conn.start()
            result.append('ok')
        except Exception as exc:
            result.append(exc)

    starter_thread = threading.Thread(target=starter)
    starter_thread.start()
    closer.join(2.0)
    starter_thread.join(2.0)
    assert result
    if result[0] == 'ok':
        assert conn.is_open
        assert conn._transport is not None
        assert conn._thread is not None and conn._thread.is_alive()
        conn.close()
    else:
        assert isinstance(result[0], (WSClosed, WSConnectionError))


def test_connection_close_ignores_late_downstream_frames():
    auth = make_auth(False)
    server = FakeServer(auth, role='live')
    seen = []
    conn = Connection(auth, role='live', transport_factory=server.factory, request_timeout=1.0)
    conn.set_on_downstream(lambda h, p: seen.append(p.command))
    conn.start()
    gen = conn._generation
    conn.close()
    frame = make_downstream_frame('Basic.KeepAlive', b'', seq_id=999, key=server.sess_key,
                                  key_mode=2, instance_id=7)
    conn._handle_message(frame, gen)
    assert seen == []


def test_connection_endpoint_budget_not_eroded_by_close_cost():
    auth = make_auth(False)
    server = FakeServer(auth, role='live')

    class BlackHoleTransport:
        def __init__(self, url, origin):
            self.stop = threading.Event()
        def run(self, on_open, on_message, on_error, on_close):
            self.stop.wait(5.0)
        def send(self, data):
            pass
        def close(self):
            time.sleep(0.2)
            self.stop.set()

    calls = []

    def factory(url, origin):
        calls.append(url)
        if len(calls) <= 2:
            return BlackHoleTransport(url, origin)
        return server.factory(url, origin)

    conn = Connection(auth, role='live', transport_factory=factory, request_timeout=1.0,
                      ws_links=['ws://bh1', 'ws://bh2', 'ws://ok'])
    started = time.monotonic()
    conn.start(timeout=1.0)
    elapsed = time.monotonic() - started
    assert conn.is_open
    assert len(calls) == 3
    assert elapsed < 1.6
    conn.close()


def test_acwebsocket_restart_while_running_keeps_new_session():
    from acfunsdk.ws.acws import AcWebSocket
    key = base64.standard_b64encode(b'0' * 16).decode('ascii')
    auth = WsAuth(uid=1, did='web_test', is_logined=False, ssecurity=key, visitor_st='visitor')
    acer = SimpleNamespace(uid=1, did='web_test', is_logined=False,
                           tokens={'ssecurity': key, 'visitor_st': 'visitor'})
    server = FakeServer(auth, role='live')
    ws = AcWebSocket(acer, transport_factory=server.factory, keepalive_interval=0.0)
    thread_a = threading.Thread(target=ws.run, daemon=True)
    thread_a.start()
    assert wait_until(lambda: ws.is_register_done, 2.0)
    result = []

    def restarter():
        try:
            ws.restart()
        except Exception as exc:  # pragma: no cover
            result.append(exc)

    thread_b = threading.Thread(target=restarter, daemon=True)
    thread_b.start()
    assert wait_until(lambda: len(server.transports) >= 2 and ws.is_register_done, 2.0)
    time.sleep(0.05)
    assert ws.is_close is False
    assert ws.is_register_done is True
    ws.close()
    thread_b.join(2.0)
    assert not thread_b.is_alive()
    thread_a.join(2.0)


def test_acwebsocket_push_ack_and_error_reader_result():
    from acfunsdk.ws.acws import AcWebSocket
    key = base64.standard_b64encode(b'0' * 16).decode('ascii')
    auth = WsAuth(uid=1, did='web_test', is_logined=False, ssecurity=key, visitor_st='visitor')
    acer = SimpleNamespace(uid=1, did='web_test', is_logined=False,
                           tokens={'ssecurity': key, 'visitor_st': 'visitor'})
    server = FakeServer(auth, role='live')
    seen = []

    class ReaderWS(AcWebSocket):
        def reader(self, seq_id, command, result):
            seen.append((seq_id, command, result))

    ws = ReaderWS(acer, transport_factory=server.factory, keepalive_interval=0.0)
    thread = threading.Thread(target=ws.run, daemon=True)
    thread.start()
    assert wait_until(lambda: ws.is_register_done, 2.0)
    transport = server.transports[0]
    transport.push(comment_push_frame(server, text='push', header_seq=900))
    assert wait_until(lambda: any(cmd == 'LivePush.ZtLiveScActionSignal' for _, cmd, _ in seen), 1.0)
    ack_seen = False
    deadline = time.time() + 1.0
    while time.time() < deadline and not ack_seen:
        for raw in list(transport.sent):
            try:
                header, up = decode_frame(raw, auth, server.sess_key, 'upstream')
            except Exception:
                continue
            if up.command == 'Push.ZtLiveInteractive.Message' and int(header.seqId) == 900:
                ack_seen = True
        time.sleep(0.01)
    assert ack_seen
    err_frame = raw_down_frame('Message.Send', 10004, 'token expired', b'', 500,
                               server.sess_key, mode=2)
    transport.push(err_frame)
    assert wait_until(lambda: any(seq == 500 and cmd == 'Message.Send' and isinstance(res, dict)
                                  and res.get('errorCode') == 10004 for seq, cmd, res in seen), 1.0)
    ws.close()
    thread.join(2.0)


def test_protos_maker_old_flow_and_task_callback():
    key = base64.standard_b64encode(b'0' * 16).decode('ascii')
    acer_like = SimpleNamespace(uid=42, did='d', is_logined=False,
                                tokens={'ssecurity': key, 'visitor_st': 'v'})
    calls = []
    maker = ProtosMaker(acer_like, lambda *a: calls.append(a))
    maker.session_key = b'1' * 16
    room = make_room()
    maker.ZtLiveCsEnterRoom_Request(room)
    seq, cmd, frame = maker.ZtLiveCsHeartbeat_Request()
    header, up = decode_frame(frame, maker.auth, maker.session_key, 'upstream')
    inner = ZtLiveCsCmd_pb2.ZtLiveCsCmd()
    inner.ParseFromString(up.payloadData)
    assert inner.ticket == 't1'
    seq, cmd, frame = maker.ZtLiveInteractive_CsCmd('ZtLiveCsUserExit', None)
    assert cmd == 'Global.ZtLiveInteractive.CsCmd'
    ack = ZtLiveCsCmd_pb2.ZtLiveCsCmdAck(
        cmdAckType='ZtLiveCsHeartbeatAck',
        payload=b'')
    hb_frame = raw_down_frame('Global.ZtLiveInteractive.CsCmd', 0, '',
                              ack.SerializeToString(), hdr_seq=3, key=b'1' * 16, mode=2)
    maker.decode(hb_frame)
    assert calls, 'task_callback should be invoked for HeartbeatAck'
    calls_before = len(calls)
    push = ZtLiveScMessage_pb2.ZtLiveScMessage(
        messageType='ZtLiveScStatusChanged', compressionType=1,
        payload=ZtLiveScStatusChanged_pb2.ZtLiveScStatusChanged(type=2).SerializeToString())
    push_frame = raw_down_frame('Push.ZtLiveInteractive.Message', 0, '',
                                push.SerializeToString(), hdr_seq=900, key=b'1' * 16, mode=2)
    _, cmd, result = maker.decode(push_frame)
    assert cmd == 'LivePush.ZtLiveScStatusChanged'
    assert len(calls) == calls_before + 1, 'task_callback should be invoked for Push'
    ack_seq, ack_cmd, ack_frame = calls[-1]
    assert ack_cmd == 'Push.ZtLiveInteractive.Message'
    ack_header, _ = decode_frame(ack_frame, maker.auth, maker.session_key, 'upstream')
    assert int(ack_header.seqId) == 900


def test_im_isinstance_acwebsocket_and_compat_api():
    from acfunsdk.ws.acws import AcWebSocket
    auth = make_auth(True)
    server = FakeServer(auth, role='im')
    server.sessions_payload = session_payload().SerializeToString()
    im = make_im(server)
    assert isinstance(im, AcWebSocket)
    for name in ('run', 'restart', 'task', 'ans_task', 'join', 'is_close',
                 'is_register_done', 'ws_link', 'protos'):
        assert hasattr(im, name)
    im.start()
    assert im.is_register_done and not im.is_close
    assert im.ws_link and im.protos is not None
    im.close()
    assert im.is_close


def test_im_auto_handshake_fatal_error_raises_remote_error():
    auth = make_auth(True)
    server = FakeServer(auth, role='im')

    def handler(transport, data):
        try:
            header, up = decode_frame(data, auth, server.sess_key, 'upstream')
        except Exception:
            header, up = decode_frame(data, auth, None, 'upstream')
        if up.command == 'Basic.Register':
            FakeServer.handle(server, transport, data)
            return
        if up.command == 'Message.Session':
            transport.push(raw_down_frame('', 10004, 'token expired', b'', int(header.seqId),
                                          server.sess_key, mode=2))

    server.handle = handler
    im = make_im(server)
    with pytest.raises(WSRemoteError) as exc_info:
        im.start()
    assert exc_info.value.code == 10004
    assert im._fatal is True
    assert im.status == 'LoginRequired'
    with pytest.raises(WSRemoteError) as exc_info2:
        im.get_sessions()
    assert exc_info2.value.code == 10004
    im.close()


def test_live_compat_methods_present():
    auth = make_auth(False)
    server = FakeServer(auth, role='live')
    server.heartbeat_interval_ms = 60000
    room = make_live_room(server, auto_reconnect=False)
    for name in ('run', 'restart', 'task', 'ans_task', 'is_close', 'is_register_done', 'ws_link'):
        assert hasattr(room, name)
    room.start()
    assert room.is_register_done and not room.is_close
    assert room.ws_link
    room.close()
    assert room.is_close


def test_decode_frame_boundaries_and_encryption_modes():
    from acfunsdk.ws.codec import FRAME_MAGIC
    auth = make_auth(False)
    frame0 = raw_down_frame('Basic.KeepAlive', 0, '', b'', hdr_seq=1, key=None, mode=0)
    header, payload = decode_frame(frame0, auth, None, 'downstream')
    assert header.seqId == 1 and payload.command == 'Basic.KeepAlive'
    header = PacketHeader_pb2.PacketHeader(decodedPayloadLen=0, encryptionMode=0, seqId=1)
    header.encodingType = 1
    hb = header.SerializeToString()
    with pytest.raises(WSProtocolError):
        decode_frame(FRAME_MAGIC + len(hb).to_bytes(4, 'big') + (0).to_bytes(4, 'big') + hb,
                     auth, None, 'downstream')
    bad = FRAME_MAGIC + (1).to_bytes(4, 'big', signed=True) + (-1).to_bytes(4, 'big', signed=True) + b'\x00'
    with pytest.raises(WSProtocolError):
        decode_frame(bad, auth, None, 'downstream')
    with pytest.raises(WSProtocolError):
        decode_frame(frame0[:-1], auth, None, 'downstream')
    header = PacketHeader_pb2.PacketHeader(decodedPayloadLen=1, encryptionMode=0, seqId=1)
    hb = header.SerializeToString()
    plain = DownstreamPayload_pb2.DownstreamPayload(command='Basic.KeepAlive', seqId=1).SerializeToString()
    frame = FRAME_MAGIC + len(hb).to_bytes(4, 'big') + len(plain).to_bytes(4, 'big') + hb + plain
    with pytest.raises(WSProtocolError):
        decode_frame(frame, auth, None, 'downstream')
    header = PacketHeader_pb2.PacketHeader(decodedPayloadLen=0, encryptionMode=1, seqId=1)
    hb = header.SerializeToString()
    bad_body = b'\x00' * 32
    frame = FRAME_MAGIC + len(hb).to_bytes(4, 'big') + len(bad_body).to_bytes(4, 'big') + hb + bad_body
    with pytest.raises(WSProtocolError):
        decode_frame(frame, auth, None, 'downstream')


def test_protos_maker_old_heartbeat_side_effects():
    key = base64.standard_b64encode(b'0' * 16).decode('ascii')
    acer_like = SimpleNamespace(uid=42, did='d', is_logined=False,
                                tokens={'ssecurity': key, 'visitor_st': 'v'})
    calls = []
    maker = ProtosMaker(acer_like, lambda *a: calls.append(a))
    maker.session_key = b'1' * 16
    maker.ZtLiveCsEnterRoom_Request(make_room())
    for _ in range(4):
        maker.ZtLiveCsHeartbeat_Request()
    cmds = [item[1] for item in calls]
    assert cmds.count('Push.ZtLiveInteractive.Message') == 4
    assert cmds.count('Basic.KeepAlive') == 1


def test_message_send_response_is_send_message_response():
    auth = make_auth(False)
    maker = ProtosMaker(auth, role='im')
    maker.session_key = b'1' * 16
    resp = SendMessageResponse_pb2.SendMessageResponse(
        clientSeqId=1798592496500886, messageTimestamp=1798592497205,
        seqId=1798592497206000, content=b'\x0a\x02hi')
    frame = raw_down_frame('Message.Send', 0, '', resp.SerializeToString(), hdr_seq=7,
                           key=b'1' * 16, mode=2)
    seq, cmd, result = maker.decode(frame)
    assert cmd == 'Message.Send'
    assert result['seqId'] == '1798592497206000'
    assert result['clientSeqId'] == '1798592496500886'
    assert result['messageTimestamp'] == '1798592497205'


def test_live_reconnect_fatal_remote_error_stops_immediately():
    auth = make_auth(False)
    server = FakeServer(auth, role='live')
    server.heartbeat_interval_ms = 60000
    room = make_live_room(server, auto_reconnect=True, reconnect_delay=0.01)
    room.start()
    events_iter = room.events()
    server.enter_room_error = 10028
    server.transports[0].close()
    seen = []
    with pytest.raises(WSRemoteError) as exc_info:
        for event in events_iter:
            seen.append(event)
    assert exc_info.value.code == 10028
    assert any(e.kind == 'error' for e in seen)
    assert room.is_close
    room.close()


def test_live_reconnect_room_closed_ends_normally():
    auth = make_auth(False)
    server = FakeServer(auth, role='live')
    server.heartbeat_interval_ms = 60000

    class ClosingProvider(RoomProvider):
        def __init__(self, room):
            super().__init__(room)
            self.closed = False

        def refresh(self):
            if self.closed:
                return RoomSnapshot(uid=123, live_id='live-1', create_time=1700000000000,
                                    is_open=False, enter_room_attach='', tickets=(), author_uid=123)
            return self.room

    provider = ClosingProvider(make_room())
    room = AcLiveRoom(auth_provider=AuthProvider(auth), room_provider=provider,
                      gift_provider=GiftProvider(), transport_factory=server.factory,
                      request_timeout=1.0, auto_reconnect=True, reconnect_delay=0.01)
    room.start()
    events_iter = room.events()
    provider.closed = True
    server.transports[0].close()
    seen = list(events_iter)
    assert any(e.kind == 'status' and e.signal == 'closed' for e in seen)
    assert not any(e.kind == 'error' for e in seen)
    room.close()


def test_live_on_event_receives_startup_error():
    auth = make_auth(False)
    server = FakeServer(auth, role='live')
    server.enter_room_error = 10028
    seen = []
    room = AcLiveRoom(auth_provider=AuthProvider(auth), room_provider=RoomProvider(make_room()),
                      gift_provider=GiftProvider(), transport_factory=server.factory,
                      request_timeout=1.0, auto_reconnect=False, on_event=seen.append)
    with pytest.raises(WSRemoteError):
        room.start()
    assert wait_until(lambda: any(e.kind == 'error' for e in seen), 2.0)
    room.close()


def test_im_on_event_receives_startup_error():
    auth = make_auth(True)
    server = FakeServer(auth, role='im')

    def handler(transport, data):
        header, up = decode_frame(data, auth, None, 'upstream')
        if up.command == 'Basic.Register':
            transport.push(raw_down_frame('', 10004, 'token expired', b'', int(header.seqId),
                                          service_key(auth), mode=1))

    server.handle = handler
    seen = []
    im = AcIM(auth_provider=AuthProvider(auth), image_uploader=FakeUploader(),
              transport_factory=server.factory, request_timeout=1.0,
              auto_reconnect=False, on_event=seen.append)
    with pytest.raises(WSRemoteError):
        im.start()
    assert wait_until(lambda: any(e.command == 'error' for e in seen), 2.0)
    assert any(e.command == 'status' for e in seen)
    im.close()


def test_live_backpressure_keeps_newest_event():
    auth = make_auth(False)
    server = FakeServer(auth, role='live')
    server.heartbeat_interval_ms = 60000
    room = make_live_room(server, auto_reconnect=False, max_queue_size=1)
    room.start()
    room.events()
    while True:
        try:
            room._events.get_nowait()
        except queue.Empty:
            break
    room._dropped = 0
    room._emit(LiveEvent(kind='action', signal='A', payload={}, message_type='M'))
    room._emit(LiveEvent(kind='action', signal='B', payload={}, message_type='M'))
    items = []
    while True:
        try:
            items.append(room._events.get_nowait())
        except queue.Empty:
            break
    assert any(isinstance(e, LiveEvent) and e.signal == 'B' for e in items)
    assert not any(isinstance(e, LiveEvent) and e.signal == 'A' for e in items)
    assert room.dropped_events >= 1
    room.close()


def test_live_backpressure_marker_preserves_newest():
    auth = make_auth(False)
    server = FakeServer(auth, role='live')
    server.heartbeat_interval_ms = 60000
    room = make_live_room(server, auto_reconnect=False, max_queue_size=2)
    room.start()
    room.events()
    while True:
        try:
            room._events.get_nowait()
        except queue.Empty:
            break
    room._dropped = 0
    room._last_backpressure = 0.0
    for sig in ('A', 'B', 'C'):
        room._emit(LiveEvent(kind='action', signal=sig, payload={}, message_type='M'))
    items = []
    while True:
        try:
            items.append(room._events.get_nowait())
        except queue.Empty:
            break
    assert any(isinstance(e, LiveEvent) and e.signal == 'C' for e in items)
    assert any(isinstance(e, LiveEvent) and e.signal == 'WSBackpressure' for e in items)
    room.close()


def test_im_backpressure_keeps_newest_event():
    auth = make_auth(True)
    server = FakeServer(auth, role='im')
    im = AcIM(auth_provider=AuthProvider(auth), image_uploader=FakeUploader(),
              transport_factory=server.factory, request_timeout=1.0,
              auto_reconnect=False, max_queue_size=1)
    im.start()
    im.events()
    while True:
        try:
            im._events.get_nowait()
        except queue.Empty:
            break
    im._dropped = 0
    im._emit(IMEvent(command='push', payload={'n': 1}))
    im._emit(IMEvent(command='push', payload={'n': 2}))
    items = []
    while True:
        try:
            items.append(im._events.get_nowait())
        except queue.Empty:
            break
    assert any(isinstance(e, IMEvent) and e.payload.get('n') == 2 for e in items)
    assert not any(isinstance(e, IMEvent) and e.payload.get('n') == 1 for e in items)
    assert im.dropped_events >= 1
    im.close()


def test_acwebsocket_restart_old_run_exits_when_paused():
    from acfunsdk.ws.acws import AcWebSocket
    key = base64.standard_b64encode(b'0' * 16).decode('ascii')
    auth = WsAuth(uid=1, did='web_test', is_logined=False, ssecurity=key, visitor_st='visitor')
    acer = SimpleNamespace(uid=1, did='web_test', is_logined=False,
                           tokens={'ssecurity': key, 'visitor_st': 'visitor'})
    server = FakeServer(auth, role='live')
    paused = threading.Event()
    release = threading.Event()

    class PausingWS(AcWebSocket):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self._pause_next = True

        def _start_keepalive(self, run_id=None, stop_event=None):
            if self._pause_next:
                self._pause_next = False
                paused.set()
                release.wait(2.0)
            return super()._start_keepalive(run_id, stop_event)

    ws = PausingWS(acer, transport_factory=server.factory, keepalive_interval=0.0)
    thread_a = threading.Thread(target=ws.run, daemon=True)
    thread_a.start()
    assert paused.wait(2.0)
    errors = []

    def restarter():
        try:
            ws.restart()
        except Exception as exc:  # pragma: no cover
            errors.append(exc)

    thread_b = threading.Thread(target=restarter, daemon=True)
    thread_b.start()
    assert wait_until(lambda: len(server.transports) >= 2 and ws.is_register_done, 2.0)
    release.set()
    thread_a.join(2.0)
    assert not thread_a.is_alive()
    assert not errors
    assert ws.is_close is False and ws.is_register_done is True
    assert len(server.transports) == 2
    ws.close()
    thread_b.join(2.0)
    assert not thread_b.is_alive()


def test_live_close_clears_reenter_pending():
    auth = make_auth(False)
    server = FakeServer(auth, role='live')
    server.heartbeat_interval_ms = 60000
    room = make_live_room(server, auto_reconnect=False)
    room.start()
    room._reenter_pending = True
    room.close()
    assert room._reenter_pending is False


def test_im_auto_handshake_send_failure_fails_start(monkeypatch):
    auth = make_auth(True)
    server = FakeServer(auth, role='im')
    im = make_im(server)
    orig = Connection.send_command

    def failing(self, command, payload=None, **kwargs):
        if command == 'Basic.ClientConfigGet':
            raise WSConnectionError('handshake send failed')
        return orig(self, command, payload, **kwargs)

    monkeypatch.setattr(Connection, 'send_command', failing)
    with pytest.raises(WSConnectionError):
        im.start()
    assert im.is_close
    im.close()
