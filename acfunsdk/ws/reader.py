# coding=utf-8
"""直播事件格式化：把原始直播信号转换为旧版可读文本。"""
from __future__ import annotations

import json
import time

__author__ = 'dolacmeo'

__all__ = ('AcLiveReader',)

message_types = {
    'ZtLiveScActionSignal': '(粉丝互动)',
    'ZtLiveScStateSignal': '(数据更新)',
    'ZtLiveScNotifySignal': '(房管来啦)',
    'ZtLiveScStatusChanged': '(状态变更)',
    'ZtLiveScTicketInvalid': '(连接失效)[需要重连]',
}

signal_types = {
    'CommonActionSignalComment': '[送出弹幕]',
    'CommonActionSignalLike': '[爱心点赞]',
    'CommonActionSignalUserEnterRoom': '[进入房间]',
    'CommonActionSignalUserFollowAuthor': '[关注主播]',
    'AcfunActionSignalThrowBanana': '[投喂香蕉]',
    'CommonActionSignalGift': '[送出礼物]',
    'CommonActionSignalRichText': '[高级弹幕]',
    'AcfunActionSignalJoinClub': '[加守护团]',
    'AcfunStateSignalDisplayInfo': '[香蕉总数]',
    'CommonStateSignalDisplayInfo': '[在线人数][点赞数量]',
    'CommonStateSignalTopUsers': '[前三粉丝]',
    'CommonStateSignalRecentComment': '[近期弹幕]',
    'CommonStateSignalChatCall': '[连麦被叫呼叫]',
    'CommonStateSignalChatAccept': '[连麦被叫接受]',
    'CommonStateSignalChatReady': '[连麦被叫等待]',
    'CommonStateSignalChatEnd': '[连麦被叫结束]',
    'CommonStateSignalCurrentRedpackList': '[红包榜单]',
    'CommonStateSignalAuthorChatCall': '[连麦主叫呼叫]',
    'CommonStateSignalAuthorChatAccept': '[连麦主叫接受]',
    'CommonStateSignalAuthorChatReady': '[连麦主叫等待]',
    'CommonStateSignalAuthorChatEnd': '[连麦主叫结束]',
    'CommonStateSignalAuthorChatChangeSoundConfig': '[连麦主叫导播]',
    'CommonStateSignalPKAccept': '[连麦挑战接受]',
    'CommonStateSignalPKInvitation': '[连麦挑战邀请]',
    'CommonStateSignalPKReady': '[连麦挑战等待]',
    'CommonStateSignalPKSoundConfigChanged': '[连麦挑战导播]',
    'CommonStateSignalPkEnd': '[连麦挑战结束]',
    'CommonStateSignalPkStatistic': '[连麦挑战统计]',
    'CommonStateSignalWishSheetCurrentState': '[愿望列表状态]',
    'CommonNotifySignalKickedOut': '[踢出房间]',
    'CommonNotifySignalViolationAlert': '[违规警告]',
    'CommonNotifySignalLiveManagerState': '[房管状态]',
}

signal_decodes = {
    'CommonActionSignalComment': '💬{content}',
    'CommonStateSignalRecentComment': '🗨️{content}',
    'CommonActionSignalLike': '💕点赞了',
    'CommonActionSignalUserEnterRoom': '🎟️进入直播间',
    'CommonActionSignalUserFollowAuthor': '👀关注了主播',
    'AcfunActionSignalJoinClub': '👥加入守护团',
    'AcfunActionSignalThrowBanana': '🍌给主播投蕉',
    'CommonActionSignalGift': '🎁送出{batchSize}个[{giftName}]',
}


