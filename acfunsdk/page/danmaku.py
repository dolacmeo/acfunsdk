# coding=utf-8
"""弹幕（AcDanmaku）与单条弹幕（Danmaku）对象。"""
from .utils import math
from .utils import AcSource, need_login, ms2time

__author__ = 'dolacmeo'


class AcDanmaku:
    """视频弹幕集合：分页拉取全部弹幕、列出 Danmaku 对象并发送弹幕。"""
    ac_num = None
    vid = None

    def __init__(self, acer, video_id: int, parent, data=None):
        self.acer = acer
        self.vid = video_id
        self.parent = parent
        if data is not None:
            self.danmaku_data = list(data)
        else:
            self.danmaku_data = []
            self._get_all_danmaku()

    def __repr__(self):
        return f"AcDanmaku([{self.vid}] Σ{len(self.danmaku_data)})"

    def _get_data(self, page=1, limit=200, sorttype=2, asc=True):
        param = {
            "resourceId": f"{self.vid}",
            "resourceType": "9",
            "enableAdvanced": True,
            "pcursor": f"{page}",
            "count": f"{limit}",
            "sortType": f"{sorttype}",
            "asc": asc,
        }
        api_req = self.acer._request("GET", AcSource.apis['danmaku'], params=param)
        api_data = api_req.json()
        if api_data.get("result") == 11:
            api_req = self.acer._request("GET", AcSource.apis['danmaku_lab'], params=param)
            api_data = api_req.json()
        return api_data

    def _get_all_danmaku(self):
        self.danmaku_data = list()
        limit = 200
        page = 1
        more = 1
        while more > 0:
            api_data = self._get_data(page)
            try:
                total = int(api_data.get('totalCount', 0) or 0)
            except (TypeError, ValueError):
                total = 0
            danmakus = api_data.get('danmakus') or []
            self.danmaku_data.extend(danmakus)
            if not danmakus:
                break
            more = math.ceil(total / limit) - page
            page += 1

    def list(self):
        """返回 Danmaku 对象列表。"""
        return [Danmaku(self.acer, self.vid, x, self.parent) for x in self.danmaku_data]

    @need_login
    def add(self, words, ms, color=16777215, mode=1, size=25):
        """发送弹幕（words 内容、ms 出现时间毫秒、color 颜色、mode 模式、size 字号）。"""
        danmaku = {
            "size": size,  # 大* 中25 小16
            "mode": mode,
            "color": color,
            "position": ms,
            "body": words,
            "type": "bangumi" if self.parent._objname == "AcBangumi" else "douga",
            "videoId": self.vid,
            "id": self.parent.resource_id,
            "subChannelId": (self.parent.raw_data.get("channel") or {}).get('id'),
            "subChannelName": (self.parent.raw_data.get("channel") or {}).get('name'),
            "roleId": ""
        }
        req = self.acer._request("POST", AcSource.apis['danmaku_add'],
                                    data=danmaku, headers={"referer": f"{AcSource.routes['index']}"})
        return req.json().get('result') == 0


class Danmaku:
    """单条弹幕：读取字段、获取发送者，支持点赞、屏蔽与举报。"""
    ac_num = None
    vid = None
    isLike = None

    def __init__(self, acer, video_id: int, data: dict, parent):
        self.acer = acer
        self.vid = video_id
        self.data = data
        self.video_data = {}
        self.parent = parent

    @property
    def userId(self):
        """发送者用户 ID。"""
        return self.data.get('userId')

    @property
    def position(self):
        """弹幕出现时间（毫秒）。"""
        return self.data.get('position')

    @property
    def body(self):
        """弹幕文本内容。"""
        return self.data.get('body')

    @property
    def danmakuId(self):
        """弹幕 ID。"""
        return self.data.get('danmakuId')

    def __repr__(self):
        return f"DM([{ms2time(self.position)}]#{self.danmakuId} {self.body} @{self.userId})"

    def up(self):
        """返回弹幕发送者的 AcUp 对象。"""
        return self.acer.acfun.AcUp(self.userId)

    @need_login
    def like(self):
        """点赞该弹幕，成功返回 True。"""
        req = self.acer._request("POST", AcSource.apis['danmaku_like'], params={"danmakuId": self.danmakuId})
        self.isLike = req.json().get('result') == 0
        return self.isLike is True

    @need_login
    def like_cancel(self):
        """取消点赞该弹幕，成功返回 True。"""
        req = self.acer._request("POST", AcSource.apis['danmaku_like_cancel'], params={"danmakuId": self.danmakuId})
        self.isLike = not (req.json().get('result') == 0)
        return self.isLike is False

    @need_login
    def block_words(self, word=None):
        """屏蔽该弹幕文本（或指定词），成功返回 True。"""
        req = self.acer._request("POST", AcSource.apis['danmaku_block_add'], params={
            "blockWordsType": 1,
            "blockWords": word or self.body
        })
        return req.json().get('result') == 0

    @need_login
    def block_acer(self):
        """屏蔽该弹幕发送者，成功返回 True。"""
        req = self.acer._request("POST", AcSource.apis['danmaku_block_add'], params={
            "blockWordsType": 2,
            "blockWords": str(self.userId)
        })
        return req.json().get('result') == 0

    @need_login
    def block_words_delete(self):
        """移除对该弹幕文本的屏蔽词，成功返回 True。"""
        req = self.acer._request("POST", AcSource.apis['danmaku_block_delete'], params={
            "blockWordsType": 1,
            "blockWordsList": self.body
        })
        return req.json().get('result') == 0

    @need_login
    def block_acer_delete(self):
        """移除对该弹幕发送者的屏蔽，成功返回 True。"""
        req = self.acer._request("POST", AcSource.apis['danmaku_block_delete'], params={
            "blockWordsType": 2,
            "blockWordsList": str(self.userId)
        })
        return req.json().get('result') == 0

    @need_login
    def report(self):
        """举报该弹幕，成功返回 True。"""
        parent_type = "bangumi" if getattr(self.parent, "_objname", None) == "AcBangumi" else "douga"
        req = self.acer._request("POST", AcSource.apis['danmaku_report'], params={
            "reportedUserId": self.userId,
            "danmakuId": self.danmakuId,
            "body": self.body,
            "type": parent_type,
            "id": self.parent.resource_id,
            "videoId": self.vid,
            "subChannelId": (self.parent.raw_data.get("channel") or {}).get('id'),
            "subChannelName": (self.parent.raw_data.get("channel") or {}).get('name'),
        })
        return req.json().get('result') == 0
