# coding=utf-8
"""WS 离线测试夹具：假传输与下行帧构造。"""
from __future__ import annotations

import base64
import threading

from acfunsdk.ws._proto import PacketHeader_pb2, DownstreamPayload_pb2, RegisterResponse_pb2
from acfunsdk.ws.codec import FRAME_MAGIC, _aes_encrypt, decode_frame


def service_key(auth) -> bytes:
    return base64.standard_b64decode(auth.ssecurity)


def make_downstream_frame(command: str, payload_data: bytes = b'', *, seq_id: int = 1,
                          key: bytes | None = None, key_mode: int = 2,
                          header_seq_id: int | None = None, app_id: int = 0, instance_id: int = 0,
                          down_seq_id: int = 0, flags: int = 1) -> bytes:
    """构造一条服务端下行帧，供假服务端回包使用（真实网关下行 flags=1，DownstreamPayload.seqId 常为 0）。"""
    down = DownstreamPayload_pb2.DownstreamPayload()
    down.command = command
    down.seqId = down_seq_id
    down.payloadData = payload_data
    plain = down.SerializeToString()
    header = PacketHeader_pb2.PacketHeader()
    header.appId = app_id
    header.instanceId = instance_id
    header.decodedPayloadLen = len(plain)
    header.encryptionMode = key_mode
    header.flags = flags
    header.seqId = seq_id if header_seq_id is None else header_seq_id
    if key_mode and key is not None:
        encrypted = _aes_encrypt(key, plain)
    else:
        encrypted = plain
    header_bytes = header.SerializeToString()
    return b''.join([FRAME_MAGIC, len(header_bytes).to_bytes(4, 'big'), len(encrypted).to_bytes(4, 'big'), header_bytes, encrypted])


class FakeTransport:
    """假 WebSocket 传输：记录发送帧，把发送帧交给测试回调生成服务端响应。"""

    def __init__(self, url: str, origin: str, handler):
        self.url = url
        self.origin = origin
        self.handler = handler
        self.sent: list[bytes] = []
        self.callbacks = None
        self._stop = threading.Event()
        self._lock = threading.Lock()

    def run(self, on_open, on_message, on_error, on_close):
        self.callbacks = (on_open, on_message, on_error, on_close)
        on_open()
        self._stop.wait(timeout=30)
        try:
            on_close(1000, 'closed')
        except Exception:
            pass

    def send(self, data: bytes):
        with self._lock:
            self.sent.append(data)
        self.handler(self, data)

    def push(self, frame: bytes):
        if self.callbacks is not None:
            self.callbacks[1](frame)

    def close(self):
        self._stop.set()


