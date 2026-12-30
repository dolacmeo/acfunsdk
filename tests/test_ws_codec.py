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
    assert seq == 10 and command == 'Push.ZtLiveInteractive.Message'
    header, payload = decode_frame(frame, auth, maker.session_key, 'upstream')
    assert header.seqId == 77
    assert payload.seqId == 10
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

def test_decode_rejects_trailing_bytes_and_bad_protobuf():
    auth = make_auth()
    frame = make_downstream_frame('Basic.KeepAlive', b'', seq_id=3, key=service_key(auth), key_mode=1)
    with pytest.raises(WSProtocolError):
        decode_frame(frame + b'JUNK', auth, None, 'downstream')
    bad = b'\xab\xcd\x00\x01' + (4).to_bytes(4, 'big') + (0).to_bytes(4, 'big') + b'\xff\xff\xff\xff'
    with pytest.raises(WSProtocolError):
        decode_frame(bad, auth, None, 'downstream')


def test_message_request_client_seq_unique():
    from acfunsdk.ws._proto import Message_pb2
    auth = make_auth()
    maker = ProtosMaker(auth, role='im')
    maker.session_key = b'1' * 16
    seq1, cmd1, frame1 = maker.MessageContent_Request(55, 'a')
    seq2, cmd2, frame2 = maker.MessageContent_Request(55, 'b')
    _, up1 = decode_frame(frame1, auth, maker.session_key, 'upstream')
    _, up2 = decode_frame(frame2, auth, maker.session_key, 'upstream')
    m1, m2 = Message_pb2.Message(), Message_pb2.Message()
    m1.ParseFromString(up1.payloadData)
    m2.ParseFromString(up2.payloadData)
    assert m1.clientSeqId != m2.clientSeqId


def test_invalid_ssecurity_key_raises_protocol_error():
    auth = WsAuth(uid=1, did='d', is_logined=False,
                  ssecurity=base64.standard_b64encode(b'bad').decode('ascii'), visitor_st='v')
    maker = ProtosMaker(auth, role='live')
    with pytest.raises(WSProtocolError):
        maker.BasicRegister_Request()
