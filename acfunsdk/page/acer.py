# coding=utf-8
"""个人中心子模块：粉丝勋章、关注、收藏、合集、投稿、弹幕与香蕉商城。"""
from __future__ import annotations

from .utils import json, Literal
from .utils import AcSource
from ..exceptions import WabbyWabbo

__author__ = 'dolacmeo'

_DANMAKU_MANAGE_HEADERS = {
    'referer': 'https://member.acfun.cn/inter-active/danmaku-setting',
    'origin': 'https://member.acfun.cn',
}


class MyFansClub:
    """我的粉丝勋章：勋章列表、勋章信息与佩戴状态。"""

    def __init__(self, acer):
        self.acer = acer

    @property
    def referer(self):
        """勋章列表页地址。"""
        return f"{AcSource.routes['medallist']}"

    def medal_list(self):
        """获取已佩戴/拥有的直播勋章列表。"""
        api_req = self.acer._request("POST", AcSource.apis['live_medal_list'])
        api_data = api_req.json()
        if api_data.get("result") != 0:
            raise WabbyWabbo(f"live_medal_list result={api_data.get('result')!r}")
        return api_data.get("medalList")

    def medal_info(self, uid: str | int):
        """获取指定 UP 主的粉丝勋章信息。"""
        api_req = self.acer._request("POST", AcSource.apis['live_medal'], params={"uperId": uid})
        api_data = api_req.json()
        if api_data.get("result") != 0:
            raise WabbyWabbo(f"live_medal result={api_data.get('result')!r}")
        return api_data

    def medal_wear(self, uid: str | int, on_off: bool):
        """佩戴或卸下指定 UP 主的粉丝勋章。"""
        param = {"uperId": uid}
        on_off = "on" if on_off is True else "off"
        api_req = self.acer._request("POST", AcSource.apis[f"live_medal_wear_{on_off}"], params=param)
        api_data = api_req.json()
        if api_data.get("result") != 0:
            raise WabbyWabbo(f"live_medal_wear result={api_data.get('result')!r}")
        return api_data


class MyFollow:
    """我的关注：关注分组与关注/粉丝列表。"""

    def __init__(self, acer):
        self.acer = acer
        pass

    @property
    def referer(self):
        """关注列表页地址。"""
        return f"{AcSource.routes['member_following']}"

    def groups(self):
        """获取关注分组列表，失败返回 None。"""
        api_req = self.acer._request("GET", AcSource.apis['follow_groups'])
        api_data = api_req.json()
        if api_data.get('result') == 0:
            return api_data.get('groupList', [])
        return None

    def _follow_group_action(self, form_data: dict):
        api_req = self.acer._request("POST", AcSource.apis['follow_group'], data=form_data)
        return api_req.json().get('result') == 0

    def group_add(self, name: str):
        """新建关注分组，成功返回 True。"""
        form_data = {"action": 4, "groupName": name}
        return self._follow_group_action(form_data)

    def group_rename(self, gid: int | str, name: str):
        """重命名关注分组，成功返回 True。"""
        form_data = {"action": 6, "groupId": gid, "groupName": name}
        return self._follow_group_action(form_data)

    def group_remove(self, gid: int | str):
        """删除关注分组，成功返回 True。"""
        form_data = {"action": 5, "groupId": gid}
        return self._follow_group_action(form_data)

    def add(self, uid, attention: bool | None = None):
        """关注指定用户；attention 为 True/False 时设置或取消特别关注。"""
        form_data = {"toUserId": uid, "action": 1}
        if attention is True:
            form_data['action'] = 14
        elif attention is False:
            form_data['action'] = 15
        if form_data['action'] == 1:
            form_data['groupId'] = 0
        api_req = self.acer._request("POST", AcSource.apis['follow'], data=form_data)
        return api_req.json().get('result') == 0

    def remove(self, uid):
        """取消关注指定用户，成功返回 True。"""
        form_data = {"toUserId": uid, "action": 2}
        api_req = self.acer._request("POST", AcSource.apis['follow'], data=form_data)
        return api_req.json().get('result') == 0

    def my_fans(self, page: int = 1, limit: int = 10, obj: bool = False):
        """获取粉丝列表；obj=True 时返回 AcUp 对象列表。"""
        form_data = {"page": page, "count": limit, "action": 8}
        api_req = self.acer._request("POST", AcSource.apis['follow_fans'], data=form_data)
        api_data = api_req.json()
        if api_data.get('result') != 0:
            return None
        fans = api_data.get('friendList', [])
        if obj is True:
            return [self.acer.acfun.AcUp(x['userId'] if isinstance(x, dict) else x) for x in fans]
        return fans


