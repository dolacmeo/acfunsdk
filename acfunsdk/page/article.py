# coding=utf-8
"""文章（AcArticle）与文章流（AcWen）页面对象。"""
from .utils import AcSource, AcDetail, not_404
from ..exceptions import ShuiNi

__author__ = 'dolacmeo'


class AcArticle(AcDetail):
    """文章详情：标题、标签、正文分段、封面、相关推荐与所属栏目。"""

    def __init__(self, acer, rid: str | int, data: dict | None = None):
        if isinstance(rid, str) and rid.startswith('ac'):
            rid = rid[2:]
        super().__init__(acer, 3, rid, data)

    @property
    def title(self):
        """文章标题。"""
        if self.is_404:
            return self._msg['404']
        return self.raw_data.get('contentTitle', self.raw_data.get('title', ""))

    @property
    def tags(self):
        """文章标签列表。"""
        if self.is_404:
            return self._msg['404']
        return self.raw_data.get('tagList', [])

    @property
    def contents(self):
        """文章正文分段（parts）数据。"""
        if self.is_404:
            return self._msg['404']
        return self.raw_data.get('parts', [])

    @property
    def cover(self):
        """文章封面图地址。"""
        if self.is_404:
            return None
        return self.raw_data.get("coverUrl")

    def __repr__(self):
        if self.is_404:
            return f"AcArticle([ac{self.resource_id}]404)"
        user_name = self._up_name or (str(self._up_uid) if self._up_uid is not None else "")
        user_txt = "" if len(user_name) == 0 else f" @{user_name}"
        return f"AcArticle([ac{self.resource_id}]{self.title}{user_txt})".encode(errors='replace').decode()

    @not_404
    def recommends(self, obj: bool = False) -> dict | None:
        """获取相关推荐文章；obj=True 时返回 AcArticle 对象列表。"""
        self._ensure_loaded()
        if self.is_404 or self.page_obj is None:
            raise ShuiNi("水逆 (你想要的并不存在)")
        articles = list()
        for item in self.page_obj.select('#main > section.area > .content > .fr > .contribution.weblog-item'):
            this_url = item.select_one('.contb-title a').attrs['href']
            ac_num = this_url[5:]
            data = {
                'title': item.select_one('.contb-title').a.text,
                'shareUrl': AcSource.routes['share'] + ac_num,
                'viewCount': item.select_one('.contb-count .view-count span.count').text,
                'commentCount': item.select_one('.contb-count .comm-count span.count').text,
                'user': self.raw_data.get('user', {})
            }
            if obj is True:
                articles.append(AcArticle(self.acer, ac_num))
            else:
                articles.append(data)
        return articles

    def AcWen(self) -> object | None:
        """返回文章所属领域的 AcWen 文章流对象。"""
        if self.is_404:
            return None
        rid = self.raw_data.get("realm", {}).get("realmId")
        return AcWen(self.acer, [rid])

    def AcChannel(self) -> object | None:
        """返回文章所属栏目的 AcChannel 对象。"""
        if self.is_404:
            return None
        cid = self.raw_data.get("channel", {}).get('id')
        return self.acer.acfun.AcChannel(cid)


class AcWen:
    """文章流：按领域、排序方式与时间范围分页拉取文章。"""
    realmIds = None
    cursor = "first_page"
    sortType = "createTime"
    onlyOriginal = False
    timeRange = "all"
    limit = 10

    def __init__(self, acer,
                 realmIds: list | None = None,
                 sortType: str = "createTime",
                 timeRange: str = "all",
                 onlyOriginal: bool = False,
                 limit: int = 10):
        self.acer = acer
        self.article_data = []
        self.realmIds = realmIds
        if sortType not in ('createTime', 'lastCommentTime', 'hotScore'):
            raise ValueError(f"sortType 无效: {sortType!r}")
        self.sortType = sortType
        if timeRange not in ('all', 'oneDay', 'threeDay', 'oneWeek', 'oneMonth'):
            raise ValueError(f"timeRange 无效: {timeRange!r}")
        self.timeRange = timeRange
        self.onlyOriginal = onlyOriginal
        self.limit = limit

    @property
    def referer(self):
        """文章流页面地址。"""
        return f"{AcSource.routes['index']}/v/list63/index.htm"

    def feed(self, obj: bool = True) -> dict | None:
        """拉取下一页文章；obj=True 时返回 AcArticle 列表，无更多或失败返回 None。"""
        if self.cursor == 'no_more':
            return None
        form_data = {
            "cursor": self.cursor,
            "sortType": self.sortType,
            "onlyOriginal": self.onlyOriginal,
            "timeRange": self.timeRange,
            "limit": self.limit,
        }
        if isinstance(self.realmIds, list):
            form_data['realmId'] = self.realmIds
        api_req = self.acer._request("POST", AcSource.apis['article_feed'], data=form_data)
        api_data = api_req.json()
        if api_data.get('result') == 0:
            self.cursor = api_data.get('cursor')
            new_data = api_data.get('data', [])
            self.article_data.extend(new_data)
            if obj is True:
                return [AcArticle(self.acer, x['articleId'], x) for x in new_data]
            return new_data
        return None

    def clean_cache(self) -> bool:
        """清空已缓存的文章数据。"""
        self.article_data = list()
        return True
