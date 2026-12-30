# coding=utf-8
"""AcFun 页面与资源入口：AcFun 按 URL 路由到各资源类，并重新导出常用页面类。"""
import asyncio
import logging
import re
from urllib import parse
from ..source import AcSource
from .index import AcIndex
from .channel import AcChannel
from .rank import AcRank
from .search import AcSearch
from .member import AcUp
from .article import AcArticle, AcWen
from .bangumi import AcBangumi, AcBangumiList
from .video import AcVideo
from .album import AcAlbum
from .moment import AcMoment, MyMoment as MyMoment
from .live import AcLive, AcLiveUp
from .doodle import AcDoodle
from .comment import AcComment
from .danmaku import AcDanmaku
from .message import MyMessage as MyMessage
from .acer import (MyFansClub as MyFansClub, MyFollow as MyFollow, MyFavourite as MyFavourite,
                   MyAlbum as MyAlbum, MyContribute as MyContribute, MyDanmaku as MyDanmaku,
                   BananaMall as BananaMall)
from .extra import AcLink, AcImage, AcHelp, AcInfo, AcAcademy, AcReport, AcDownload, AcLab, AcScreeningRoom
from .utils import B64s as B64s, match1 as match1, get_page_pagelets as get_page_pagelets
from ..constants import routes_type_map, resource_type_map

__author__ = 'dolacmeo'


