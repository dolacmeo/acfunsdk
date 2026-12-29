# coding=utf-8
"""WebSocket 协议编解码：帧头、AES-CBC、Protobuf 与直播信号映射。"""
from __future__ import annotations

# mypy: disable-error-code=attr-defined
import base64
import json
import threading
import time
import zlib

from Crypto import Random
from Crypto.Cipher import AES
from Crypto.Util.Padding import pad, unpad
from google.protobuf.json_format import MessageToJson
from google.protobuf.message import DecodeError

from .auth import RoomSnapshot, WsAuth
from .exceptions import WSProtocolError, WSRemoteError
from ._proto import (
    PacketHeader_pb2, TokenInfo_pb2, UpstreamPayload_pb2, DownstreamPayload_pb2,
    RegisterRequest_pb2, ClientConfigGetRequest_pb2, ClientConfigGetResponse_pb2,
    KeepAliveRequest_pb2, KeepAliveResponse_pb2, PingRequest_pb2, SessionListRequest_pb2, SessionListResponse_pb2, SessionCreateRequest_pb2, SessionCreateResponse_pb2, SessionRemoveRequest_pb2,
    PullOldRequest_pb2, PullOldResponse_pb2, Message_pb2, Image_pb2, Text_pb2, GroupMemberListGetRequest_pb2, GroupMemberListGetResponse_pb2,
    ZtLiveCsCmd_pb2, ZtLiveCsEnterRoom_pb2, ZtLiveCsHeartbeat_pb2, ZtLiveScMessage_pb2,
    ZtLiveCsUserExit_pb2,
    ZtLiveScActionSignal_pb2, ZtLiveScStateSignal_pb2, ZtLiveScNotifySignal_pb2,
    ZtLiveScStatusChanged_pb2, ZtLiveScTicketInvalid_pb2,
    CommonActionSignalComment_pb2, CommonActionSignalLike_pb2,
    CommonActionSignalUserEnterRoom_pb2, CommonActionSignalUserFollowAuthor_pb2,
    CommonActionSignalGift_pb2, CommonActionSignalRichText_pb2,
    CommonStateSignalDisplayInfo_pb2, CommonStateSignalTopUsers_pb2,
    CommonStateSignalRecentComment_pb2, CommonStateSignalChatCall_pb2,
    CommonStateSignalChatAccept_pb2, CommonStateSignalChatReady_pb2,
    CommonStateSignalChatEnd_pb2, CommonStateSignalCurrentRedpackList_pb2,
    CommonStateSignalAuthorChatCall_pb2, CommonStateSignalAuthorChatAccept_pb2,
    CommonStateSignalAuthorChatReady_pb2, CommonStateSignalAuthorChatEnd_pb2,
    CommonStateSignalAuthorChatChangeSoundConfig_pb2, CommonStateSignalPKAccept_pb2,
    CommonStateSignalPKInvitation_pb2, CommonStateSignalPKReady_pb2,
    CommonStateSignalPKSoundConfigChanged_pb2, CommonStateSignalPkEnd_pb2,
    CommonStateSignalPkStatistic_pb2, CommonStateSignalWishSheetCurrentState_pb2,
    CommonNotifySignalKickedOut_pb2, CommonNotifySignalViolationAlert_pb2,
    CommonNotifySignalLiveManagerState_pb2, acfun_live_pb2,
)

__author__ = 'dolacmeo'

__all__ = (
    'ProtosMaker', 'ProtosMap', 'message_to_dict', 'decode_frame', 'decode_frame_dict',
    'parse_signal_payload', 'build_push_ack_frame', 'GZIP_LIMIT',
)

GZIP_LIMIT = 8 * 1024 * 1024
HEADER_OFFSET = 12
IV_LENGTH = 16
FRAME_MAGIC = b'\xab\xcd\x00\x01'
_CLIENT_SEQ_LOCK = threading.Lock()
_CLIENT_SEQ = 0


