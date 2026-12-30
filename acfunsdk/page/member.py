# coding=utf-8
"""UP 主空间（AcUp）对象。"""
from typing import Any, cast

from .utils import json, time, Bs
from .utils import AcSource
from ..exceptions import WabbyWabbo, need_login
from .video import AcVideo
from .article import AcArticle
from .album import AcAlbum

__author__ = 'dolacmeo'


def _select_nodes(html: str, selector: str) -> list[Any]:
    """解析空间页片段并返回匹配节点（页面结构动态，按 Any 处理）。"""
    return cast(list[Any], Bs(html, 'lxml').select(selector))


class AcUp:
    """UP 主空间：资料、空间统计、投稿列表、关注关系与举报。"""
    resource_type = 5
    uid = None
    raw_data = None
    page_obj = None

    video_count = None
    article_count = None
    album_count = None
    following_count = None
    followed_count = None
    is_404 = False

    def __init__(self, acer, uid: str | int, up_data: dict | None = None):
        self.uid = int(uid)
        self.raw_data = dict() if up_data is None else up_data
        self.acer = acer
        if up_data is None:
            self._get_acup()

    def _get_acup(self):
        api_req = self.acer._request("GET", AcSource.apis['userInfo'], params={"userId": self.uid})
        api_data = api_req.json()
        if api_data.get('result') != 0:
            self.is_404 = True
            return None
        self.raw_data.update(api_data.get('profile', {}))

    @property
    def name(self):
        """UP 主昵称。"""
        if self.is_404:
            return None
        return self.raw_data.get('userName', self.raw_data.get('name'))

    @property
    def avatar(self):
        """UP 主头像地址。"""
        if self.is_404:
            return None
        return self.raw_data.get("headUrl")

    def __repr__(self):
        return f"AcUp([#{self.uid}] @{self.name})".encode(errors='replace').decode()

    @property
    def referer(self):
        """UP 主空间地址。"""
        return f"{AcSource.routes['up']}{self.uid}"

    def loading(self):
        """抓取 UP 主空间页并解析视频/文章/合辑与关注统计数。"""
        if self.is_404 is True:
            return None
        page_req = self.acer._request("GET", f"{AcSource.routes['up']}{self.uid}")
        self.page_obj = Bs(page_req.text, "lxml")
        self.video_count = self.page_obj.select_one(
            '.ac-space-contribute-list > .tags > li[data-index=video]').attrs['data-count']
        self.article_count = self.page_obj.select_one(
            '.ac-space-contribute-list > .tags > li[data-index=article]').attrs['data-count']
        self.album_count = self.page_obj.select_one(
            '.ac-space-contribute-list > .tags > li[data-index=album]').attrs['data-count']
        self.following_count = self.page_obj.select_one(
            '.tab-list > li[data-index=following] > span').text
        self.followed_count = self.page_obj.select_one(
            '.tab-list > li[data-index=followed] > span').text

    def AcLive(self) -> object:
        """返回该 UP 主的直播间对象 AcLiveUp。"""
        return self.acer.acfun.AcLiveUp(self.uid)

    @need_login
    def follow_add(self, attention: bool | None = None):
        """关注该 UP 主（attention 控制是否特别关注）。"""
        return self.acer.follow.add(self.uid, attention)

    @need_login
    def follow_remove(self):
        """取消关注该 UP 主。"""
        return self.acer.follow.remove(self.uid)

    def _get_data(self, viewer, page, limit, orderby) -> dict:
        viewers = ['video', 'article', 'album', 'following', 'followed']
        if viewer not in viewers:
            raise ValueError(f"viewer 无效: {viewer!r}")
        orders = ['newest', 'hotest']
        if orderby not in orders:
            raise ValueError(f"orderby 无效: {orderby!r}")
        param = {
            "reqID": viewers.index(viewer) + 1,
            "ajaxpipe": 1,
            "type": viewer,
            "page": page,
            "pageSize": limit,
            "t": str(time.time_ns())[:13]
        }
        if viewers.index(viewer) < 3:
            param.update({"quickViewId": f"ac-space-{viewer}-list", "order": orderby})
        else:
            param.update({"quickViewId": f"ac-space-{viewer}-user-list"})
        req = self.acer._request("GET", f"{AcSource.routes['up']}{self.uid}", params=param)
        if not req.text.endswith("/*<!-- fetch-stream -->*/"):
            raise WabbyWabbo("空间页 ajax 响应缺少 fetch-stream 尾标")
        return json.loads(req.text[:-25])

    def video(self, page=1, limit=10, orderby='newest') -> list:
        """分页获取 UP 主的视频列表。"""
        data = list()
        acer_data = self._get_data('video', page, limit, orderby)
        for item in _select_nodes(acer_data.get('html', ''), 'a.ac-space-video'):
            ac_num = item.attrs['href'][5:]
            infos = {
                'title': item.select_one('p.title').attrs['title'],
                'dougaId': ac_num,
                'coverUrl': item.select_one('.video > img').attrs['src'],
                'createTime': item.select_one('p.date').text.replace('/', '-'),
                'user': self.raw_data
            }
            data.append(AcVideo(self.acer, ac_num, infos))
        return data

    def article(self, page=1, limit=10, orderby='newest') -> list:
        """分页获取 UP 主的文章列表。"""
        data = list()
        acer_data = self._get_data('article', page, limit, orderby)
        for item in _select_nodes(acer_data.get('html', ''), '.ac-space-article'):
            ac_num = item.a.attrs['href'][5:]
            infos = {
                'title': item.a.attrs['title'],
                'dougaId': ac_num,
                'user': self.raw_data
            }
            data.append(AcArticle(self.acer, ac_num, infos))
        return data

    def album(self, page=1, limit=10, orderby='newest') -> list:
        """分页获取 UP 主的合辑列表。"""
        data = list()
        acer_data = self._get_data('album', page, limit, orderby)
        for item in _select_nodes(acer_data.get('html', ''), '.ac-space-album'):
            ac_num = item.a.attrs['href'][5:]
            data.append(AcAlbum(self.acer, ac_num))
        return data

    def _follow(self, key, page=1, limit=10, orderby='newest') -> list:
        if key not in ('following', 'followed'):
            raise ValueError(f"key 必须是 following / followed: {key!r}")
        data = list()
        acer_data = self._get_data(key, page, limit, orderby)
        for item in _select_nodes(acer_data.get('html', ''), 'li'):
            infos = {
                "id": item.select_one('div:nth-of-type(2) > a.name').attrs['href'][3:],
                "name": item.select_one('div:nth-of-type(2) > a.name').text
            }
            data.append(AcUp(self.acer, infos['id']))
        return data

    def following(self, page=1, limit=10, orderby='newest') -> list:
        """分页获取 UP 主的关注列表。"""
        return self._follow("following", page, limit, orderby)

    def followed(self, page=1, limit=10, orderby='newest') -> list:
        """分页获取 UP 主的粉丝列表。"""
        return self._follow("followed", page, limit, orderby)

    def report(self, crime: str, proof: str, description: str):
        """举报该 UP 主。"""
        return self.acer.acfun.AcReport.submit(
            self.referer, self.resource_type, self.uid,
            self.uid,
            crime, proof, description)

    def save_all(self, include_contributions: bool = True, force: bool = False):
        """保存 UP 主资料/头像/首屏投稿快照；未配置保存目录时抛 RuntimeError。"""
        saver = getattr(self.acer, 'saver', None)
        if saver is None:
            raise RuntimeError("未配置保存目录：请在 Acer(saver_path=...) 中设置 saver_path 后重试")
        job = saver.get_saver(self)
        if job is None:
            from ..saver.errors import SaverError
            raise SaverError(f"不支持保存的资源类型: {self.__class__.__name__}")
        return job.save_all(include_contributions=include_contributions, force=force)