class AcFun:
    """页面与资源工厂入口，挂载在 Acer.acfun 上；可按 URL 或资源类型创建各页面对象，并提供 AcInfo/AcReport/AcAcademy/AcHelp/AcLab 等常量入口。"""
    channel_data = AcSource.channel_data
    AcInfo = AcInfo
    AcReport = AcReport
    AcAcademy = AcAcademy
    AcHelp = AcHelp
    AcLab = AcLab

    def __init__(self, acer):
        self.acer = acer
        self._nav_data: dict | None = None
        self._cdn_domain: list | None = None

    @property
    def cdn_domain(self) -> list | None:
        """获取并缓存 AcFun CDN 域名列表。"""
        if self._cdn_domain is None:
            self._cdn_domain = self.acer._request("POST", AcSource.apis['cdn_domain'], headers={
                "referer": AcSource.routes['index']}).json().get('domain') or []
        return self._cdn_domain

    @cdn_domain.setter
    def cdn_domain(self, value):
        """设置缓存的 CDN 域名列表。"""
        self._cdn_domain = value

    @property
    def nav_data(self) -> dict:
        """获取并缓存导航分区数据（键为分区 cid）。"""
        if self._nav_data is None:
            self._get_nav()
        return self._nav_data

    @nav_data.setter
    def nav_data(self, value):
        """设置缓存的导航分区数据。"""
        self._nav_data = value

    def _get_nav(self):
        data = self.acer._request("GET", AcSource.apis['nav']).json().get("data", [])
        nav_data = self._nav_data if self._nav_data is not None else {}
        for i in data:
            if i['cid'] != 0:
                nav_data.update({str(i['cid']): {x: i[x] for x in i if x != 'children'}})
            for j in i.get('children', []):
                if j['cid'] != 0:
                    nav_data.update({str(j['cid']): {y: j[y] for y in j if y != 'children'}})
        self._nav_data = nav_data

    @property
    def referer(self) -> str:
        """主站首页地址。"""
        return f"{AcSource.routes['index']}"

    def search_user(self, keyword: str, page: int = 1, obj: bool = False) -> dict:
        """按关键词搜索用户；obj=True 时返回 AcUp 对象列表。"""
        api_req = self.acer._request("GET", AcSource.apis['search_user'], params={'keyword': keyword, "pCursor": page})
        api_data = api_req.json()
        if obj is False:
            return api_data
        objs = list()
        for x in api_data.get("userList", []):
            objs.append(self.AcUp(x['id']))
        api_data["userList"] = objs
        return api_data

    def username_check(self, name: str) -> bool:
        """检查用户名是否可用，可用返回 True。"""
        api_req = self.acer._request("POST", AcSource.apis['check_username'], data={'name': name})
        api_data = api_req.json()
        if api_data.get('result') == 0:
            return True
        logging.warning("username_check failed: %s", api_data.get('error_msg'))
        return False

    def AcIndex(self) -> object:
        """创建主站首页对象 AcIndex。"""
        return AcIndex(self.acer)

    def AcChannel(self, cid) -> object:
        """创建指定分区 cid 的栏目对象 AcChannel。"""
        return AcChannel(self.acer, cid)

    def AcBangumiList(self) -> object:
        """创建番剧列表对象 AcBangumiList。"""
        return AcBangumiList(self.acer)

    def AcWen(self,
              realm_ids: list | None = None,
              sort_type: str = "createTime",
              time_range: str = "all",
              only_original: bool = False,
              limit: int = 10) -> object:
        """创建文章流对象 AcWen，可按领域、排序方式与时间范围筛选。"""
        return AcWen(self.acer, realm_ids, sort_type, time_range, only_original, limit)

    def AcRank(self,
               cid: int | None = None,
               sub_cid: int | None = None,
               limit: int = 50,
               date_range: str | None = None) -> object:
        """创建排行榜对象 AcRank。"""
        return AcRank(self.acer, cid, sub_cid, limit, date_range)

    def AcSearch(self, keyword: str | None = None, s_type: str | None = None) -> object:
        """创建搜索对象 AcSearch。"""
        return AcSearch(self.acer, keyword, s_type)

    def AcUp(self, uid) -> object:
        """创建 UP 主对象 AcUp。"""
        return AcUp(self.acer, uid)

    def AcLiveUp(self, uid, data=None) -> object:
        """创建直播间对象 AcLiveUp。"""
        return AcLiveUp(self.acer, uid, data)

    def AcIM(self, **kwargs) -> object:
        """创建私信 WebSocket 客户端 AcIM（需登录）。"""
        from ..exceptions import NotInCar
        from ..ws._adapters import AcerCredentialAdapter, AcerImageUploader
        from ..ws.im import AcIM
        if not self.acer.is_logined:
            raise NotInCar("先登录啊！")
        kwargs.pop('acer', None)
        kwargs.setdefault('auth_provider', AcerCredentialAdapter(self.acer, stable_did=True))
        kwargs.setdefault('image_uploader', AcerImageUploader(self.acer))
        client = AcIM(self.acer, **kwargs)
        register = getattr(self.acer, '_register_ws_session', None)
        if callable(register):
            register(client)
        return client

    def AcArticle(self, ac_num, data=None) -> object:
        """创建文章对象 AcArticle。"""
        return AcArticle(self.acer, ac_num, data)

    def AcVideo(self, ac_num, data=None) -> object:
        """创建视频对象 AcVideo。"""
        return AcVideo(self.acer, ac_num, data)

    def AcBangumi(self, aa_num, data=None) -> object:
        """创建番剧对象 AcBangumi。"""
        return AcBangumi(self.acer, aa_num, data)

    def AcAlbum(self, ac_num, data=None) -> object:
        """创建合辑对象 AcAlbum。"""
        return AcAlbum(self.acer, ac_num, data)

    def AcLive(self) -> object:
        """创建直播首页对象 AcLive。"""
        return AcLive(self.acer)

    def AcDoodle(self, doodle_id: str) -> object:
        """创建涂鸦页面对象 AcDoodle。"""
        return AcDoodle(self.acer, doodle_id)

    def AcMoment(self, am_num, data=None) -> object:
        """创建动态对象 AcMoment。"""
        return AcMoment(self.acer, am_num, data)

    def AcDownload(self) -> object:
        """创建下载页对象 AcDownload。"""
        return AcDownload(self.acer)

    def AcScreeningRoom(self) -> object:
        """创建放映室对象 AcScreeningRoom。"""
        return AcScreeningRoom(self.acer)

    def AcComment(self, rtype: int, rid: int, main=None) -> object:
        """创建评论对象 AcComment；main 可传入已加载的主资源对象以避免重复请求。"""
        return AcComment(self.acer, rtype, rid, main)

    def AcDanmaku(self, video_id: int, parent) -> object:
        """创建弹幕对象 AcDanmaku。"""
        return AcDanmaku(self.acer, video_id, parent)

    def AcImage(self, src, url=None, name=None) -> object:
        """创建图片对象 AcImage（src 图片地址，url 跳转链接，name 名称）。"""
        return AcImage(self.acer, src, url, name)

    def AcLink(self, url, title=None) -> object:
        """创建链接对象 AcLink（url 链接地址，title 标题）。"""
        return AcLink(self.acer, url, title)

    def resource(self, rtype: int, rid: int) -> object:
        """按 resource_type 编号与资源 ID 创建对应资源对象。"""
        if str(rtype) not in resource_type_map:
            raise ValueError(f"不支持的 resource type: {rtype!r}")
        name = resource_type_map[str(rtype)]
        if name == "AcComment":
            raise ValueError("评论对象需要资源类型与资源 ID，请使用 AcComment(rtype, rid)")
        return getattr(self, name)(rid)

    def get(self, url_str: str, title=None) -> object | None:
        """根据 URL 识别类型并返回对应页面或资源对象，无法识别返回 None。"""
        # 统一换成HTTPS协议
        if url_str.startswith("http://"):
            url_str = url_str.replace("http://", "https://", 1)
        # 主站首页
        if url_str in [AcSource.routes['index'], AcSource.routes['index'] + "/"]:
            return self.AcIndex()
        # 直播首页
        if url_str in [AcSource.routes['live_index'], AcSource.routes['live_index'] + "/"]:
            return self.AcLive()
        # 栏目页面
        channel_rex = re.compile(rf"^{re.escape(AcSource.routes['index'])}/v/list(\d+)/index.htm").findall(url_str)
        if channel_rex:
            return self.AcChannel(channel_rex[0])
        # 搜索页面
        if url_str.startswith(AcSource.routes['search']):
            q = parse.parse_qs(parse.urlsplit(url_str).query)
            keyword = q.get('keyword', [None])[0]
            if keyword:
                s_type = q.get('type', [None])[0]
                return self.AcSearch(keyword, s_type if s_type in AcSearch.search_types else None)
        # 排行、番剧
        for link_name in ['rank', 'bangumi_list']:
            route = AcSource.routes[link_name]
            matched = url_str.startswith(route)
            if link_name == 'rank' and not matched:
                bare = route.rstrip('/')
                matched = url_str == bare or url_str.startswith(bare + '?')
            if matched:
                ends = url_str[len(route):]
                if link_name == 'bangumi_list':
                    return self.AcBangumiList()
                elif link_name == 'rank':
                    q = parse.parse_qs(parse.urlsplit(url_str).query)
                    kw = {
                        'cid': None if q.get('pcid', ["-1"])[0] == "-1" else int(q['pcid'][0]),
                        'sub_cid': None if q.get('cid', ["-1"])[0] == "-1" else int(q['cid'][0]),
                        'date_range': q.get("range", ['DAY'])[0],
                    }
                    return self.AcRank(**kw)
                return getattr(self, f"Ac{link_name.capitalize()}")(ends)
        # 移动端分享链接
        parsed = parse.urlsplit(url_str)
        if parsed.netloc == AcSource.domains['mobile']:
            if parsed.path.rstrip('/') == '/v':
                ac = parse.parse_qs(parsed.query).get('ac')
                if ac:
                    return self.AcVideo(ac[0].split('_', 1)[0])
            if parsed.path.startswith('/live/detail/'):
                uid = parsed.path[len('/live/detail/'):].strip('/')
                if uid:
                    return self.AcLiveUp(uid)
        # 内容页面
        for link_name in routes_type_map.keys():
            if url_str.startswith(AcSource.routes[link_name]):
                ends = url_str[len(AcSource.routes[link_name]):]
                ends = re.split(r'[?#]', ends, maxsplit=1)[0].strip('/')
                if link_name in ('video', 'bangumi') and '_' in ends:
                    ends = ends.split('_', 1)[0]
                return getattr(self, routes_type_map[link_name])(ends)
        # 涂鸦短链接
        if "//hd.acfun.cn/s/" in url_str:
            req3xx = self.acer._request("GET", url_str, follow_redirects=False)
            req_redirect = parse.urlsplit(req3xx.headers.get("Location", ""))
            w_link = parse.parse_qs(req_redirect.query).get("wLink", [])
            if len(w_link):
                return self.get(w_link[0])
        # 图片、链接
        if url_str.startswith('http') and parse.urlsplit(url_str).netloc.endswith('acfun.cn'):
            if parse.urlsplit(url_str).netloc in (self.cdn_domain or []):
                return AcImage(self.acer, url_str)
            return AcLink(self.acer, url_str, title)
        # 不知道是啥
        return None

    async def get_async(self, url_str: str, title=None) -> object | None:
        """在线程池中执行 get，返回对应页面或资源对象。"""
        return await asyncio.to_thread(self.get, url_str, title)
