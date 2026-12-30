# coding=utf-8
"""异步客户端 AsyncAcer：基于 httpx.AsyncClient 的异步页面、评论与弹幕获取。"""
import asyncio
from urllib import parse

import httpx
from bs4 import BeautifulSoup as Bs

from .base import Acer
from .exceptions import AcExploded, WabbyWabbo
from .page import AcAlbum, AcArticle, AcBangumi, AcComment, AcDanmaku, AcMoment, AcVideo
from .page.utils import AcDetail, get_page_pagelets
from .source import AcSource

__author__ = 'dolacmeo'

_DETAIL_ROUTES = {
    "video": AcVideo,
    "article": AcArticle,
    "album": AcAlbum,
    "bangumi": AcBangumi,
    "moment": AcMoment,
}

_COMMENT_ROUTES = {
    "1": "bangumi",
    "2": "video",
    "3": "article",
    "10": "moment",
}


class AsyncAcer:
    """AcFun 异步客户端（访客会话）。

    支持 async with 上下文，异步抓取详情页并提供评论与弹幕获取接口。
    """
    def __init__(self, /, *, timeout=10, follow_redirects=True, proxy=None,
                 trust_env=True, transport=None, sync_acer=None, **kwargs):
        self.config = dict(kwargs)
        self.config.update({
            "timeout": timeout,
            "follow_redirects": follow_redirects,
            "proxy": proxy,
            "trust_env": trust_env,
        })
        self.client = httpx.AsyncClient(
            headers=kwargs.get('header', AcSource.header),
            timeout=timeout,
            follow_redirects=follow_redirects,
            proxy=proxy,
            trust_env=trust_env,
            transport=transport,
        )
        self.did = None
        self.tokens = {}
        self.is_logined = False
        self._inited = False
        self._transport = transport
        self._sync = sync_acer

    async def _ensure_init(self):
        if self._inited:
            return
        r = await self.client.get(AcSource.routes['app'])
        if r.status_code != 200:
            raise AcExploded(
                f"app 页请求失败 HTTP {r.status_code}: {AcSource.routes['app']!r}",
                url=AcSource.routes['app'], status_code=r.status_code
            )
        self.did = r.cookies.get('_did')
        resp = await self.client.post(AcSource.apis['token_visitor'], data={"sid": "acfun.api.visitor"})
        if resp.status_code != 200:
            raise AcExploded(
                f"visitor token API请求失败 HTTP {resp.status_code}",
                url=AcSource.apis['token_visitor'], status_code=resp.status_code
            )
        try:
            data = resp.json()
        except ValueError as exc:
            raise WabbyWabbo("visitor token API响应格式错误") from exc
        if data.get("result") != 0:
            raise WabbyWabbo(f"visitor token API result={data.get('result')!r}")
        self.tokens = {
            "userId": data.get("userId", ""),
            "ssecurity": data.get("acSecurity", ""),
            "visitor_st": data.get("acfun.api.visitor_st", ""),
        }
        self._inited = True

    def _build_sync_acer(self) -> Acer:
        if self._sync is None:
            sync_transport = self._transport if callable(getattr(self._transport, 'handle_request', None)) else None
            client = httpx.Client(
                headers=self.client.headers,
                timeout=self.config.get("timeout", 10),
                follow_redirects=self.config.get("follow_redirects", True),
                proxy=self.config.get("proxy"),
                trust_env=self.config.get("trust_env", True),
                transport=sync_transport,
            )
            client.cookies.update(self.client.cookies)
            self._sync = Acer._from_parts(client, did=self.did, tokens=self.tokens, config=self.config)
        else:
            if self.did is not None:
                self._sync.did = self.did
            if self.tokens:
                self._sync.tokens = dict(self.tokens)
            self._sync.client.cookies.update(self.client.cookies)
        return self._sync

    async def _sync_acer(self):
        return self._build_sync_acer()

    @property
    def acfun(self):
        """返回基于同步 Acer 的 AcFun 入口（惰性构建）。"""
        return self._build_sync_acer().acfun

    @property
    def app(self):
        """返回基于同步 Acer 的 App 接口入口（惰性构建，方法为同步调用）。"""
        return self._build_sync_acer().app

    async def get(self, url_str, title=None):
        """异步解析 AcFun URL：详情页直接异步抓取，其余转交同步 Acer.get。"""
        await self._ensure_init()
        if url_str.startswith("http://"):
            url_str = url_str.replace("http://", "https://", 1)
        parsed = parse.urlsplit(url_str)
        if parsed.netloc == AcSource.domains['mobile'] and parsed.path.rstrip('/') == '/v':
            ac = parse.parse_qs(parsed.query).get('ac')
            if ac:
                url_str = f"{AcSource.routes['video']}{ac[0].split('_', 1)[0]}"
        for route_name, cls in _DETAIL_ROUTES.items():
            route = AcSource.routes[route_name]
            if not url_str.startswith(route):
                continue
            sync_acer = await self._sync_acer()
            resp = await self.client.get(url_str)
            if resp.status_code // 100 != 2:
                return await asyncio.to_thread(sync_acer.get, url_str, title)
            rid = url_str[len(route):].split('?')[0].split('#')[0].split('_')[0].strip('/')
            raw = AcDetail.parse_page_text(cls.__name__, resp.text)
            obj = cls(sync_acer, rid, raw)
            obj.page_text = resp.text
            obj.page_obj = Bs(resp.text, 'lxml')
            obj.pagelets = get_page_pagelets(obj.page_obj)
            await asyncio.to_thread(obj.loading_more)
            return obj
        sync_acer = await self._sync_acer()
        return await asyncio.to_thread(sync_acer.get, url_str, title)

    async def video(self, ac_num):
        """按 ac 号获取 AcVideo 对象。"""
        return await self.get(f"{AcSource.routes['video']}{ac_num}")

    async def comment(self, rtype, rid):
        """获取指定资源类型的评论对象 AcComment。"""
        await self._ensure_init()
        route_name = _COMMENT_ROUTES.get(str(rtype))
        if route_name is None:
            raise ValueError(f"不支持的 resource type: {rtype!r}")
        main = await self.get(f"{AcSource.routes[route_name]}{rid}")
        sync_acer = await self._sync_acer()
        return AcComment(sync_acer, rtype, rid, main=main)

    async def danmaku(self, video_id, parent):
        """分页拉取视频的全部弹幕并返回 AcDanmaku。"""
        await self._ensure_init()
        all_data = []
        pcursor = 1
        while True:
            params = {
                "resourceId": str(video_id),
                "resourceType": "9",
                "enableAdvanced": True,
                "pcursor": str(pcursor),
                "count": "200",
                "sortType": "2",
                "asc": True,
            }
            resp = await self.client.get(AcSource.apis['danmaku'], params=params)
            if resp.status_code != 200:
                raise AcExploded(
                    f"danmaku API请求失败 HTTP {resp.status_code}",
                    url=AcSource.apis['danmaku'], status_code=resp.status_code
                )
            try:
                data = resp.json()
            except ValueError as exc:
                raise WabbyWabbo("danmaku API响应格式错误") from exc
            if data.get("result") == 11:
                resp = await self.client.get(AcSource.apis['danmaku_lab'], params=params)
                if resp.status_code != 200:
                    raise AcExploded(
                        f"danmaku_lab API请求失败 HTTP {resp.status_code}",
                        url=AcSource.apis['danmaku_lab'], status_code=resp.status_code
                    )
                try:
                    data = resp.json()
                except ValueError as exc:
                    raise WabbyWabbo("danmaku_lab API响应格式错误") from exc
            danmakus = data.get('danmakus') or []
            try:
                total_count = int(data.get('totalCount', 0) or 0)
            except (TypeError, ValueError):
                total_count = 0
            all_data.extend(danmakus)
            if not danmakus or len(all_data) >= total_count:
                break
            pcursor += 1
        sync_acer = await self._sync_acer()
        return AcDanmaku(sync_acer, video_id, parent, data=all_data)

    async def close(self):
        """关闭同步代理与异步 HTTP 客户端。"""
        if self._sync is not None:
            self._sync.close()
        await self.client.aclose()

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        await self.close()
        return False

    async def get_async(self, url_str, title=None):
        """get 的异步别名，返回解析后的页面或资源对象。"""
        return await self.get(url_str, title)
