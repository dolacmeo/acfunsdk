# coding=utf-8
"""动态（AcMoment）与我的关注动态流（MyMoment）对象。"""
from .utils import parse, AcSource, AcDetail, resource_type_str_map, thin_string, limit_string

__author__ = 'dolacmeo'


class AcMoment(AcDetail):
    """用户动态详情：正文、图片、转发来源与移动端链接。"""

    def __init__(self, acer, rid: str | int, data: dict | None = None):
        if isinstance(rid, str) and rid.startswith('am'):
            rid = rid[2:]
        self.acer = acer
        super().__init__(acer, 10, rid, data)

    def loading_more(self):
        """从页面数据中取出 moment 主体数据。"""
        self.raw_data = self.raw_data.get("moment") or {}

    @property
    def mobile_url(self):
        """动态移动端页面地址。"""
        return f"{AcSource.routes['moment_mobile']}{self.resource_id}"

    @property
    def mobile_qrcode(self):
        """动态移动端页面二维码图片地址。"""
        parma = {
            "content": self.mobile_url,
            "contentType": "URL",
            "toShortUrl": False,
            "width": 100,
            "height": 100
        }
        return f"{AcSource.apis['qrcode']}?{parse.urlencode(parma)}"

    @property
    def title(self):
        """动态正文文本（替换 UBB 后压缩换行）。"""
        if self.is_404:
            return self._msg['404']
        text = self.raw_data.get("replaceUbbText", "")
        return thin_string(text)

    @property
    def moment_data(self):
        """动态主体数据字典。"""
        return self.raw_data.get('moment')

    @property
    def source_data(self):
        """转发来源数据字典。"""
        return self.raw_data.get('repostSource')

    @property
    def source_obj(self):
        """返回转发来源对应的资源对象，无来源返回 None。"""
        if not isinstance(self.source_data, dict):
            return None
        return self.acer.acfun.resource(self.source_data['resourceType'], self.source_data['resourceId'])

    @property
    def source_describe(self):
        """返回转发来源的简短描述文本。"""
        if not isinstance(self.source_data, dict):
            return None
        rtype = resource_type_str_map.get(str(self.source_data['resourceType']), str(self.source_data['resourceType']))
        content = limit_string(self.source_data.get("discoveryResourceFeedShowContent", ""), 10)
        content = ("#" + content) if len(content) else ""
        up_data = self.source_data['user']
        up_name = up_data['userName']
        return f"⋙{rtype}@{up_name}{content}"

    def __repr__(self):
        if self.is_404 or not self.moment_data:
            return f"AcMoment([am{self.resource_id}]404)"
        up_data = self.moment_data['user']
        up_name = up_data['name']
        txt_show = limit_string(self.title, 10)
        with_img = f"∮图x{len(self.moment_data['imgs'])}" if 'imgs' in self.moment_data else ""
        return f"AcMoment(@{up_name}#{txt_show}{with_img}{self.source_describe or ''})"


class MyMoment:
    """关注动态流：按类型切换标签并分页拉取关注动态。"""
    rts = {  # 0综合 2视频 3文章 10动态
        'all': 0,
        'video': 2,
        'article': 3,
        'moment': 10
    }

    def __init__(self, acer):
        self.acer = acer
        self.cursor = "0"
        self.limit = 10
        self.moment_data = []
        self.resourceTypes = 0

    @property
    def referer(self):
        """关注动态页地址。"""
        rtypes = {
            "0": "?tab=all",
            "2": "?tab=video",
            "3": "?tab=article",
        }
        query = rtypes.get(str(self.resourceTypes), "")
        return f"{AcSource.routes['feeds']}{query}"

    def set_tab(self, tab: str = 'all') -> bool:
        """切换动态类型标签（all/video/article/moment），切换成功返回 True。"""
        new = self.rts.get(tab, 0)
        if new != self.resourceTypes:
            self.resourceTypes = new
            self.cursor = "0"
            self.moment_data = list()
            return True
        return False

    def feed(self, limit: int = 10, obj: bool = False, refresh: bool = False) -> dict | None:
        """拉取一页关注动态；obj=True 时返回资源对象列表。"""
        if refresh is True:
            self.cursor = "0"
            self.moment_data = list()
        param = {
            "useWebp": False,
            "pcursor": self.cursor,
            "count": limit or self.limit,
            "resourceTypes": self.resourceTypes,
        }
        api_req = self.acer._request("GET", AcSource.apis['follow_feed'], params=param)
        api_data = api_req.json()
        if api_data.get('result') == 0:
            self.cursor = api_data.get('pcursor', self.cursor)
            self.moment_data.extend(api_data.get('feedList', []))
        if obj is False:
            return api_data.get('feedList', [])
        result = list()
        for x in api_data.get('feedList', []):
            result.append(self.acer.acfun.resource(x['resourceType'], x['resourceId']))
        return result