def _next_client_seq() -> int:
    """进程内单调递增的 clientSeqId，避免同毫秒碰撞。"""
    global _CLIENT_SEQ
    with _CLIENT_SEQ_LOCK:
        _CLIENT_SEQ = max(_CLIENT_SEQ + 1, time.time_ns() // 1000)
        return _CLIENT_SEQ


class ProtosMap:
    """命令与 Protobuf 类型的映射，以及直播信号的 payload 解析器。"""

    command_rules = {
        'Basic.ClientConfigGet': ClientConfigGetResponse_pb2.ClientConfigGetResponse,
        'Basic.KeepAlive': KeepAliveResponse_pb2.KeepAliveResponse,
        'Message.Session': SessionListResponse_pb2.SessionListResponse,
        'Group.UserGroupList': GroupMemberListGetResponse_pb2.GroupMemberListGetResponse,
        'Message.PullOld': PullOldResponse_pb2.PullOldResponse,
        'Session.Create': SessionCreateResponse_pb2.SessionCreateResponse,
        'Message.Send': Message_pb2.Message,
        'Push.Message': Message_pb2.Message,
        'Message.SessionRemove': None,
        'Basic.Unregister': None,
    }
    live_acks = {
        'ZtLiveCsEnterRoomAck': ZtLiveCsEnterRoom_pb2.ZtLiveCsEnterRoomAck,
        'ZtLiveCsHeartbeatAck': ZtLiveCsHeartbeat_pb2.ZtLiveCsHeartbeatAck,
        'ZtLiveCsUserExitAck': ZtLiveCsUserExit_pb2.ZtLiveCsUserExitAck,
    }
    live_messages = {
        'ZtLiveScActionSignal': ZtLiveScActionSignal_pb2.ZtLiveScActionSignal,
        'ZtLiveScActionSignal.loader': {
            'CommonActionSignalComment': CommonActionSignalComment_pb2.CommonActionSignalComment,
            'CommonActionSignalLike': CommonActionSignalLike_pb2.CommonActionSignalLike,
            'CommonActionSignalUserEnterRoom': CommonActionSignalUserEnterRoom_pb2.CommonActionSignalUserEnterRoom,
            'CommonActionSignalUserFollowAuthor': CommonActionSignalUserFollowAuthor_pb2.CommonActionSignalUserFollowAuthor,
            'AcfunActionSignalThrowBanana': acfun_live_pb2.AcfunActionSignalThrowBanana,
            'CommonActionSignalGift': CommonActionSignalGift_pb2.CommonActionSignalGift,
            'CommonActionSignalRichText': CommonActionSignalRichText_pb2.CommonActionSignalRichText,
            'AcfunActionSignalJoinClub': acfun_live_pb2.AcfunActionSignalJoinClub,
        },
        'ZtLiveScStateSignal': ZtLiveScStateSignal_pb2.ZtLiveScStateSignal,
        'ZtLiveScStateSignal.loader': {
            'AcfunStateSignalDisplayInfo': acfun_live_pb2.AcfunStateSignalDisplayInfo,
            'CommonStateSignalDisplayInfo': CommonStateSignalDisplayInfo_pb2.CommonStateSignalDisplayInfo,
            'CommonStateSignalTopUsers': CommonStateSignalTopUsers_pb2.CommonStateSignalTopUsers,
            'CommonStateSignalRecentComment': CommonStateSignalRecentComment_pb2.CommonStateSignalRecentComment,
            'CommonStateSignalChatCall': CommonStateSignalChatCall_pb2.CommonStateSignalChatCall,
            'CommonStateSignalChatAccept': CommonStateSignalChatAccept_pb2.CommonStateSignalChatAccept,
            'CommonStateSignalChatReady': CommonStateSignalChatReady_pb2.CommonStateSignalChatReady,
            'CommonStateSignalChatEnd': CommonStateSignalChatEnd_pb2.CommonStateSignalChatEnd,
            'CommonStateSignalCurrentRedpackList': CommonStateSignalCurrentRedpackList_pb2.CommonStateSignalCurrentRedpackList,
            'CommonStateSignalAuthorChatCall': CommonStateSignalAuthorChatCall_pb2.CommonStateSignalAuthorChatCall,
            'CommonStateSignalAuthorChatAccept': CommonStateSignalAuthorChatAccept_pb2.CommonStateSignalAuthorChatAccept,
            'CommonStateSignalAuthorChatReady': CommonStateSignalAuthorChatReady_pb2.CommonStateSignalAuthorChatReady,
            'CommonStateSignalAuthorChatEnd': CommonStateSignalAuthorChatEnd_pb2.CommonStateSignalAuthorChatEnd,
            'CommonStateSignalAuthorChatChangeSoundConfig': CommonStateSignalAuthorChatChangeSoundConfig_pb2.CommonStateSignalAuthorChatChangeSoundConfig,
            'CommonStateSignalPKAccept': CommonStateSignalPKAccept_pb2.CommonStateSignalPKAccept,
            'CommonStateSignalPKInvitation': CommonStateSignalPKInvitation_pb2.CommonStateSignalPKInvitation,
            'CommonStateSignalPKReady': CommonStateSignalPKReady_pb2.CommonStateSignalPKReady,
            'CommonStateSignalPKSoundConfigChanged': CommonStateSignalPKSoundConfigChanged_pb2.CommonStateSignalPKSoundConfigChanged,
            'CommonStateSignalPkEnd': CommonStateSignalPkEnd_pb2.CommonStateSignalPkEnd,
            'CommonStateSignalPkStatistic': CommonStateSignalPkStatistic_pb2.CommonStateSignalPkStatistic,
            'CommonStateSignalWishSheetCurrentState': CommonStateSignalWishSheetCurrentState_pb2.CommonStateSignalWishSheetCurrentState,
        },
        'ZtLiveScNotifySignal': ZtLiveScNotifySignal_pb2.ZtLiveScNotifySignal,
        'ZtLiveScNotifySignal.loader': {
            'CommonNotifySignalKickedOut': CommonNotifySignalKickedOut_pb2.CommonNotifySignalKickedOut,
            'CommonNotifySignalViolationAlert': CommonNotifySignalViolationAlert_pb2.CommonNotifySignalViolationAlert,
            'CommonNotifySignalLiveManagerState': CommonNotifySignalLiveManagerState_pb2.CommonNotifySignalLiveManagerState,
        },
        'ZtLiveScStatusChanged': ZtLiveScStatusChanged_pb2.ZtLiveScStatusChanged,
        'ZtLiveScTicketInvalid': ZtLiveScTicketInvalid_pb2.ZtLiveScTicketInvalid,
    }


def message_to_dict(message) -> dict:
    """把 protobuf 消息转换为 camelCase dict；bytes 字段由 MessageToJson 转为 base64。"""
    return json.loads(MessageToJson(message, preserving_proto_field_name=False))


def _parse_message(cls, data: bytes):
    """解析 protobuf 消息并把 DecodeError 统一包装为 WSProtocolError。"""
    message = cls()
    try:
        message.ParseFromString(data)
    except DecodeError as exc:
        raise WSProtocolError(f'{cls.__name__} 解析失败: {exc}') from exc
    return message


def parse_signal_payload(msg_type: str, signal: str, payload: bytes) -> dict | None:
    """按直播信号类型解析 payload；没有映射时返回 None。"""
    loader = ProtosMap.live_messages.get(f'{msg_type}.loader', {}).get(signal)
    if loader is None:
        return None
    message = loader()
    message.ParseFromString(payload)
    return message_to_dict(message)


def _decode_key(value: str | bytes) -> bytes:
    if isinstance(value, (bytes, bytearray)):
        return bytes(value)
    try:
        key = base64.standard_b64decode(value)
    except Exception as exc:
        raise WSProtocolError(f'ssecurity 不是合法 base64: {exc}') from exc
    if len(key) not in (16, 24, 32):
        raise WSProtocolError(f'AES 密钥长度无效: {len(key)} 字节')
    return key


def _aes_encrypt(key: bytes, payload: bytes) -> bytes:
    iv = Random.new().read(AES.block_size)
    try:
        cipher = AES.new(key, AES.MODE_CBC, iv)
    except ValueError as exc:
        raise WSProtocolError(f'AES 密钥无效: {exc}') from exc
    return iv + cipher.encrypt(pad(payload, AES.block_size, 'pkcs7'))


def _aes_decrypt(key: bytes, data: bytes) -> bytes:
    if len(data) <= IV_LENGTH:
        raise WSProtocolError('加密 payload 长度不足')
    iv = data[:IV_LENGTH]
    payload = data[IV_LENGTH:]
    try:
        cipher = AES.new(key, AES.MODE_CBC, iv)
    except ValueError as exc:
        raise WSProtocolError(f'AES 密钥无效: {exc}') from exc
    try:
        return unpad(cipher.decrypt(payload), AES.block_size, 'pkcs7')
    except ValueError as exc:
        raise WSProtocolError('AES-CBC 解密失败') from exc


def decode_frame(raw: bytes, auth: WsAuth, session_key: bytes | None, direction: str = 'downstream'):
    """校验并解码一帧；direction 为 downstream（默认）或 upstream。返回 (header, payload_obj)。"""
    if len(raw) < HEADER_OFFSET:
        raise WSProtocolError('帧长度不足 12 字节')
    if raw[:4] != FRAME_MAGIC:
        raise WSProtocolError(f'帧 magic 错误: {raw[:4].hex()}')
    header_len = int.from_bytes(raw[4:8], 'big', signed=True)
    payload_len = int.from_bytes(raw[8:12], 'big', signed=True)
    if header_len < 0 or payload_len < 0:
        raise WSProtocolError('帧长度字段为负数')
    total = HEADER_OFFSET + header_len + payload_len
    if total != len(raw):
        raise WSProtocolError(f'帧声明长度 {total} 与实际长度 {len(raw)} 不一致')
    header = PacketHeader_pb2.PacketHeader()
    try:
        header.ParseFromString(raw[HEADER_OFFSET:HEADER_OFFSET + header_len])
    except DecodeError as exc:
        raise WSProtocolError(f'PacketHeader 解析失败: {exc}') from exc
    if int(header.encodingType) == 1:
        raise WSProtocolError('不支持 LZ4 编码的帧')
    frame_payload = raw[HEADER_OFFSET + header_len:total]
    mode = int(header.encryptionMode)
    if mode == 0:
        plain = frame_payload
    elif mode == 1:
        plain = _aes_decrypt(_decode_key(auth.ssecurity), frame_payload)
    elif mode == 2:
        if not session_key:
            raise WSProtocolError('缺少会话密钥 sessKey')
        plain = _aes_decrypt(session_key, frame_payload)
    else:
        raise WSProtocolError(f'不支持的 encryptionMode: {mode}')
    if int(header.decodedPayloadLen) != len(plain):
        raise WSProtocolError(f'decodedPayloadLen 不匹配: {header.decodedPayloadLen} != {len(plain)}')
    cls = DownstreamPayload_pb2.DownstreamPayload if direction == 'downstream' else UpstreamPayload_pb2.UpstreamPayload
    payload = cls()
    try:
        payload.ParseFromString(plain)
    except DecodeError as exc:
        raise WSProtocolError(f'{cls.__name__} 解析失败: {exc}') from exc
    return header, payload


def decode_frame_dict(raw: bytes, auth: WsAuth, session_key: bytes | None, direction: str = 'downstream') -> dict:
    """解码一帧并返回 dict（便于测试/高级用法）。"""
    header, payload = decode_frame(raw, auth, session_key, direction)
    return {'header': message_to_dict(header), 'payload': message_to_dict(payload)}


class ProtosMaker:
    """构造 WebSocket 帧并解析直播信号；保留旧版 Request 方法名。"""

    def __init__(self, auth: WsAuth, role: str = 'live', kpn: str | None = None, kpf: str | None = None,
                 sub_biz: str | None = None):
        self.auth = auth
        self.role = role
        if role == 'im':
            default_kpn, default_kpf, default_sub = 'ACFUN_APP', 'PC_WEB', ''
        else:
            default_kpn, default_kpf, default_sub = 'ACFUN_APP.LIVE_MATE', 'WINDOWS_PC', 'mainApp'
        self.kpn = kpn or default_kpn
        self.kpf = kpf or default_kpf
        self.sub_biz = default_sub if sub_biz is None else sub_biz
        self.app_id = 0
        self.instance_id = 0
        self.seq_id = 0
        self.session_key: bytes | None = None
        self._lock = threading.RLock()

    def apply_register(self, register_response, header=None):
        """保存 RegisterResponse 返回的 sessKey/instanceId/appId。"""
        if header is not None:
            self.app_id = int(getattr(header, 'appId', 0) or 0)
        self.instance_id = int(getattr(register_response, 'instanceId', 0) or 0)
        sess_key = getattr(register_response, 'sessKey', b'')
        if sess_key:
            self.session_key = bytes(sess_key)

    def _next_seq(self) -> int:
        with self._lock:
            self.seq_id += 1
            return self.seq_id

    def encode(self, command: str, payload=None, *, key_mode: int = 2, sub_biz: str | None = None,
               seq_id: int | None = None, header_seq_id: int | None = None, increment: bool = True) -> tuple[int, str, bytes]:
        """编码一帧并返回 (seq_id, command, frame)。"""
        if isinstance(payload, (bytes, bytearray)):
            payload_bytes = bytes(payload)
        elif payload is None:
            payload_bytes = b''
        else:
            payload_bytes = payload.SerializeToString()
        with self._lock:
            if seq_id is not None:
                seq = int(seq_id)
            elif increment:
                seq = self._next_seq()
            else:
                seq = self.seq_id
            upstream = UpstreamPayload_pb2.UpstreamPayload()
            upstream.command = command
            upstream.seqId = seq
            upstream.retryCount = 1
            upstream.subBiz = self.sub_biz if sub_biz is None else sub_biz
            upstream.payloadData = payload_bytes
            payload_body = upstream.SerializeToString()
            header = PacketHeader_pb2.PacketHeader()
            header.appId = self.app_id
            header.uid = self.auth.uid
            header.instanceId = self.instance_id
            header.decodedPayloadLen = len(payload_body)
            header.encryptionMode = key_mode
            header.seqId = seq if header_seq_id is None else int(header_seq_id)
            header.kpn = self.kpn
            if key_mode == 1:
                token_info = TokenInfo_pb2.TokenInfo()
                token_info.tokenType = 1
                token_info.token = self.auth.service_token.encode('utf-8')
                header.tokenInfo.CopyFrom(token_info)
            if key_mode == 0:
                encrypted = payload_body
            elif key_mode == 1:
                encrypted = _aes_encrypt(_decode_key(self.auth.ssecurity), payload_body)
            elif key_mode == 2:
                if not self.session_key:
                    raise WSProtocolError('尚未注册，缺少 sessKey')
                encrypted = _aes_encrypt(self.session_key, payload_body)
            else:
                raise WSProtocolError(f'不支持的 key_mode: {key_mode}')
            header_bytes = header.SerializeToString()
            frame = b''.join([
                FRAME_MAGIC, len(header_bytes).to_bytes(4, 'big'), len(encrypted).to_bytes(4, 'big'),
                header_bytes, encrypted,
            ])
            return seq, command, frame

    def BasicRegister_Request(self):
        """构造 Basic.Register 请求（服务 token 加密）。"""
        payload = RegisterRequest_pb2.RegisterRequest()
        payload.appInfo.sdkVersion = '2.13.11-rc.2'
        payload.appInfo.linkVersion = '2.13.8'
        payload.deviceInfo.platformType = 9
        payload.deviceInfo.deviceModel = 'h5'
        payload.deviceInfo.deviceId = self.auth.did
        payload.presenceStatus = 1
        payload.appActiveStatus = 1
        payload.instanceId = self.instance_id
        payload.ztCommonInfo.kpn = self.kpn
        payload.ztCommonInfo.kpf = self.kpf
        payload.ztCommonInfo.uid = self.auth.uid
        payload.ztCommonInfo.did = self.auth.did
        return self.encode('Basic.Register', payload, key_mode=1)

    def ClientConfigGet_Request(self):
        """构造 Basic.ClientConfigGet 请求。"""
        payload = ClientConfigGetRequest_pb2.ClientConfigGetRequest()
        payload.version = 1
        return self.encode('Basic.ClientConfigGet', payload, key_mode=2)

    def KeepAlive_Request(self):
        """构造 Basic.KeepAlive 请求。"""
        payload = KeepAliveRequest_pb2.KeepAliveRequest()
        payload.presenceStatus = 1
        payload.appActiveStatus = 1
        return self.encode('Basic.KeepAlive', payload, key_mode=2)

    def Unregister_Request(self):
        """构造 Basic.Unregister 请求。"""
        return self.encode('Basic.Unregister', b'', key_mode=2)

    def BasicPing_Request(self):
        """构造 Basic.Ping 请求。"""
        payload = PingRequest_pb2.PingRequest()
        payload.pingType = 2
        return self.encode('Basic.Ping', payload, key_mode=2)

    def PushAck_Request(self, header_seq_id: int):
        """构造 Push Ack：PacketHeader.seqId 回显，UpstreamPayload.seqId 保持当前值。"""
        return self.encode('Push.ZtLiveInteractive.Message', b'', key_mode=2, sub_biz='mainApp',
                           increment=False, header_seq_id=header_seq_id)

    def MessageSession_Request(self, sync_cookie=None, category_id: int = 0):
        """构造 Message.Session 请求。"""
        payload = SessionListRequest_pb2.SessionListRequest()
        payload.categoryId = category_id
        if sync_cookie is not None:
            payload.syncCookie.CopyFrom(sync_cookie)
        return self.encode('Message.Session', payload, key_mode=2, sub_biz='')

    def SessionCreate_Request(self, target_uid: int):
        """构造 Session.Create 请求。"""
        payload = SessionCreateRequest_pb2.SessionCreateRequest()
        payload.chatTarget.targetId = str(target_uid)
        payload.chatTarget.targetType = 0
        return self.encode('Session.Create', payload, key_mode=2, sub_biz='')

    def SessionRemove_Request(self, target_uid: int):
        """构造 Message.SessionRemove 请求。"""
        payload = SessionRemoveRequest_pb2.SessionRemoveRequest()
        payload.targetId = int(target_uid)
        payload.strTargetId = str(target_uid)
        return self.encode('Message.SessionRemove', payload, key_mode=2, sub_biz='')

    def UserGroupList_Request(self):
        """构造 Group.UserGroupList 请求。"""
        payload = GroupMemberListGetRequest_pb2.GroupMemberListGetRequest()
        payload.groupId = b'0'
        payload.syncCookie.syncOffset = -1
        return self.encode('Group.UserGroupList', payload, key_mode=2, sub_biz='')

    def MessagePullOld_Request(self, uid: int, min_seq: int, max_seq: int, count: int = 10):
        """构造 Message.PullOld 请求。"""
        payload = PullOldRequest_pb2.PullOldRequest()
        payload.target.appId = 0
        payload.target.uid = int(uid)
        payload.minSeq = int(min_seq)
        payload.maxSeq = int(max_seq)
        payload.count = int(count)
        payload.targetId = int(uid)
        payload.strTargetId = str(uid)
        return self.encode('Message.PullOld', payload, key_mode=2, sub_biz='')

    def Message_Request(self, target_uid: int, content: bytes, content_type: int = 0):
        """构造 Message.Send 请求。"""
        payload = Message_pb2.Message()
        now_ms = int(time.time() * 1000)
        payload.clientSeqId = _next_client_seq()
        payload.timestampMs = now_ms
        payload.fromUser.appId = 13
        payload.fromUser.uid = self.auth.uid
        payload.targetId = int(target_uid)
        payload.toUser.appId = 13
        payload.toUser.uid = int(target_uid)
        payload.contentType = content_type
        payload.content = content
        payload.strTargetId = str(target_uid)
        return self.encode('Message.Send', payload, key_mode=2, sub_biz='')

    def MessageContent_Request(self, target_uid: int, content: str):
        """构造发送文本私信的请求。"""
        text = Text_pb2.Text()
        text.text = content
        return self.Message_Request(target_uid, text.SerializeToString(), content_type=0)

    def MessageImage_Request(self, target_uid: int, image_uri: str, image_data: bytes):
        """构造发送图片私信的请求。"""
        image = Image_pb2.Image()
        image.uri = image_uri
        image.width = 300
        image.height = 300
        image.contentLength = len(image_data)
        return self.Message_Request(target_uid, image.SerializeToString(), content_type=1)

    def ZtLiveInteractive_CsCmd(self, cmd: str, cmd_payload, room: RoomSnapshot, ticket: str):
        """构造 Global.ZtLiveInteractive.CsCmd 帧。"""
        payload = ZtLiveCsCmd_pb2.ZtLiveCsCmd()
        payload.cmdType = cmd
        if cmd_payload is not None:
            payload.payload = cmd_payload.SerializeToString() if hasattr(cmd_payload, 'SerializeToString') else bytes(cmd_payload)
        payload.liveId = room.live_id
        payload.ticket = ticket
        return self.encode('Global.ZtLiveInteractive.CsCmd', payload, key_mode=2, sub_biz='mainApp')

    def ZtLiveCsEnterRoom_Request(self, room: RoomSnapshot, ticket: str | None = None,
                                  reconnect_count: int = 0, last_error_code: int = 0):
        """构造进房请求。"""
        payload = ZtLiveCsEnterRoom_pb2.ZtLiveCsEnterRoom()
        payload.isAuthor = self.auth.uid == room.author_uid
        payload.reconnectCount = int(reconnect_count)
        payload.lastErrorCode = int(last_error_code)
        payload.enterRoomAttach = room.enter_room_attach
        payload.clientLiveSdkVersion = 'kwai-acfun-live-link'
        return self.ZtLiveInteractive_CsCmd('ZtLiveCsEnterRoom', payload, room, ticket or '')

    def ZtLiveCsHeartbeat_Request(self, sequence: int, timestamp_ms: int | None = None):
        """构造心跳请求。"""
        payload = ZtLiveCsHeartbeat_pb2.ZtLiveCsHeartbeat()
        payload.clientTimestampMs = int(timestamp_ms if timestamp_ms is not None else time.time() * 1000)
        payload.sequence = int(sequence)
        return self.ZtLiveInteractive_CsCmd('ZtLiveCsHeartbeat', payload, self._live_room, self._live_ticket)

    def ZtLiveCsUserExit_Request(self, room: RoomSnapshot, ticket: str):
        """构造退房请求。"""
        return self.ZtLiveInteractive_CsCmd('ZtLiveCsUserExit', None, room, ticket)

    def ZtLiveInteractiveMessage_Request(self, header_seq_id: int | None = None):
        """构造空 Push 确认；传入 header_seq_id 时回显收到的 seqId。"""
        if header_seq_id is None:
            return self.encode('Push.ZtLiveInteractive.Message', b'', key_mode=2, sub_biz='mainApp')
        return self.PushAck_Request(header_seq_id)

    def set_live_context(self, room: RoomSnapshot, ticket: str):
        """保存当前直播房间/票，供旧式心跳方法使用。"""
        self._live_room = room
        self._live_ticket = ticket

    def decode(self, message: bytes, direction: str = 'downstream'):
        """解码一帧并返回 (seq_id, command, result_dict 或 base64)。"""
        header, payload = decode_frame(message, self.auth, self.session_key, direction)
        command = getattr(payload, 'command', '')
        error_code = int(getattr(payload, 'errorCode', 0) or 0)
        if error_code:
            raise WSRemoteError(getattr(payload, 'errorMsg', '') or f'error {error_code}', code=error_code,
                                command=command, seq_id=int(getattr(header, 'seqId', 0) or 0))
        if command in ('Global.ZtLiveInteractive.CsCmd',):
            cmd_ack = _parse_message(ZtLiveCsCmd_pb2.ZtLiveCsCmdAck, payload.payloadData)
            ack_type = cmd_ack.cmdAckType
            if ack_type in ProtosMap.live_acks:
                cls = ProtosMap.live_acks[ack_type]
                msg = _parse_message(cls, cmd_ack.payload)
                return int(header.seqId), f'LiveCmd.{ack_type}', message_to_dict(msg)
            return int(header.seqId), 'Global.ZtLiveInteractive.CsCmd', message_to_dict(cmd_ack)
        if command == 'Push.ZtLiveInteractive.Message':
            live_push = _parse_message(ZtLiveScMessage_pb2.ZtLiveScMessage, payload.payloadData)
            msg_type = live_push.messageType
            if int(live_push.compressionType) == 2:
                try:
                    obj = zlib.decompressobj(16 + zlib.MAX_WBITS)
                    msg_payload = obj.decompress(bytes(live_push.payload), GZIP_LIMIT + 1)
                    if len(msg_payload) > GZIP_LIMIT or obj.unconsumed_tail:
                        raise WSProtocolError('直播推送解压后超过 8 MiB 限制')
                    msg_payload += obj.flush()
                    if len(msg_payload) > GZIP_LIMIT:
                        raise WSProtocolError('直播推送解压后超过 8 MiB 限制')
                except WSProtocolError:
                    raise
                except Exception as exc:
                    raise WSProtocolError(f'直播推送 gzip 解压失败: {exc}') from exc
            else:
                msg_payload = bytes(live_push.payload)
            return int(header.seqId), f'LivePush.{msg_type}', {'message_type': msg_type, 'payload': base64.standard_b64encode(msg_payload).decode()}
        proto_cls = ProtosMap.command_rules.get(command)
        if proto_cls is not None:
            msg = _parse_message(proto_cls, payload.payloadData)
            return int(header.seqId), command, message_to_dict(msg)
        return int(header.seqId), command, base64.standard_b64encode(payload.payloadData).decode()


def build_push_ack_frame(auth: WsAuth, session_key: bytes, header_seq_id: int, seq_id: int = 0,
                         kpn: str = 'ACFUN_APP.LIVE_MATE') -> bytes:
    """独立构造 Push Ack 帧，便于测试/兼容旧调用。"""
    maker = ProtosMaker(auth, role='live', kpn=kpn)
    maker.session_key = session_key
    maker.seq_id = seq_id
    return maker.PushAck_Request(header_seq_id)[2]