class FakeServer:
    """按角色处理客户端命令并回包的最小假服务端。"""

    def __init__(self, auth, *, role: str = 'live', sess_key: bytes = b'0123456789abcdef'):
        self.auth = auth
        self.role = role
        self.sess_key = sess_key
        self.transports: list[FakeTransport] = []
        self.heartbeat_interval_ms = 50
        self.sessions_payload = b''
        self.message_payload = b''
        self.pull_payload = b''
        self.session_create_payload = b''
        self.register_error = 0
        self.enter_room_error = 0
        self.push_frames: list[bytes] = []
        self.on_push_ack = None

    def factory(self, url: str, origin: str):
        transport = FakeTransport(url, origin, self.handle)
        self.transports.append(transport)
        return transport

    def _decode(self, data: bytes):
        key = self.sess_key
        try:
            header, up = decode_frame(data, self.auth, key, 'upstream')
        except Exception:
            header, up = decode_frame(data, self.auth, None, 'upstream')
        return header, up

    def handle(self, transport: FakeTransport, data: bytes):
        header, up = self._decode(data)
        command = up.command
        seq = int(header.seqId)
        if command == 'Basic.Register':
            reg = RegisterResponse_pb2.RegisterResponse()
            reg.sessKey = self.sess_key
            reg.instanceId = 7
            # 注册响应使用服务 token 密钥
            transport.push(make_downstream_frame('Basic.Register', reg.SerializeToString(), seq_id=seq,
                                                 key=service_key(self.auth), key_mode=1, app_id=13, instance_id=7))
            return
        if command == 'Push.ZtLiveInteractive.Message':
            if self.on_push_ack is not None:
                self.on_push_ack(header, up)
            return
        if command == 'Global.ZtLiveInteractive.CsCmd':
            from acfunsdk.ws._proto import ZtLiveCsCmd_pb2, ZtLiveCsEnterRoom_pb2, ZtLiveCsHeartbeat_pb2
            cmd = ZtLiveCsCmd_pb2.ZtLiveCsCmd()
            cmd.ParseFromString(up.payloadData)
            if cmd.cmdType == 'ZtLiveCsEnterRoom':
                if self.enter_room_error:
                    ack_cmd = ZtLiveCsCmd_pb2.ZtLiveCsCmdAck(
                        cmdAckType='ZtLiveCsEnterRoomAck', errorCode=self.enter_room_error,
                        errorMsg='enter room denied', payload=b'',
                    )
                    transport.push(make_downstream_frame('Global.ZtLiveInteractive.CsCmd',
                                                         ack_cmd.SerializeToString(), seq_id=seq,
                                                         key=self.sess_key, key_mode=2, instance_id=7))
                    return
                ack = ZtLiveCsEnterRoom_pb2.ZtLiveCsEnterRoomAck()
                ack.heartbeatIntervalMs = self.heartbeat_interval_ms
                ack_type = 'ZtLiveCsEnterRoomAck'
                ack_payload = ack.SerializeToString()
            elif cmd.cmdType == 'ZtLiveCsHeartbeat':
                ack = ZtLiveCsHeartbeat_pb2.ZtLiveCsHeartbeatAck()
                ack.serverTimestampMs = 1
                ack_type = 'ZtLiveCsHeartbeatAck'
                ack_payload = ack.SerializeToString()
            else:
                from acfunsdk.ws._proto import ZtLiveCsUserExit_pb2
                ack = ZtLiveCsUserExit_pb2.ZtLiveCsUserExitAck()
                ack_type = 'ZtLiveCsUserExitAck'
                ack_payload = ack.SerializeToString()
            ack_cmd = ZtLiveCsCmd_pb2.ZtLiveCsCmdAck(cmdAckType=ack_type, payload=ack_payload)
            transport.push(make_downstream_frame('Global.ZtLiveInteractive.CsCmd', ack_cmd.SerializeToString(),
                                                 seq_id=seq, key=self.sess_key, key_mode=2, instance_id=7))
            return
        if command == 'Basic.KeepAlive':
            from acfunsdk.ws._proto import KeepAliveResponse_pb2
            msg = KeepAliveResponse_pb2.KeepAliveResponse()
            transport.push(make_downstream_frame('Basic.KeepAlive', msg.SerializeToString(), seq_id=seq,
                                                 key=self.sess_key, key_mode=2, instance_id=7))
            return
        if command == 'Basic.ClientConfigGet':
            from acfunsdk.ws._proto import ClientConfigGetResponse_pb2
            msg = ClientConfigGetResponse_pb2.ClientConfigGetResponse()
            transport.push(make_downstream_frame('Basic.ClientConfigGet', msg.SerializeToString(), seq_id=seq,
                                                 key=self.sess_key, key_mode=2, instance_id=7))
            return
        if command == 'Message.Session':
            transport.push(make_downstream_frame('Message.Session', self.sessions_payload, seq_id=seq,
                                                 key=self.sess_key, key_mode=2, instance_id=7))
            return
        if command == 'Session.Create':
            transport.push(make_downstream_frame('Session.Create', self.session_create_payload, seq_id=seq,
                                                 key=self.sess_key, key_mode=2, instance_id=7))
            return
        if command == 'Message.PullOld':
            transport.push(make_downstream_frame('Message.PullOld', self.pull_payload, seq_id=seq,
                                                 key=self.sess_key, key_mode=2, instance_id=7))
            return
        if command == 'Message.Send':
            transport.push(make_downstream_frame('Message.Send', self.message_payload, seq_id=seq,
                                                 key=self.sess_key, key_mode=2, instance_id=7))
            return
        if command == 'Message.SessionRemove':
            transport.push(make_downstream_frame('Message.SessionRemove', b'', seq_id=seq,
                                                 key=self.sess_key, key_mode=2, instance_id=7))
            return
        if command == 'Basic.Unregister':
            return