class MyFavourite:
    """我的收藏：收藏夹分组管理及各类型收藏列表。"""

    def __init__(self, acer):
        self.acer = acer
        self.folders: list = []
        self.default_fid = None
        self.video_groups()

    @property
    def referer(self):
        """收藏页地址。"""
        return f"{AcSource.routes['member_favourite']}"

    def add(self, rtype: int, rid: str, fids: str | None = None):
        """收藏资源（rtype=2 的视频会映射为收藏类型 9），fids 为空时使用默认收藏夹。"""
        rtype = {"2": 9}.get(str(rtype), int(rtype))
        form_data = {"resourceId": rid, "resourceType": rtype}
        if fids is not None or rtype == 9:
            form_data['addFolderIds'] = str(fids or self.default_fid)
        req = self.acer._request("POST", AcSource.apis['favorite_add'], data=form_data,
                                    headers={"referer": AcSource.routes['index']})
        return req.json().get('result') == 0

    def cancel(self, rtype: int, rid: str, fids: str | None = None):
        """从收藏夹取消收藏资源。

        视频（rtype=2，接口类型 9）走 favorite/resource/remove，需要 delFolderIds；
        其余类型（番剧/文章/合辑）走 unFavorite，使用 resourceIds（复数）。
        """
        rtype = {"2": 9}.get(str(rtype), int(rtype))
        if rtype == 9:
            form_data = {
                "resourceId": rid,
                "resourceType": rtype,
                "delFolderIds": str(fids or self.default_fid),
            }
            api_name = 'favorite_resource_remove'
        else:
            form_data = {"resourceIds": rid, "resourceType": rtype}
            api_name = 'favorite_remove'
        req = self.acer._request("POST", AcSource.apis[api_name], data=form_data,
                                    headers={"referer": AcSource.routes['index']})
        return req.json().get('result') == 0

    def video_groups(self):
        """获取视频收藏夹分组列表并记录默认收藏夹 ID。"""
        api_req = self.acer._request("GET", AcSource.apis['favorite_list'])
        try:
            api_data = api_req.json()
        except ValueError:
            return None
        if api_data.get('result') == 0:
            self.folders = api_data.get('dataList') or []
            if self.folders:
                self.default_fid = self.folders[0].get('folderId')
            else:
                self.default_fid = None
            return self.folders
        return None

    def video_group_add(self, name: str):
        """新建视频收藏夹，成功返回 True。"""
        form_data = {"name": name}
        api_req = self.acer._request("POST", AcSource.apis['favorite_group_add'], data=form_data,
                                        headers={"referer": AcSource.routes['index']})
        return api_req.json().get('result') == 0

    def video_group_rename(self, fid: int | str, name: str):
        """重命名视频收藏夹，成功返回 True。"""
        form_data = {"folderId": fid, "name": name}
        api_req = self.acer._request("POST", AcSource.apis['favorite_group_update'], data=form_data,
                                        headers={"referer": AcSource.routes['index']})
        return api_req.json().get('result') == 0

    def video_group_remove(self, fid: int | str):
        """删除视频收藏夹，成功返回 True。"""
        form_data = {"folderId": fid}
        api_req = self.acer._request("POST", AcSource.apis['favorite_group_delete'], data=form_data,
                                        headers={"referer": AcSource.routes['index']})
        return api_req.json().get('result') == 0

    def video_list(self, fid: int | str, page: int = 1, limit: int = 10):
        """获取指定收藏夹内的视频列表。"""
        form_data = {"folderId": fid, "page": page, "perpage": limit}
        api_req = self.acer._request("POST", AcSource.apis['favorite_video'], data=form_data)
        data = api_req.json()
        if data.get('result') == 0:
            return data.get('favoriteList', [])
        return None

    def article_list(self, page: int = 1, limit: int = 10):
        """获取收藏的文章列表。"""
        form_data = {"page": page, "perpage": limit}
        api_req = self.acer._request("POST", AcSource.apis['favorite_article'], data=form_data)
        data = api_req.json()
        if data.get('result') == 0:
            return data.get('favoriteList', [])
        return None

    def bangumi_list(self, page: int = 1, limit: int = 10):
        """获取收藏的番剧列表。"""
        form_data = {"page": page, "perpage": limit}
        api_req = self.acer._request("POST", AcSource.apis['favorite_bangumi'], data=form_data)
        data = api_req.json()
        if data.get('result') == 0:
            return data.get('favoriteList', [])
        return None

    def album_list(self, page: int = 1, limit: int = 10):
        """获取收藏的合辑列表。"""
        form_data = {"page": page, "perpage": limit}
        api_req = self.acer._request("POST", AcSource.apis['favorite_album'], data=form_data)
        data = api_req.json()
        if data.get('result') == 0:
            return data.get('favoriteList', [])
        return None


