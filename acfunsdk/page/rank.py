# coding=utf-8
"""排行榜（AcRank）对象。"""
from .utils import parse, Literal
from .utils import AcSource
from .video import AcVideo
from .article import AcArticle

__author__ = 'dolacmeo'


class AcRank:
    """排行榜：按分区、子分区、数量与时间范围获取排行数据。"""
    date_ranges = ['DAY', 'THREE_DAYS', 'WEEK']
    raw_data = None

    def __init__(self, acer,
                 cid: int | None = None,
                 sub_cid: int | None = None,
                 limit: int = 50,
                 date_range: Literal['DAY', 'THREE_DAYS', 'WEEK', None] = None):  # noqa: F821
        self.acer = acer
        self.cid = cid if isinstance(cid, int) else ""
        self.sub_cid = sub_cid if isinstance(sub_cid, int) else ""
        self.limit = limit
        self.date_range = date_range if date_range in self.date_ranges else self.date_ranges[0]
        self.get_data()

    def __repr__(self):
        this_id = self.sub_cid or self.cid or "ALL"
        return f"AcRank(#{this_id} {self.date_range})"

    @property
    def referer(self):
        """排行榜页面地址。"""
        param = {
            "pcid": self.cid or "-1",
            "cid": self.sub_cid or "-1",
            "range": self.date_range
        }
        return f"{AcSource.routes['rank']}?{parse.urlencode(param)}"

    def get_data(self):
        """请求排行榜接口并写入 raw_data。"""
        param = {
            "channelId": self.cid,
            "subChannelId": self.sub_cid,
            "rankLimit": self.limit,
            "rankPeriod": self.date_range
        }
        api_req = self.acer._request("GET", AcSource.apis['rank_list'], params=param)
        api_data = api_req.json()
        if api_data.get('result') == 0:
            self.raw_data = api_data.get('rankList')

    def channel(self):
        """返回排行榜对应的栏目 AcChannel 对象。"""
        return self.acer.acfun.AcChannel(self.sub_cid or self.cid)

    def contents(self) -> list | None:
        """返回排行内容对应的视频/文章对象列表，无数据返回 None。"""
        if self.raw_data is None:
            return None
        data_list = list()
        for content in self.raw_data:
            if content['contentType'] == 2:
                data_list.append(AcVideo(self.acer, content['dougaId'], content))
            elif content['contentType'] == 3:
                data_list.append(AcArticle(self.acer, content['resourceId'], content))
        return data_list

    def ups(self) -> list | None:
        """返回排行内容作者对应的 AcUp 对象列表，无数据返回 None。"""
        if self.raw_data is None:
            return None
        data_list = list()
        for content in self.raw_data:
            data_list.append(self.acer.acfun.AcUp(content['userId']))
        return data_list
