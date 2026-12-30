# coding=utf-8
"""私信 WebSocket 离线测试。"""
from __future__ import annotations

import base64

import pytest

from acfunsdk.exceptions import NotInCar
from acfunsdk.ws._proto import (
    SessionListResponse_pb2, SessionCreateResponse_pb2, PullOldResponse_pb2,
    ChatSession_pb2, Message_pb2, Text_pb2, SendMessageResponse_pb2,
)
from acfunsdk.ws.auth import WsAuth
from acfunsdk.ws.im import AcIM, IMEvent
from acfunsdk.ws.exceptions import WSRemoteError
from tests.ws_helpers import FakeServer, make_downstream_frame


def make_auth(is_logined=True):
    return WsAuth(uid=42, did='web_test', is_logined=is_logined,
                  ssecurity=base64.standard_b64encode(b'0' * 16).decode('ascii'),
                  visitor_st='visitor', api_st='api')


class AuthProvider:
    def __init__(self, auth): self._auth = auth
    def auth(self): return self._auth


class FakeUploader:
    def __init__(self): self.calls = []
    def upload(self, target_uid, image_data):
        self.calls.append((target_uid, image_data))
        return {'uri': 'image-uri-1'}


def session_payload():
    session = ChatSession_pb2.ChatSession()
    session.target.appId = 0
    session.target.uid = 55
    session.maxSeqId = 10
    session.readSeqId = 0
    session.targetId = 55
    session.strTargetId = '55'
    msg = SessionListResponse_pb2.SessionListResponse()
    msg.sessions.append(session)
    msg.serverTime = 1700000000000
    return msg.SerializeToString()


def send_response_payload(seq_id=12, client_seq=99):
    resp = SendMessageResponse_pb2.SendMessageResponse()
    resp.clientSeqId = client_seq
    resp.messageTimestamp = 1700000000000
    resp.seqId = seq_id
    resp.content = b'\x0a\x02hi'
    return resp.SerializeToString()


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


def make_im(server, uploader=None, is_logined=True):
    auth = make_auth(is_logined)
    return AcIM(auth_provider=AuthProvider(auth), image_uploader=uploader or FakeUploader(),
                transport_factory=server.factory, request_timeout=1.0, auto_reconnect=False)


def test_im_start_auto_session_and_methods():
    auth = make_auth()
    server = FakeServer(auth, role='im')
    server.sessions_payload = session_payload()
    uploader = FakeUploader()
    im = make_im(server, uploader)
    im.start()
    assert im._ready_event.wait(1.0) and im.ready
    assert im.sessions['sessions'][0]['targetId'] == '55'
    data = im.get_sessions()
    assert data['sessions'][0]['maxSeqId'] == '10'
    server.session_create_payload = SessionCreateResponse_pb2.SessionCreateResponse().SerializeToString()
    created = im.open_session(55)
    assert isinstance(created, dict)
    assert im.close_session(55) is True
    server.pull_payload = PullOldResponse_pb2.PullOldResponse(messages=[Message_pb2.Message()]).SerializeToString()
    history = im.pull_messages(55, 0, 10)
    assert len(history['messages']) == 1
    history_old = im.im_pull_message(55, minSeq=0, maxSeq=10, count=10)
    assert len(history_old['messages']) == 1
    server.message_payload = send_response_payload()
    sent = im.send_text(55, 'hello')
    assert sent.get('seqId') == '12' and sent.get('clientSeqId') == '99'
    sent_image = im.send_image(55, b'png-bytes')
    assert sent_image['seqId'] == '12' and sent_image.get('messageTimestamp') == '1700000000000'
    assert uploader.calls == [(55, b'png-bytes')]
    im.close()


def test_im_push_message_event_and_aliases():
    auth = make_auth()
    server = FakeServer(auth, role='im')
    server.sessions_payload = session_payload()
    im = make_im(server)
    im.start()
    assert im._ready_event.wait(1.0)
    frame = make_downstream_frame('Push.Message', message_payload('push'), seq_id=501,
                                 key=server.sess_key, key_mode=2, instance_id=7)
    server.transports[0].push(frame)
    event = next(e for e in im.events() if e.command == 'Push.Message')
    assert isinstance(event, IMEvent)
    assert event.command == 'Push.Message' and event.payload['text'] == 'push'
    assert im.im_get_sessions()['sessions']
    im.close()


def test_im_requires_login():
    auth = make_auth(is_logined=False)
    server = FakeServer(auth, role='im')
    im = make_im(server, is_logined=False)
    with pytest.raises(NotInCar):
        im.start()


def test_im_send_image_upload_failure():
    auth = make_auth()
    server = FakeServer(auth, role='im')
    server.sessions_payload = session_payload()

    class BadUploader:
        def upload(self, target_uid, image_data):
            return {'error_msg': 'denied'}

    im = AcIM(auth_provider=AuthProvider(auth), image_uploader=BadUploader(),
              transport_factory=server.factory, request_timeout=1.0, auto_reconnect=False)
    im.start()
    with pytest.raises(WSRemoteError):
        im.send_image(55, b'bad')
    im.close()


def test_im_ready_resets_when_connection_drops():
    import time
    auth = make_auth()
    server = FakeServer(auth, role='im')
    server.sessions_payload = session_payload()
    im = AcIM(auth_provider=AuthProvider(auth), image_uploader=FakeUploader(),
              transport_factory=server.factory, request_timeout=1.0, auto_reconnect=True,
              reconnect_delay=0.2, max_reconnect_attempts=1)
    im.start()
    assert im._ready_event.wait(1.0) and im.ready
    server.transports[0].close()
    deadline = time.time() + 1.0
    while time.time() < deadline and im.ready:
        time.sleep(0.01)
    assert not im.ready
    im.close()


def test_im_reader_compat_callback():
    auth = make_auth()
    server = FakeServer(auth, role='im')
    server.sessions_payload = session_payload()
    seen = []

    class ReaderIM(AcIM):
        def reader(self, seq_id, command, result):
            seen.append(command)

    im = ReaderIM(auth_provider=AuthProvider(auth), image_uploader=FakeUploader(),
                  transport_factory=server.factory, request_timeout=1.0, auto_reconnect=False)
    im.start()
    assert im._ready_event.wait(1.0)
    frame = make_downstream_frame('Push.Message', message_payload('r'), seq_id=777,
                                 key=server.sess_key, key_mode=2, instance_id=7)
    server.transports[0].push(frame)
    import time
    deadline = time.time() + 1.0
    while time.time() < deadline and 'Push.Message' not in seen:
        time.sleep(0.01)
    assert 'Push.Message' in seen
    im.close()