class MyAlbum:
    """我的合辑：合辑增删改、内容管理与列表查询。"""

    def __init__(self, acer):
        self.acer = acer

    @property
    def referer(self):
        """我的合辑页地址。"""
        return f"{AcSource.routes['member_album']}"

    def list(self, page: int = 1, size: int = 10):
        """分页获取我的合辑列表。"""
        param = {"size": size, "page": page, "status": 0, "sort": 0}
        api_req = self.acer._request("GET", AcSource.apis["my_album_list"], params=param)
        api_data = api_req.json()
        if api_data.get("result") != 0:
            raise WabbyWabbo(f"my_album_list result={api_data.get('result')!r}")
        return api_data

    def add(self, title: str, rtype: Literal[2, 3], cover: str, intro: str, status: Literal[1, 2]):
        """新建合辑并返回合辑 ID。"""
        form = {
            "title": title,
            "resourceType": rtype,
            "coverImage": cover,
            "intro": intro,
            "status": status,
        }
        api_req = self.acer._request("POST", AcSource.apis["my_album_add"], data=form)
        api_data = api_req.json()
        if api_data.get("result") != 0:
            raise WabbyWabbo(f"my_album_add result={api_data.get('result')!r}")
        return api_data.get("arubamuId")

    def remove(self, album_id: str | int):
        """删除指定合辑，成功返回 True。"""
        api_req = self.acer._request("POST", AcSource.apis["my_album_del"], data={"arubamuId": album_id})
        api_data = api_req.json()
        return api_data.get("result") == 0

    def update(self, album_id: str | int, title: str, rtype: Literal[2, 3],
               cover: str, intro: str, status: Literal[1, 2]):
        """更新合辑信息，成功返回 True。"""
        form = {
            "arubamuId": album_id,
            "title": title,
            "resourceType": rtype,
            "coverImage": cover,
            "intro": intro,
            "status": status,
        }
        api_req = self.acer._request("POST", AcSource.apis["my_album_update"], data=form)
        api_data = api_req.json()
        return api_data.get("result") == 0

    def get_contents(self, album_id: str | int, page: int = 1, size: int = 10):
        """分页获取合辑内容列表。"""
        param = {"arubamuId": album_id, "page": page, "size": size}
        api_req = self.acer._request("GET", AcSource.apis["my_album_contents"], params=param)
        api_data = api_req.json()
        if api_data.get("result") != 0:
            raise WabbyWabbo(f"my_album_contents result={api_data.get('result')!r}")
        return api_data

    def contents_add(self, album_id: str | int, rtype: Literal[2, 3], rids: str | list):
        """向合辑添加内容（rids 可为逗号分隔字符串或列表）。"""
        if isinstance(rids, str):
            rids = rids.split(',')
        rlist = [{"resourceId": x, "resourceType": rtype} for x in rids]
        form = {
            "arubamuId": album_id,
            "resourceListStr": json.dumps(rlist, separators=(',', ':'))
        }
        api_req = self.acer._request("POST", AcSource.apis["my_album_content_add"], data=form)
        api_data = api_req.json()
        return api_data.get("result") == 0

    def contents_del(self, album_id: str | int, rids: str | list):
        """从合辑移除内容（rids 可为逗号分隔字符串或列表）。"""
        if isinstance(rids, str):
            rids = rids.split(',')
        form = {
            "arubamuId": album_id,
            "arubamuContentIdList": rids
        }
        api_req = self.acer._request("POST", AcSource.apis["my_album_content_del"], data=form)
        api_data = api_req.json()
        return api_data.get("result") == 0