class AcLiveReader:
    """直播 Reader：按旧版格式把直播信号转换为可读文本，实例之间状态隔离。"""

    output_default = '{message}{signal}{time}{user}{content}'

    def __init__(self, **config):
        self.config = dict(config)
        self.filters = config.get('filters')
        self.gift_data = config.get('gift') or {}
        self.temps = []
        self.message_bans = []
        self.status = {}
        self.notices = []

    def __call__(self, data: list):
        self.recv(data)
        return self.output()

    @staticmethod
    def _signal_parts(item):
        """从 LiveEvent 或旧式 dict 中取出 (完整 signal, payload)。"""
        if isinstance(item, dict):
            signal = str(item.get('signal', ''))
            payload = item.get('payload')
        else:
            signal = str(getattr(item, 'signal_path', None) or getattr(item, 'signal', '') or '')
            payload = getattr(item, 'payload', None)
            if payload is None and getattr(item, 'raw_data', None):
                payload = item.raw_data
        return signal, payload

    def recv(self, data: list):
        """接收原始事件列表并解析；只保留 filters 指定维度的信号。"""
        for item in data or []:
            signal_path, payload = self._signal_parts(item)
            if not signal_path:
                continue
            if signal_path.count('.') == 0:
                signal_path += '.'
            msg_type, signal_name = signal_path.split('.', 1)
            if isinstance(self.filters, dict):
                mtypes = self.filters.get('mtype')
                signals = self.filters.get('signal')
                if mtypes is not None and msg_type not in mtypes:
                    continue
                if signals is not None and signal_name not in signals:
                    continue
            if signal_name in signal_decodes:
                self.decode(msg_type, signal_name, payload)
            elif 'StateSignal' in signal_name:
                self._room_status(msg_type, signal_name, payload)
            elif 'Notify' in signal_name:
                self._notify(msg_type, signal_name, payload)

    def output(self):
        """返回并清空已格式化的文本列表。"""
        display = self.config.get('output_temp', self.output_default)
        if display is None:
            display = self.output_default
        result = []
        for item in self.temps:
            result.append(display.format(**item))
        self.temps = []
        return result

    @staticmethod
    def _user_info(data, id_only: bool = False):
        if not isinstance(data, dict):
            return ''
        if id_only is True:
            return data.get('userId', '')
        base = f"<{data.get('userId', '')}@{data.get('nickname', '')}>"
        badge_text = data.get('badge')
        if badge_text:
            try:
                badge = json.loads(badge_text).get('medalInfo', {})
                if badge:
                    base += f"『{badge.get('clubName', '')}|lv{badge.get('level', '')}』"
            except (TypeError, ValueError, AttributeError):
                pass
        return base

    @staticmethod
    def _unix2string(t, f: str = '%H:%M:%S'):
        if t is None or t == '':
            return ''
        text = str(t)
        try:
            value = int(text[:10]) if len(text) > 10 else int(t)
            return time.strftime(f, time.localtime(value))
        except (TypeError, ValueError, OSError):
            return text

    def _room_status(self, mtype, signal, payload):
        if not isinstance(payload, dict):
            return True
        if signal in ('AcfunStateSignalDisplayInfo', 'CommonStateSignalDisplayInfo'):
            for key in ('bananaCount', 'watchingCount', 'likeCount'):
                if key in payload:
                    self.status[key] = payload[key]
        elif signal == 'CommonStateSignalTopUsers':
            self.status['topUsers'] = payload.get('user', [])
        return True

    def _notify(self, mtype, signal, payload):
        if not isinstance(payload, dict):
            return True
        for key in ('reason', 'violationContent', 'state'):
            if key in payload:
                self.notices.append(payload[key])
        return True

    def decode(self, mtype, signal, payload):
        """解析单类直播信号并追加格式化项。"""
        if isinstance(payload, dict):
            if ['comment'] == list(payload.keys()):
                payload = payload.get('comment', [])
            else:
                payload = [payload]
        if not isinstance(payload, (list, tuple)):
            return
        template = signal_decodes.get(signal)
        for item in payload:
            if not isinstance(item, dict):
                continue
            mname, sname = mtype, signal
            if self.config.get('type_name', True) is True:
                mname = message_types.get(mtype)
                sname = signal_types.get(signal)
            stime = item.get('sendTimeMs')
            if self.config.get('time_tans', True) is True:
                stime = self._unix2string(stime)
            user = self._user_info(item.get('userInfo'), self.config.get('userid_only', False))
            content = template
            if content is not None and 'content' in item:
                try:
                    content = content.format(content=item.get('content'))
                except (KeyError, IndexError, ValueError):
                    pass
            elif signal == 'CommonActionSignalGift' and content is not None:
                gift_name = str(item.get('giftId', ''))
                if isinstance(self.gift_data, dict):
                    gift_name = self.gift_data.get(gift_name, {}).get('giftName', 'UNKNOWN')
                content = content.format(batchSize=item.get('batchSize', ''), giftName=gift_name)
                if item.get('comboCount', 0) > 1:
                    content += f" 连击{item['comboCount']}"
            elif content is not None and '{content}' in content:
                try:
                    content = content.format(content=item.get('content', ''))
                except (KeyError, IndexError, ValueError):
                    pass
            self.temps.append({
                'message': mname, 'signal': sname, 'time': stime, 'user': user, 'content': content,
            })
