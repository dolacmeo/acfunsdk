# coding=utf-8
"""评论（AcComment）与单条评论（Comment）对象。"""
import logging
from .utils import time
from .utils import AcSource, need_login, rate_sleep
from ..exceptions import WabbyWabbo

__author__ = 'dolacmeo'


class AcComment:
    """资源评论：拉取全部评论/楼层，支持发表、删除、查询与热门评论。"""
    resource_type_map = {
        "1": 2,  # 番剧
        "2": 3,  # 视频稿件
        "3": 1,  # 文章稿件
        "10": 4,  # 动态
    }

    sourceId = None

    def __init__(self, acer, rtype: str | int, rid: str | int, main=None):
        self.acer = acer
        self.sourceId = str(rid)
        self.sourceType = self.resource_type_map[str(rtype)]
        self.main = main if main is not None else self.acer.acfun.resource(rtype, rid)
        self.hot_comments = []
        self.root_comments = []
        self.sub_comments = {}
        self.commentIds = []
        self.commentsMap = {}
        self.total = 0

    def __repr__(self):
        return f"AcComment([ac{self.sourceId}] Σ{len(self.root_comments)})"

    @property
    def referer(self):
        """被评论资源的详情页地址。"""
        return self.main.referer

    def _get_data(self, page: int = 1, api_name: str = 'comment'):
        if api_name not in ('comment', 'comment_floor'):
            raise ValueError(f"api_name 无效: {api_name!r}")
        param = {
            "sourceId": self.sourceId,
            "sourceType": self.sourceType,
            "page": page,
            "pivotCommentId": 0,
            "newPivotCommentId": "",
            "t": str(time.time_ns())[:13],
            "supportZtEmot": True,
        }
        req = self.acer._request("GET", AcSource.apis[api_name], params=param)
        return req.json()

    def _get_sub(self, root_id, page: int = 1):
        param = {
            "sourceId": self.sourceId,
            "sourceType": self.sourceType,
            "rootCommentId": root_id,
            "page": page,
            "t": str(time.time_ns())[:13],
            "supportZtEmot": True
        }
        req = self.acer._request("GET", AcSource.apis['comment_subs'], params=param)
        return req.json()

    def get_all_comments(self, limit: int | None = None, max_pages: int | None = None):
        """分页拉取全部主评论、热评与子评论。

        limit 为兼容旧参数：含义是「最多拉取的主评论页数」（不是评论条数）；
        max_pages 同义，若同时传入则优先 max_pages；None 表示按接口 totalPage 全量拉取。
        """
        if max_pages is None:
            max_pages = limit
        self.hot_comments = list()
        self.root_comments = list()
        self.sub_comments = dict()
        self.total = 0
        page = 1
        page_max = 10
        while page <= page_max:
            if isinstance(max_pages, int) and page > max_pages:
                break
            api_data = self._get_data(page)
            if api_data.get('result') != 0:
                logging.warning("comments api error: %s", api_data)
                break
            self.hot_comments.extend(api_data.get('hotComments', []))
            self.root_comments.extend(api_data.get('rootComments', []))
            self.sub_comments.update(api_data.get('subCommentsMap', {}))
            total_count = api_data.get('commentCount', api_data.get('totalCount', api_data.get('total')))
            if self.total <= 0 and total_count is not None:
                try:
                    self.total = int(total_count)
                except (TypeError, ValueError):
                    pass
            try:
                page_max = int(api_data.get('totalPage', page))
            except (TypeError, ValueError):
                page_max = page
            try:
                cur_page = int(api_data.get('curPage', page))
            except (TypeError, ValueError):
                cur_page = page
            if cur_page < page:
                cur_page = page
            if page_max > 9:
                logging.debug("loading comments: %s/%s", page, page_max)
            page = cur_page + 1

        for rid, sub_data in self.sub_comments.items():
            if not isinstance(sub_data, dict) or 'pcursor' not in sub_data:
                continue
            while sub_data['pcursor'] != "no_more":
                sub_page = self._get_sub(rid, sub_data['pcursor'])
                if 'subComments' not in sub_page:
                    sub_data['pcursor'] = "no_more"
                    break
                sub_data.setdefault('subComments', []).extend(sub_page['subComments'])
                try:
                    sub_cur = int(sub_page.get('curPage', sub_data['pcursor']))
                    sub_total = int(sub_page.get('totalPage', sub_cur))
                except (TypeError, ValueError):
                    sub_data['pcursor'] = "no_more"
                    break
                if sub_cur < sub_total:
                    sub_data['pcursor'] = sub_cur + 1
                else:
                    sub_data['pcursor'] = "no_more"
                rate_sleep(self.acer, 0.1)

    def get_all_floors(self, limit: int | None = None, max_pages: int | None = None):
        """拉取全部楼层评论 ID 与评论映射。

        limit 为兼容旧参数（最多拉取的页数，等同 max_pages）；max_pages 优先。
        """
        if max_pages is None:
            max_pages = limit
        self.commentIds = list()
        self.commentsMap = dict()
        if isinstance(max_pages, int) and max_pages < 1:
            return
        first_page = self._get_data(1, 'comment_floor')
        if first_page.get('result') != 0:
            raise WabbyWabbo(f"comment_floor page=1 result={first_page.get('result')!r}")
        self.commentIds = list(first_page.get('commentIds') or [])
        self.commentsMap = dict(first_page.get('commentsMap') or {})
        try:
            page = int(first_page.get('curPage', 1))
        except (TypeError, ValueError):
            page = 1
        try:
            page_max = int(first_page.get('totalPage', page))
        except (TypeError, ValueError):
            page_max = page
        while page < page_max:
            if isinstance(max_pages, int) and page >= max_pages:
                break
            page += 1
            api_data = self._get_data(page, 'comment_floor')
            if api_data.get('result') != 0:
                raise WabbyWabbo(f"comment_floor page={page} result={api_data.get('result')!r}")
            self.commentIds.extend(api_data.get('commentIds') or [])
            self.commentsMap.update(api_data.get('commentsMap') or {})
            rate_sleep(self.acer, 0.5)

    @need_login
    def add(self, content: str, reply_id: str | int | None = None):
        """发表评论（可指定回复的评论 ID），成功返回 True。"""
        form_data = {
            "sourceId": self.sourceId,
            "sourceType": self.sourceType,
            "content": content,
            "replyToCommentId": reply_id or "",
        }
        req = self.acer._request("POST", AcSource.apis['comment_add'], data=form_data,
                                    headers={'referer': self.referer})
        return req.json().get('result') == 0

    @need_login
    def delete(self, floor: int):
        """删除指定楼层的评论，成功返回 True。"""
        this_comment = None
        for c in self.root_comments:
            if c.get('floor') == floor:
                this_comment = Comment(self.acer, c, self)
                break
        if this_comment is None:
            return False
        return this_comment.delete()

    def hot(self):
        """返回热门评论的 Comment 对象列表。"""
        datas = list()
        for c in self.hot_comments:
            datas.append(Comment(self.acer, c, self))
        return datas

    def list(self):
        """返回主评论的 Comment 对象列表。"""
        datas = list()
        for c in self.root_comments:
            datas.append(Comment(self.acer, c, self))
        return datas

    def get(self, floor: int):
        """按楼层号获取 Comment 对象，未找到返回 None。"""
        for x in self.root_comments:
            if x['floor'] == floor:
                return Comment(self.acer, x, self)
        return None

    def find(self, cid: int | str):
        """按评论 ID 在主评论与子评论中查找 Comment 对象。"""
        for x in self.root_comments:
            if x['commentId'] == int(cid):
                return Comment(self.acer, x, self)
        for x in self.sub_comments.values():
            for y in x.get('subComments', []):
                if y['commentId'] == int(cid):
                    return Comment(self.acer, y, self)
        return None