class MyContribute:
    """创作中心：我的投稿、数据中心与直播推流配置。"""

    def __init__(self, acer):
        self.acer = acer

    @property
    def referer(self):
        """创作中心地址。"""
        return f"{AcSource.routes['up_index']}"

    def _get_my_posted(self,
                       rtype: int,
                       page: int = 1,
                       status: str = 'all',
                       sortby: str = 'recently',
                       keyword: str | None = None):
        """按资源类型分页获取我的投稿列表（内部实现）。"""
        # 我的文章
        status_list = {
            'all': 0,  # 全部
            'passed': 1,  # 已通过
            'posting': 2,  # 发布中
            'returned': 3,  # 已退回
        }
        sort_list = {
            'viwed': 1,  # 最多阅读
            'banana': 2,  # 最多香蕉
            'recently': 3,  # 最新发布
        }
        form_data = {
            "pcursor": 0 if (page - 1) < 0 else (page - 1),
            "resourceType": rtype,  # 2 视频 3 文章
            "authorId": self.acer.uid,
            "sortType": sort_list.get(sortby, 3),
            "status": status_list.get(status, 0),
            "keyword": keyword,
        }
        api_req = self.acer._request("POST", AcSource.apis['member_posted'], data=form_data)
        api_data = api_req.json()
        if api_data.get('result') == 0:
            return api_data.get('feed', [])
        return None

    def my_articles(self, page: int = 1, status: str = 'all', sortby: str = 'recently', keyword: str | None = None):
        """获取我发布的文章列表。"""
        return self._get_my_posted(3, page, status, sortby, keyword)

    def my_videos(self, page: int = 1, status: str = 'all', sortby: str = 'recently', keyword: str | None = None):
        """获取我发布的视频列表。"""
        return self._get_my_posted(2, page, status, sortby, keyword)

    def data_center(self, days: int = 1):
        """获取创作数据中心概览数据。"""
        api_req = self.acer._request("POST", AcSource.apis['dataCenter_overview'], data={'days': 1 if days < 1 else days})
        api_data = api_req.json()
        if api_data.get('result') == 0:
            return api_data
        return None

    def data_center_detail(self, rtype: str, days: int = 1, sortby: str = 'viewCount'):
        """获取数据中心明细数据（rtype 支持 video/article/live）。"""
        rtypes = {'video': 2, 'article': 3, 'live': None}
        if rtype not in rtypes:
            raise ValueError(f"rtype must be one of {tuple(rtypes)!r}, got {rtype!r}")
        sort_list = {
            "viewCount": "阅读量",
            "commentCount": "评论量",
            "stowCount": "收藏量",
            "shareCount": "分享量",
            "bananaCount": "投蕉量"
        }
        if sortby not in sort_list:
            raise ValueError(f"sortby must be one of {tuple(sort_list)!r}, got {sortby!r}")
        form_data = {'days': 1 if days < 1 else days}
        if rtype == 'live':
            api_req = self.acer._request("POST", AcSource.apis['dataCenter_live'], data=form_data)
        else:
            form_data.update({"resourceType": rtypes.get(rtype), "orderBy": sortby})
            api_req = self.acer._request("POST", AcSource.apis['dataCenter_content'], data=form_data)
        api_data = api_req.json()
        if api_data.get('result') == 0:
            return api_data
        return None

    def get_live_config(self):
        """获取直播 OBS 推流配置。"""
        param = {
            "kpn": "ACFUN_APP",
            "kpf": "PC_WEB",
            "userId": self.acer.uid,
            "subBiz": "mainApp"
        }
        param = self.acer.update_token(param)
        api_req = self.acer._request("POST", AcSource.apis['live_obs_config'], params=param,
                                        headers={'referer': f"{AcSource.routes['member_index']}"})
        return api_req.json()

    def post_article(self):
        """发文章接口占位（尚未实现）。"""
        # 发文章
        pass

    def post_video(self):
        """发视频接口占位（尚未实现）。"""
        # 发视频
        pass


