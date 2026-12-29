# coding=utf-8
"""合辑（AcAlbum）页面对象。"""
from __future__ import annotations

from .utils import AcSource, AcDetail, not_404

__author__ = 'dolacmeo'


class AcAlbum(AcDetail):
    """合辑详情：解析合辑信息与内容列表，支持收藏与列表对象转换。"""

    def __init__(self, acer, rid: str | int, data: dict | None = None):
        if isinstance(rid, str) and rid.startswith('aa'):
            rid = rid[2:]
        self.acer = acer
        self.content_list = []
        super().__init__(acer, 4, rid, data)

    @property
    def info(self):
        """返回合辑基本信息字典。"""
        return self.raw_data.get("albumInfo") or {}

    @property
    def view_count(self) -> int:
        """合辑浏览量（viewsCount）。"""
        return (self.info or {}).get("viewsCount", 0)

    @property
    def stow_count(self) -> int:
        """合辑收藏数（stowCount）。"""
        return (self.info or {}).get("stowCount", 0)

    @property
    def title(self):
        """合辑标题。"""
        if self.is_404:
            return self._msg['404']
        return self.info.get('title')

    @property
    def cover(self):
        """合辑封面图地址。"""
        if self.is_404:
            return None
        return self.info.get("coverImage")

    @property
    @not_404
    def up_uid(self):
        """合辑作者用户 ID。"""
        return self.info.get("authorId")

    @property
    @not_404
    def up_name(self):
        """合辑作者用户名。"""
        return self.info.get("authorName")

    @not_404
    def up(self):
        """返回合辑作者的 AcUp 对象（缓存）。"""
        uid = self.up_uid
        cached = getattr(self, '_up_cache', None)
        if cached is None or getattr(cached, 'uid', None) != uid:
            self._up_cache = self.acer.acfun.AcUp(uid)
        return self._up_cache

    def __repr__(self):
        if self.is_404:
            return f"AcAlbum([aa{self.resource_id}] 404)"
        return f"AcAlbum([aa{self.resource_id}]{self.title} @{self.up_name})".encode(errors='replace').decode()

    def loading_more(self):
        """加载合辑的全部内容列表。"""
        self._get_all_content()

    def _get_content(self, page: int = 1, limit: int = 50):
        param = {
            "page": page,
            "size": limit,
            "arubamuId": self.resource_id
        }
        api_req = self.acer._request("GET", AcSource.apis['album_list'], params=param)
        return api_req.json()

    def _get_all_content(self):
        raw_contents = self.raw_data.get("albumContent") or {}
        if not isinstance(raw_contents, dict):
            raw_contents = {}
        content_list = raw_contents.get('contentList', [])
        total_size = raw_contents.get('totalSize', 0)
        if len(content_list) == total_size:
            self.content_list = content_list
            return True
        self.content_list = list()
        page, page_max = 1, 2
        while page <= page_max:
            api_data = self._get_content(page)
            if api_data.get('result') != 0:
                break
            self.content_list.extend(api_data.get('contents', []))
            page_max = api_data.get('pageCount', page)
            page = api_data.get('page', 1)
            page += 1

    @not_404
    def list(self, obj: bool = False) -> list | None:
        """返回合辑内容；obj=True 时转换为 AcVideo/AcArticle 对象列表。"""
        if obj is False:
            return self.content_list
        if len(self.content_list) == 0:
            self._get_all_content()
        data_list = list()
        for content in self.content_list:
            if content['resourceTypeValue'] == 2:
                data_list.append(self.acer.acfun.AcVideo(content['resourceId']))
            elif content['resourceTypeValue'] == 3:
                data_list.append(self.acer.acfun.AcArticle(content['resourceId']))
        return data_list
