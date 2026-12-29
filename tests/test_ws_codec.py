# coding=utf-8
"""WS 编解码离线测试。"""
from __future__ import annotations

import base64

import pytest

from acfunsdk.ws._proto import ImcMessageType_pb2, OriginalImage_pb2, RegisterResponse_pb2
from acfunsdk.ws.auth import WsAuth
from acfunsdk.ws.codec import ProtosMaker, decode_frame, message_to_dict
from acfunsdk.ws.exceptions import WSProtocolError
from tests.ws_helpers import make_downstream_frame, service_key


def make_auth(is_logined=False):
    key = base64.standard_b64encode(b'0' * 16).decode('ascii')
    return WsAuth(uid=123, did='web_test', is_logined=is_logined, ssecurity=key,
                  visitor_st='visitor', api_st='api')


def test_register_frame_roundtrip_and_magic():
    auth = make_auth()
    maker = ProtosMaker(auth, role='live')
    seq, command, frame = maker.BasicRegister_Request()
    assert seq == 1 and command == 'Basic.Register'
    assert frame[:4] == b'\xab\xcd\x00\x01'
    header, payload = decode_frame(frame, auth, None, 'upstream')
    assert header.seqId == 1
    assert payload.command == 'Basic.Register'
    assert payload.subBiz == 'mainApp'


def test_push_ack_echoes_header_seq_without_incrementing():
    auth = make_auth()
    maker = ProtosMaker(auth, role='live')
    maker.session_key = b'1' * 16
    maker.seq_id = 9
    seq, command, frame = maker.PushAck_Request(77)
    assert seq == 9 and command == 'Push.ZtLiveInteractive.Message'
    header, payload = decode_frame(frame, auth, maker.session_key, 'upstream')
    assert header.seqId == 77
    assert payload.seqId == 9
    assert maker.seq_id == 9


def test_decode_downstream_and_invalid_magic():
    auth = make_auth()
    frame = make_downstream_frame('Basic.KeepAlive', b'', seq_id=3, key=service_key(auth), key_mode=1)
    header, payload = decode_frame(frame, auth, None, 'downstream')
    assert header.seqId == 3 and payload.command == 'Basic.KeepAlive'
    with pytest.raises(WSProtocolError):
        decode_frame(b'\x00' * 12, auth, None, 'downstream')


def test_latest_proto_fields():
    assert RegisterResponse_pb2.RegisterResponse.DESCRIPTOR.fields_by_name['accessPointsConfigWs'].number == 11
    assert ImcMessageType_pb2.ImcMessageType.Value('HTML_TEXT') == 16
    assert ImcMessageType_pb2.ImcMessageType.Value('TEMPLATE_MESSAGE_PLACE_HOLDER') == 102
    assert OriginalImage_pb2.OriginalImage.DESCRIPTOR.name == 'OriginalImage'


def test_message_to_dict_camel_case():
    auth = make_auth()
    maker = ProtosMaker(auth, role='live')
    _, _, frame = maker.BasicRegister_Request()
    header, payload = decode_frame(frame, auth, None, 'upstream')
    data = message_to_dict(header)
    assert data['seqId'] == '1'