class MyDanmaku:
    """弹幕管理：高级弹幕设置、屏蔽词与弹幕列表/保护/删除。"""

    def __init__(self, acer):
        self.acer = acer

    @property
    def referer(self):
        """弹幕管理页地址。"""
        return f"{AcSource.routes['danmaku_manage']}"

    def advance_config(self):
        """获取高级弹幕设置。"""
        api_req = self.acer._request("POST", AcSource.apis['danmaku_config'], headers=_DANMAKU_MANAGE_HEADERS)
        api_data = api_req.json()
        if api_data.get("result") != 0:
            raise WabbyWabbo(f"danmaku_config result={api_data.get('result')!r}")
        return api_data

    def advance_setup(self, n: Literal['1', '2', '3', '4', 1, 2, 3, 4]):
        """
        https://member.acfun.cn/inter-active/danmaku-setting
        1 任何人
        2 仅限粉丝
        3 仅限互相关注
        4 关闭高级弹幕
        """
        api_req = self.acer._request("POST", AcSource.apis['danmaku_setup'], data={"availableType": str(n)},
                                        headers=_DANMAKU_MANAGE_HEADERS)
        api_data = api_req.json()
        return api_data.get("result") == 0

    def forbidden_words(self):
        """获取弹幕屏蔽词列表。"""
        api_req = self.acer._request("POST", AcSource.apis['ban_danmaku'], headers=_DANMAKU_MANAGE_HEADERS)
        api_data = api_req.json()
        if api_data.get("result") != 0:
            raise WabbyWabbo(f"ban_danmaku result={api_data.get('result')!r}")
        return api_data.get("data")

    def forbidden_add(self, words: str):
        """添加弹幕屏蔽词，成功返回 True。"""
        api_req = self.acer._request("POST", AcSource.apis['ban_danmaku_add'], data={"forbiddenWords": words},
                                        headers=_DANMAKU_MANAGE_HEADERS)
        api_data = api_req.json()
        return api_data.get("result") == 0

    def forbidden_del(self, words: str):
        """删除弹幕屏蔽词，成功返回 True。"""
        api_req = self.acer._request("POST", AcSource.apis['ban_danmaku_del'], data={"forbiddenWords": words},
                                        headers=_DANMAKU_MANAGE_HEADERS)
        api_data = api_req.json()
        return api_data.get("result") == 0

    def advance_list(self,
                     page: int = 1,
                     ac_num: int | str | None = None,
                     vid: int | str | None = None,
                     search: str | None = None):
        """搜索高级弹幕列表。"""
        form = {
            "dougaId": ac_num or "",
            "videoId": vid or "",
            "danmakuText": search or "",
            "page": page,
        }
        api_req = self.acer._request("POST", AcSource.apis['search_danmaku_adv'], data=form,
                                        headers=_DANMAKU_MANAGE_HEADERS)
        api_data = api_req.json()
        if api_data.get("result") != 0:
            raise WabbyWabbo(f"search_danmaku_adv result={api_data.get('result')!r}")
        return api_data

    def danmaku_list(self,
                     page: int = 1,
                     ac_num: int | str | None = None,
                     vid: int | str | None = None,
                     search: str | None = None):
        """搜索普通弹幕列表。"""
        form = {
            "dougaId": ac_num or "",
            "videoId": vid or "",
            "danmakuText": search or "",
            "page": page,
        }
        api_req = self.acer._request("POST", AcSource.apis['search_danmaku'], data=form,
                                        headers=_DANMAKU_MANAGE_HEADERS)
        api_data = api_req.json()
        if api_data.get("result") != 0:
            raise WabbyWabbo(f"search_danmaku result={api_data.get('result')!r}")
        return api_data

    def danmaku_protect(self, ac_num: int | str, danmaku_id: int | str, on_off: bool = True):
        """设置或取消指定弹幕的保护状态（rank 9/5）。仅 UP 主自有视频可调整弹幕级别，无权限时服务端返回 128014。"""
        form = {
            "videoResourceType": "douga",
            "videoResourceId": ac_num,
            "danmakuId": danmaku_id,
            "rank": 9 if on_off is True else 5,
        }
        api_req = self.acer._request("POST", AcSource.apis['protect_danmaku'], data=form,
                                        headers=_DANMAKU_MANAGE_HEADERS)
        api_data = api_req.json()
        if api_data.get("result") == 0:
            return api_data
        err = api_data.get("errMsg") if isinstance(api_data.get("errMsg"), dict) else {}
        raise WabbyWabbo(
            f"protect_danmaku result={api_data.get('result', err.get('result'))!r}: {err.get('error_msg', '')}"
        )

    def danmaku_del(self, danmaku_ids: int | str):
        """删除指定弹幕。"""
        form = {"danmakuIdList": str(danmaku_ids)}
        api_req = self.acer._request("POST", AcSource.apis['delete_danmaku'], data=form,
                                        headers=_DANMAKU_MANAGE_HEADERS)
        api_data = api_req.json()
        if api_data.get("result") == 0:
            return api_data
        err = api_data.get("errMsg") if isinstance(api_data.get("errMsg"), dict) else {}
        raise WabbyWabbo(
            f"delete_danmaku result={api_data.get('result', err.get('result'))!r}: {err.get('error_msg', '')}"
        )


