"""同步客户端 Acer：登录态管理、请求封装与用户互动接口。"""
import os
import asyncio
import json
import logging
import time
import weakref
import httpx
from typing import Literal, Dict, Any, Optional

from .page.acer import MyFansClub, MyFollow, MyFavourite, MyAlbum, MyContribute, MyDanmaku, BananaMall
from .page.message import MyMessage
from .page.moment import MyMoment
from .page import AcFun
from .page.utils import B64s
from .source import AcSource
from .exceptions import need_login, WabbyWabbo, AcExploded


__author__ = 'dolacmeo'


def _resolve_saver_root(config: Dict[str, Any]) -> Optional[str]:
    """解析 saver_path/acsaver_path；两者同时存在且不同则抛 ValueError。"""
    sp = config.get("saver_path")
    ap = config.get("acsaver_path")
    sp = os.fspath(sp) if sp not in (None, "") else None
    ap = os.fspath(ap) if ap not in (None, "") else None
    if sp and ap and os.path.abspath(sp) != os.path.abspath(ap):
        raise ValueError("saver_path 与 acsaver_path 指向不同目录")
    return sp or ap


class Acer:
    """AcFun 同步客户端。

    负责登录/访客会话、Cookie 与 token 管理，并通过 self.acfun 暴露页面与资源入口。
    构造参数支持 timeout、proxy、retries、cookie_dir、auto_signin、loading 与 username/password。
    """
    BASE_PATH: str = os.getcwd()
    client: httpx.Client
    config: Dict[str, Any]

    did: Optional[str]
    data: Dict[str, Any]
    tokens: Dict[str, str]

    is_logined: bool
    message: Optional[MyMessage]
    fansclub: Optional[MyFansClub]
    moment: Optional[MyMoment]
    follow: Optional[MyFollow]
    favourite: Optional[MyFavourite]
    album: Optional[MyAlbum]
    contribute: Optional[MyContribute]
    danmaku: Optional[MyDanmaku]
    bananamall: Optional[BananaMall]

    def __init__(self, /, *, timeout=10, follow_redirects=True, proxy=None,
                 trust_env=True, retries=0, cookie_dir=None, auto_signin=False,
                 interval=None, **kwargs):
        self.config = dict(kwargs)
        self.config.update({
            "timeout": timeout,
            "follow_redirects": follow_redirects,
            "proxy": proxy,
            "trust_env": trust_env,
            "retries": retries,
            "cookie_dir": cookie_dir,
            "auto_signin": auto_signin,
            "interval": interval,
        })
        self.retries = retries
        self.cookie_dir = cookie_dir
        self.auto_signin = auto_signin
        self.interval = interval
        self._ws_sessions = weakref.WeakSet()
        self.client = self._build_client()
        self.did = None
        self.data = {}
        self.tokens = {}
        self.is_logined = False
        self.message = None
        self.fansclub = None
        self.moment = None
        self.follow = None
        self.favourite = None
        self.album = None
        self.contribute = None
        self.danmaku = None
        self.bananamall = None
        self._saver = None
        _resolve_saver_root(self.config)
        if "loading" in kwargs:
            self.loading(kwargs['loading'])
        elif "username" in kwargs and "password" in kwargs:
            self.login(kwargs['username'], kwargs['password'])
        else:
            self._get_personal()
        self.acfun = AcFun(self)

    @classmethod
    def _from_parts(cls, client, *, did=None, tokens=None, config=None):
        """用已有 client/did/tokens 构造 Acer，不发任何网络请求。"""
        self = cls.__new__(cls)
        self.config = dict(config or {})
        if "timeout" not in self.config:
            self.config["timeout"] = getattr(client, "timeout", 10)
        if "follow_redirects" not in self.config:
            self.config["follow_redirects"] = getattr(client, "follow_redirects", True)
        if "trust_env" not in self.config:
            self.config["trust_env"] = getattr(client, "_trust_env", True)
        if "header" not in self.config and getattr(client, "headers", None) is not None:
            self.config["header"] = client.headers
        self.retries = self.config.get("retries", 0)
        self.cookie_dir = self.config.get("cookie_dir")
        self.auto_signin = self.config.get("auto_signin", False)
        self.interval = self.config.get("interval")
        self._ws_sessions = weakref.WeakSet()
        self.client = client
        self.did = did
        self.data = {}
        self.tokens = dict(tokens or {})
        self.is_logined = False
        self.message = None
        self.fansclub = None
        self.moment = None
        self.follow = None
        self.favourite = None
        self.album = None
        self.contribute = None
        self.danmaku = None
        self.bananamall = None
        self._saver = None
        _resolve_saver_root(self.config)
        self.acfun = AcFun(self)
        return self

    def _build_client(self) -> httpx.Client:
        headers = self.config.get("header", AcSource.header)
        if isinstance(headers, dict):
            headers = headers.copy()
        kwargs = dict(
            headers=headers,
            timeout=self.config.get("timeout", 10),
            follow_redirects=self.config.get("follow_redirects", True),
            proxy=self.config.get("proxy", None),
        )
        trust_env = self.config.get("trust_env", True)
        try:
            return httpx.Client(trust_env=trust_env, **kwargs)
        except httpx.InvalidURL:
            if not trust_env:
                raise
            # 系统 NO_PROXY 含 httpx 无法解析的条目（如 "[::1]"）时退回不读取环境代理，避免构造客户端直接崩溃
            self.config["trust_env"] = False
            return httpx.Client(trust_env=False, **kwargs)

    @staticmethod
    def _backoff(attempt: int) -> float:
        """第 attempt 次重试的指数退避（0.5s 起，上限 2s）。"""
        return min(0.5 * (attempt + 1), 2.0)

    @staticmethod
    def _retry_wait(resp, attempt: int) -> float:
        """根据响应的 Retry-After（若有）或退避值计算重试等待秒数（上限 10s）。"""
        raw = resp.headers.get("Retry-After") if resp is not None else None
        if raw:
            try:
                wait = float(raw)
                if wait >= 0:
                    return min(wait, 10.0)
            except (TypeError, ValueError):
                pass
        return min(0.5 * (attempt + 1), 2.0)

    def _sleep(self, default: float):
        """按 interval 配置休眠；interval 为 None 时使用 default 秒，0 表示不等待。"""
        interval = getattr(self, "interval", None)
        if interval is None:
            interval = default
        if interval and interval > 0:
            time.sleep(interval)

    @property
    def saver(self):
        """返回保存器（仅配置 saver_path/acsaver_path 时实例化；懒加载）。"""
        if self._saver is None:
            root = _resolve_saver_root(self.config)
            if root:
                from .saver.core import AcSaver
                self._saver = AcSaver(self, root, self.config.get("saver_config"))
        return self._saver

    @property
    def acsaver(self):
        """兼容旧属性：返回与 saver 相同的对象；未配置时返回 None。"""
        return self.saver

    def close(self):
        """关闭底层 httpx 客户端与 saver（serve 线程/LiveJob）。"""
        self._close_ws_sessions()
        saver = self._saver
        self._saver = None
        if saver is not None:
            try:
                saver.close()
            except Exception:
                logging.getLogger(__name__).exception("关闭 saver 失败")
        self.client.close()

    def _register_ws_session(self, session):
        """登记活跃的 WebSocket 会话，供 close()/logout() 统一关闭。"""
        self._ws_sessions.add(session)

    def _close_ws_sessions(self):
        """关闭当前 Acer 创建的全部 WebSocket 会话。"""
        for session in list(self._ws_sessions):
            try:
                session.close()
            except Exception:
                logging.getLogger(__name__).exception("关闭 WebSocket 会话失败")
        self._ws_sessions.clear()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.close()
        return False

    def _request(self, method: str, url: str, **kwargs) -> httpx.Response:
        method = method.upper()
        retries = max(int(self.retries or 0), 0) if method == "GET" else 0
        last_exc: Exception | None = None
        for attempt in range(retries + 1):
            try:
                if method == "GET":
                    resp = self.client.get(url, **kwargs)
                elif method == "POST":
                    resp = self.client.post(url, **kwargs)
                else:
                    resp = self.client.request(method, url, **kwargs)
                if method == "GET" and (resp.status_code >= 500 or resp.status_code == 429) and attempt < retries:
                    time.sleep(self._retry_wait(resp, attempt))
                    continue
                return resp
            except httpx.TimeoutException as e:
                last_exc = e
                if attempt >= retries:
                    break
                time.sleep(self._backoff(attempt))
            except httpx.ConnectError as e:
                last_exc = e
                if attempt >= retries:
                    break
                time.sleep(self._backoff(attempt))
            except httpx.HTTPError as e:
                last_exc = e
                if attempt >= retries:
                    break
                time.sleep(self._backoff(attempt))
        if isinstance(last_exc, httpx.TimeoutException):
            raise AcExploded(f"网络请求超时: {url}", url=url)
        if isinstance(last_exc, httpx.ConnectError):
            raise AcExploded(f"网络连接失败: {url}", url=url)
        raise AcExploded(f"网络请求失败: {url} ({last_exc})", url=url)

    def __repr__(self):
        if self.is_logined:
            return f"Acer(#{self.uid}@{self.username})"
        return "Acer(#UNKNOWN)"

    @property
    def referer(self) -> str:
        """当前用户的个人空间页面地址。"""
        return f"{AcSource.routes['member']}"

    @property
    def uid(self) -> int | str | None:
        """已登录时返回用户 ID，否则返回访客 token 中的 userId。"""
        if self.is_logined:
            return self.data.get('userId')
        return self.tokens.get('userId')

    @property
    def username(self) -> str | None:
        """返回已登录用户的用户名。"""
        return self.data.get('userName')

    def get(self, url_str: str, title=None):
        """解析 AcFun URL 并返回对应页面或资源对象（同 AcFun.get）。"""
        return self.acfun.get(url_str, title)

    async def get_async(self, url_str: str, title=None):
        """在线程池中执行 get，返回对应页面或资源对象。"""
        return await asyncio.to_thread(self.get, url_str, title)

    def _get_personal(self):
        try:
            live_page_req = self._request("GET", AcSource.routes['app'])
            if live_page_req.status_code != 200:
                raise AcExploded(
                    f"app 页请求失败 HTTP {live_page_req.status_code}: {AcSource.routes['app']!r}",
                    url=AcSource.routes['app'], status_code=live_page_req.status_code
                )
            self.did = live_page_req.cookies.get('_did')
            if self.is_logined:
                api_req = self._request("POST", AcSource.apis['token'], data={"sid": "acfun.midground.api"})
                if api_req.status_code != 200:
                    raise AcExploded(f"token API请求失败 HTTP {api_req.status_code}", url=AcSource.apis['token'], status_code=api_req.status_code)
                api_data = api_req.json()
                if api_data.get("result") != 0:
                    raise WabbyWabbo(f"midground token API result={api_data.get('result')!r}")
                self.tokens = {
                    "ssecurity": api_data.get("ssecurity", ''),
                    "api_st": api_data.get("acfun.midground.api_st", ''),
                    "api_at": api_data.get("acfun.midground.api.at", ''),
                }
                info_req = self._request("GET", AcSource.apis['personalInfo'])
                if info_req.status_code != 200:
                    raise AcExploded(f"personalInfo API请求失败 HTTP {info_req.status_code}", url=AcSource.apis['personalInfo'], status_code=info_req.status_code)
                info_data = info_req.json()
                if info_data.get("result") != 0:
                    raise WabbyWabbo(f"personalInfo API result={info_data.get('result')!r}")
                self.data = info_data.get('info') or {}
                self.message = MyMessage(self)
                self.fansclub = MyFansClub(self)
                self.moment = MyMoment(self)
                self.follow = MyFollow(self)
                self.favourite = MyFavourite(self)
                self.album = MyAlbum(self)
                self.contribute = MyContribute(self)
                self.danmaku = MyDanmaku(self)
                self.bananamall = BananaMall(self)
                if self.config.get('auto_signin') is True:
                    self.signin()  # 自动签到
            else:
                api_req = self._request("POST", AcSource.apis['token_visitor'], data={"sid": "acfun.api.visitor"})
                if api_req.status_code != 200:
                    raise AcExploded(f"visitor token API请求失败 HTTP {api_req.status_code}", url=AcSource.apis['token_visitor'], status_code=api_req.status_code)
                api_data = api_req.json()
                if api_data.get("result") != 0:
                    raise WabbyWabbo(f"visitor token API result={api_data.get('result')!r}")
                self.tokens = {
                    "userId": api_data.get("userId", ""),
                    "ssecurity": api_data.get("acSecurity", ''),
                    "visitor_st": api_data.get("acfun.api.visitor_st", ''),
                }
        except json.JSONDecodeError as e:
            logging.error(f"JSON解析错误: {e}")
            raise WabbyWabbo("API响应格式错误") from e

    def update_token(self, data: dict) -> dict:
        """把当前会话的 st 令牌（api_st/visitor_st）写入请求参数 data 并返回。"""
        if self.is_logined:
            key, token_key = 'api_st', "acfun.midground.api_st"
        else:
            key, token_key = 'visitor_st', "acfun.api.visitor_st"
        if key not in self.tokens:
            raise WabbyWabbo(f"tokens 缺少 {key!r} 字段，无法更新 {token_key!r}")
        data.update({token_key: self.tokens[key]})
        return data

    def _cookie_path(self, username) -> str:
        base = self.cookie_dir if self.cookie_dir is not None else os.getcwd()
        return os.path.join(os.fspath(base), f"{username}.cookies")

    def loading(self, username):
        """从 cookie_dir（默认当前目录）读取 <username>.cookies 并恢复登录态。"""
        cookie_path = self._cookie_path(username)
        try:
            with open(cookie_path, 'rb') as f:
                cookie_data = f.read()
        except FileNotFoundError as e:
            raise FileNotFoundError(f"Cookie 文件不存在: {cookie_path}") from e
        try:
            cookie = B64s(cookie_data, len(username)).b64decode()
            cookie_json = json.loads(cookie.decode())
            if not isinstance(cookie_json, dict):
                raise ValueError("cookie 内容不是 JSON 对象")
            self.client.cookies.update(cookie_json)
        except (ValueError, UnicodeDecodeError, json.JSONDecodeError) as e:
            raise WabbyWabbo(f"Cookie 文件格式错误: {cookie_path} ({e})") from e
        self.is_logined = True
        self._get_personal()

    def login(self, username, password, key=None, captcha=None) -> bool:
        """使用账号密码登录；成功后保存编码后的 Cookie 文件（B64s 简单编码，非加密）并加载个人信息，返回是否登录成功。"""
        form_data = {
            "username": username,
            "password": password,
            "key": key or "",
            "captcha": captcha or ""
        }
        api_req = self._request("POST", AcSource.apis['login'], data=form_data)
        result = api_req.json()
        self.is_logined = result.get('result', 1) == 0
        if self.is_logined is True:
            self._get_personal()
            cookie = json.dumps(dict(self.client.cookies.items()), separators=(',', ':'))
            cookie = B64s(cookie.encode(), len(username)).b64encode()
            cookie_path = self._cookie_path(username)
            os.makedirs(os.path.dirname(cookie_path) or '.', exist_ok=True)
            with open(cookie_path, 'wb') as f:
                f.write(cookie)
        return self.is_logined

    def logout(self) -> bool:
        """退出登录并重置客户端会话与个人子模块。"""
        self._close_ws_sessions()
        try:
            self._request("GET", AcSource.apis['logout'])
        except (httpx.HTTPError, AcExploded):
            pass
        finally:
            old_client = self.client
            try:
                new_client = self._build_client()
            except Exception:
                old_client.close()
                self._clear_session_state()
                raise
            old_client.close()
            self.client = new_client
            self._clear_session_state()
        return True

    def _clear_session_state(self):
        """清空登录态与账号子模块，并重建 AcFun 入口。"""
        self.is_logined = False
        self.data = dict()
        self.tokens = dict()
        self.message = None
        self.fansclub = None
        self.moment = None
        self.follow = None
        self.favourite = None
        self.album = None
        self.contribute = None
        self.danmaku = None
        self.bananamall = None
        self.acfun = AcFun(self)

    @need_login
    def acoin(self) -> dict | None:
        """获取当前账号的 AC 币余额数据，失败返回 None。"""
        req = self._request("GET", AcSource.apis['acoinBalance'])
        data = req.json()
        if data.get('result') == 0:
            return data.get('data')
        return None

    @need_login
    def setup_signature(self, text: str) -> bool:
        """修改个人签名，成功返回 True。

        注意：AcFun 服务端不支持把签名清空为空字符串或纯空白——接口会返回 result=0，但实际不会生效。
        如需“清空”签名，可传入不可见字符（例如 '\u3000' 全角空格）；这是平台限制，不是本方法的限制。
        """
        api_req = self._request("POST", AcSource.apis['updateSignature'], data={'signature': text},
                                headers={'referer': 'https://www.acfun.cn/member/setting?tab=info'})
        return api_req.json().get('result') == 0

    @need_login
    def signin(self) -> bool:
        """执行每日签到；已签到直接返回 True。"""
        if self.data.get("signIn") is True:
            return True
        api_req = self._request("GET", AcSource.apis['signIn'])
        api_data = api_req.json()
        return api_data.get('result') == 0

    @need_login
    def throw_banana(self, rtype, rid, count: int) -> bool:
        """给指定资源投蕉（数量限制在 1～5 根），成功返回 True。"""
        api_req = self._request("POST", AcSource.apis['throw_banana'], data={
            "count": min(max(count, 1), 5),
            "resourceId": rid,
            "resourceType": rtype
        }, headers={'referer': AcSource.routes['index']})
        return api_req.json().get('result') == 0

    def _like(self, on_off: bool, otype, oid) -> bool:
        otype = {"1": 18}.get(str(otype), int(otype))  # 番剧
        form_data = {
            "kpn": "ACFUN_APP",
            "kpf": "PC_WEB",
            "subBiz": "mainApp",
            "interactType": 1,
            "objectType": otype,
            "objectId": oid,
            "userId": self.uid,
        }
        form_data = self.update_token(form_data)
        x = "like_add" if on_off is True else "like_delete"
        req = self._request("POST", AcSource.apis[x], data=form_data)
        return req.json().get('result') == 1

    @need_login
    def like_add(self, otype, oid) -> bool:
        """给指定类型与 ID 的资源点赞，成功返回 True。"""
        return self._like(True, otype, oid)

    @need_login
    def like_delete(self, otype, oid) -> bool:
        """取消对指定资源的点赞，成功返回 True。"""
        return self._like(False, otype, oid)

    @need_login
    def history(self, page: int = 1, limit: int = 10, obj: bool = False) -> dict:
        """获取历史记录；obj=True 时把视频/文章条目转换为资源对象。"""
        form_data = {"pageNo": page, "pageSize": limit, "resourceTypes": ''}
        api_req = self._request("POST", AcSource.apis['history'], data=form_data)
        api_data = api_req.json()
        if api_data.get("result") != 0:
            raise WabbyWabbo(f"history API result={api_data.get('result')!r}")
        if obj is False:
            return api_data
        objs = list()
        for x in api_data.get('histories', []):
            rtype, rid = x.get('resourceType'), x.get('resourceId')
            if rtype in range(1, 4):
                objs.append(self.acfun.resource(rtype, rid))
        api_data['histories'] = objs
        return api_data

    @need_login
    def history_del_all(self, rtype: Literal["", "1,2", "3"] = "") -> bool:
        """清空历史记录；rtype 为空清全部，"1,2" 清视频，"3" 清文章。"""
        # 空 全部;1,2 视频;3 文章
        form_data = {"resourceTypes": rtype or ''}
        api_req = self._request("POST", AcSource.apis['history_del_all'], data=form_data)
        api_data = api_req.json()
        return api_data.get('result') == 0