class Comment:
    """单条评论：读取字段、获取作者，支持点赞、取消点赞、删除与举报。"""
    resource_type = 6
    ac_num = None

    def __init__(self, acer, data: dict, main_obj: AcComment):
        self.acer = acer
        self.data = data
        self.ac_num = self.data.get('sourceId')
        self.main_obj = main_obj

    def cdata(self, name, default=None):
        """读取评论原始字段，缺失返回 default。"""
        return self.data.get(name, default)

    def up(self):
        """返回评论作者的 AcUp 对象。"""
        return self.acer.acfun.AcUp(self.cdata('userId'))

    def __repr__(self):
        content = self.data.get('content', '').replace('\r\n', '↲  ').replace('\n', '↲  ')
        return f"C([{self.cdata('commentId')}]#{self.cdata('floor')} {content} " \
               f"@{self.cdata('userName')}[{self.cdata('userId')}])"

    @property
    def referer(self):
        """带评论锚点的资源页地址。"""
        return f"{self.main_obj.referer}#ncid={self.data.get('commentId')}"

    @property
    def api_data(self):
        """返回评论操作所需的 sourceId/sourceType/commentId 字典。"""
        return {
            "sourceId": self.data.get('sourceId'),
            "sourceType": self.data.get('sourceType'),
            "commentId": self.data.get('commentId'),
        }

    @need_login
    def like(self):
        """点赞该评论；已点赞直接返回 True。"""
        if self.cdata('isLiked') is not True:
            req = self.acer._request("POST", AcSource.apis['comment_like'],
                                        data=self.api_data, headers={'referer': self.referer})
            return req.json().get('result') == 0
        return True

    @need_login
    def unlike(self):
        """取消点赞该评论；未点赞直接返回 True。"""
        if self.cdata('isLiked') is not False:
            req = self.acer._request("POST", AcSource.apis['comment_unlike'],
                                        data=self.api_data, headers={'referer': self.referer})
            return req.json().get('result') == 0
        return True

    @need_login
    def delete(self):
        """删除该评论，成功返回 True。"""
        req = self.acer._request("POST", AcSource.apis['comment_delete'],
                                    data=self.api_data, headers={'referer': self.referer})
        return req.json().get('result') == 0

    def report(self, crime: str, proof: str, description: str):
        """举报该评论。"""
        return self.acer.acfun.AcReport.submit(
            self.referer, self.resource_type, self.data.get('commentId'),
            self.cdata('userId', "0"),
            crime, proof, description)