class BananaMall:
    """香蕉商城：商品列表、我的道具与上架状态。"""

    def __init__(self, acer):
        self.acer = acer

    @property
    def referer(self):
        """香蕉商城页地址。"""
        return f"{AcSource.routes['member_mall']}"

    def shop_list(self, page: int = 1, size: int = 30, stype: Literal[1, 2, 3] = 1, asc: bool = False):
        """分页获取商城商品列表。"""
        form = {"pageNo": page, "pageSize": size, "sortType": stype, "asc": asc}
        api_req = self.acer._request("POST", AcSource.apis['shop_list'], data=form)
        api_data = api_req.json()
        if api_data.get("result") != 0:
            raise WabbyWabbo(f"shop_list result={api_data.get('result')!r}")
        return api_data

    def my_items(self, page: int = 1, size: int = 30):
        """获取我的道具列表。"""
        param = {"page": page, "count": size}
        api_req = self.acer._request("GET", AcSource.apis['shop_user_item'], params=param)
        api_data = api_req.json()
        if api_data.get("result") != 0:
            raise WabbyWabbo(f"shop_user_item result={api_data.get('result')!r}")
        return api_data

    def set_item(self, pid: int, on_off: bool = True):
        """上架或下架我的道具，成功返回 True。"""
        form = {"productId": pid}
        on_off = "use" if on_off is True else "unuse"
        api_req = self.acer._request("POST", AcSource.apis[f"shop_user_item_{on_off}"], data=form)
        api_data = api_req.json()
        return api_data.get("result") == 0

    def my_orders(self):
        """查询我的订单（接口未知，调用会抛出 PermissionError）。"""
        # https://www.acfun.cn/member/mall?tab=orders
        # 缺少足够样本获取翻页接口请求
        raise PermissionError("接口未知：缺少足够样本获取翻页接口请求")
