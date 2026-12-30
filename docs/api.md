# acfunsdk API 参考

> 适用版本：`0.10.0` · 要求 Python >= 3.10（支持至 3.14）。本参考以当前仓库源码为准（签名通过 `inspect.signature` 与源码逐项核对）。

使用示例与场景说明见 [guide.md](guide.md)，开发、测试与发布流程见 [development.md](development.md)。

## 阅读约定

- 签名中的 `self` 已省略；参数默认值、关键字限定符与源码保持一致。
- 标注「需登录」的方法在未登录时抛出 `NotInCar`（由 `need_login` 装饰器检查）。账号模块（`acer.message`、`acer.follow`、`acer.favourite`、`acer.album`、`acer.contribute`、`acer.danmaku`、`acer.bananamall`、`acer.fansclub`、`acer.moment`）仅在登录后初始化，访客状态下为 `None`。
- 标注「`@not_404`」的方法/属性在对象 `is_404=True` 时抛出 `ShuiNi`。
- 多数列表/详情方法有 `obj: bool = False` 参数：`False` 返回原始 `dict`/`list`，`True` 返回封装后的对象（`AcVideo`、`AcUp`、`Comment` 等）。
- 网络请求统一经由 `Acer._request()`：GET 可按 `retries` 重试，网络异常映射为 `AcExploded`；页面/接口解析失败通常抛 `WabbyWabbo`。

## 目录

- [顶层导出](#顶层导出)
- [acfunsdk.base — Acer](#acfunsdkbase--acer)
- [acfunsdk.async_api — AsyncAcer](#acfunsdkasync_api--asyncacer)
- [acfunsdk.page — AcFun 对象工厂](#acfunsdkpage--acfun-对象工厂)
- [acfunsdk.page.utils — AcDetail 与 VideoItem](#acfunsdkpageutils--acdetail-与-videoitem)
- [内容对象](#内容对象)
  - [AcVideo / VideoItem](#acvideo--videoitem)
  - [AcArticle / AcWen](#acarticle--acwen)
  - [AcAlbum](#acalbum)
  - [AcBangumi / AcBangumiList](#acbangumi--acbangumilist)
  - [AcMoment / MyMoment](#acmoment--mymoment)
  - [AcUp](#acup)
- [直播：AcLive / AcLiveUp / LiveItem](#直播aclive--acliveup--liveitem)
- [评论：AcComment / Comment](#评论accomment--comment)
- [弹幕：AcDanmaku / Danmaku](#弹幕acdanmaku--danmaku)
- [首页：AcIndex / AcPagelet](#首页acindex--acpagelet)
- [频道：AcChannel / ChannelBlock / BlockContent](#频道acchannel--channelblock--blockcontent)
- [搜索：AcSearch](#搜索acsearch)
- [排行：AcRank](#排行acrank)
- [涂鸦：AcDoodle](#涂鸦acdoodle)
- [acfunsdk.page.extra — 辅助类](#acfunsdkpageextra--辅助类)
- [acfunsdk.page.message — 消息](#acfunsdkpagemessage--消息)
- [acfunsdk.page.acer — 账号模块](#acfunsdkpageacer--账号模块)
- [App 接口：AcApp（`acer.app`）](#app-接口acappacerapp)
- [acfunsdk.ws — WebSocket](#acfunsdkws--websocket)
- [acfunsdk.exceptions — 异常](#acfunsdkexceptions--异常)

---

## 顶层导出

`acfunsdk/__init__.py` 仅导出两个入口类：

```python
from acfunsdk import Acer, AsyncAcer
```

各页面类可从 `acfunsdk.page` 导入（由 `page/__init__.py` 重导出）：`AcFun`、`AcIndex`、`AcChannel`、`AcRank`、`AcSearch`、`AcUp`、`AcArticle`、`AcWen`、`AcBangumi`、`AcBangumiList`、`AcVideo`、`AcAlbum`、`AcMoment`、`MyMoment`、`AcLive`、`AcLiveUp`、`AcDoodle`、`AcComment`、`AcDanmaku`、`MyMessage`、`MyFansClub`、`MyFollow`、`MyFavourite`、`MyAlbum`、`MyContribute`、`MyDanmaku`、`BananaMall`、`AcLink`、`AcImage`、`AcHelp`、`AcInfo`、`AcAcademy`、`AcReport`、`AcDownload`、`AcLab`、`AcScreeningRoom`、`B64s`、`match1`、`get_page_pagelets`。

---

## acfunsdk.base — Acer

`acfunsdk.base.Acer`（顶层导出为 `acfunsdk.Acer`）。

```python
Acer(*, timeout=10, follow_redirects=True, proxy=None, trust_env=True,
     retries=0, cookie_dir=None, auto_signin=False, interval=None, **kwargs)
```

**构造参数**

| 参数 | 默认值 | 说明 |
| --- | --- | --- |
| `timeout` | `10` | `httpx.Client` 请求超时（秒） |
| `follow_redirects` | `True` | 是否自动跟随重定向 |
| `proxy` | `None` | 代理地址，透传给 `httpx.Client` |
| `trust_env` | `True` | 是否读取环境变量中的代理等配置 |
| `retries` | `0` | GET 重试次数（网络异常/5xx/429 时退避重试；429 支持 `Retry-After`；POST 不重试） |
| `interval` | `None` | 翻页/点赞等操作的等待间隔（秒）；`None` 用各接口默认值，`0` 表示不等待（见 `Acer._sleep` / `page.utils.rate_sleep`） |
| `cookie_dir` | `None` | Cookie 保存/读取目录，`None` 时使用当前工作目录 |
| `auto_signin` | `False` | 登录后是否自动调用 `signin()` |

`**kwargs` 可选：`loading`（Cookie 用户名）、`username` + `password`（直接登录）、`header`（自定义请求头，默认 `AcSource.header`）、`saver_path`（保存目录，懒加载；`acsaver_path` 为兼容别名，两者指向不同目录时抛 `ValueError`）、`saver_config`（`SaverConfig` 或 dict）。同时提供 `loading` 与 `username`/`password` 时优先 `loading`。

构造过程：建立 `httpx.Client` → 若传入 `loading` 则恢复 Cookie，若传入 `username`+`password` 则登录，否则按访客初始化（请求 app 页获取 `did` 并申请访客 token）→ 创建 `self.acfun = AcFun(self)`。构造阶段不导入 saver、不做文件 I/O；首次访问 `acer.saver`（或页面对象 `save_all()`）时才创建保存目录、检测旧布局并懒加载 `AcSaver`。

**实例属性**

| 属性 | 类型 | 说明 |
| --- | --- | --- |
| `client` | `httpx.Client` | 底层 HTTP 客户端；`logout()` 后会重建 |
| `config` | `dict` | 全部配置项（含 `**kwargs`） |
| `retries` / `cookie_dir` / `auto_signin` / `interval` | 同构造参数 | 配置副本 |
| `did` | `str \| None` | 设备标识（来自 app 页 `_did` Cookie） |
| `tokens` | `dict` | 访客：`userId`、`ssecurity`、`visitor_st`；Web 登录：`ssecurity`、`api_st`、`api_at`（并补 `access_token`）；App 登录：`ssecurity`、`api_st`、`access_token`、`api_at`、`userId` |
| `data` | `dict` | Web 登录为用户 `personalInfo`；App 登录为归一化的 `LoginInfo`（含 `userId`、`userName`）；访客为空 `{}` |
| `is_logined` | `bool` | 是否已登录 |
| `login_mode` | `str` | 当前会话模式：`web`、`app` 或 `visitor` |
| `uid` | `int`（property） | 登录时取 `data['userId']`，访客取 `tokens['userId']` |
| `username` | `str \| None`（property） | `data.get('userName')` |
| `referer` | `str`（property） | 固定为 `https://www.acfun.cn/member/` |
| `acfun` | `AcFun` | 页面对象工厂与 URL 路由 |
| `message` | `MyMessage \| None` | 我的消息（登录后创建） |
| `fansclub` | `MyFansClub \| None` | 守护团（登录后创建） |
| `moment` | `MyMoment \| None` | 关注动态（登录后创建） |
| `follow` | `MyFollow \| None` | 我的关注（登录后创建） |
| `favourite` | `MyFavourite \| None` | 我的收藏（登录后创建） |
| `album` | `MyAlbum \| None` | 我的收藏合集（登录后创建） |
| `contribute` | `MyContribute \| None` | 稿件中心（登录后创建） |
| `danmaku` | `MyDanmaku \| None` | 弹幕管理（登录后创建） |
| `bananamall` | `BananaMall \| None` | 香蕉商城（登录后创建） |
| `saver` | `AcSaver \| None`（property） | 配置了 `saver_path`/`acsaver_path` 时懒加载；未配置返回 `None` |
| `acsaver` | `AcSaver \| None`（property） | `saver` 的兼容别名 |
| `BASE_PATH` | `str`（类属性） | 模块导入时的 `os.getcwd()`（历史遗留） |

**方法**

| 方法（签名） | 返回值 | 说明 |
| --- | --- | --- |
| `get(url_str: str, title=None)` | 页面对象 \| `None` | 等价于 `self.acfun.get(url_str, title)`，按 URL 路由 |
| `async get_async(url_str: str, title=None)` | 页面对象 \| `None` | `await asyncio.to_thread(self.get, url_str, title)` |
| `login(username, password, key=None, captcha=None, *, mode: Literal['web', 'app'] = 'web')` | `bool` | 统一账号密码登录入口；`mode='web'` 走 Web 登录并保持旧 Cookie 文件格式，`mode='app'` 走 `/rest/app/login/signin`（自动携带 App 公共 query/headers）并以 v2 结构保存 cookies/tokens/data；成功后设置 `is_logined=True`、`login_mode` 并拉取个人信息/令牌；登录中途失败会回滚登录状态；Web 的 `app` 页或 `personalInfo` 返回 403 时回退到 App 个人资料；单个账号模块初始化失败不阻断登录；`key`/`captcha` 用于验证码流程 |
| `loading(username)` | `None` | 从 `<cookie_dir>/<username>.cookies` 读取 Cookie 并恢复登录态；兼容旧版平铺 Cookie 与 App v2 结构（`mode`/`did`/`cookies`/`cookie_jar`/`tokens`/`data`）；恢复 Cookie 限定 `.acfun.cn`（v2 优先按 `cookie_jar` 恢复原 domain/path），文件不存在抛 `FileNotFoundError`，格式错误或恢复后令牌刷新失败抛 `WabbyWabbo`/`AcExploded` 并回滚到恢复前状态 |
| `logout()` | `bool` | 按当前 `login_mode` 请求退出接口（异常被忽略），关闭旧 client 并重建，清空 `is_logined`、`data`、`tokens`、账号模块并重建 `acfun` |
| `close()` | `None` | 关闭底层 `httpx.Client` |
| `signin()` | `bool` | **需登录**；每日签到；`data.get('signIn') is True` 时直接返回 `True`，否则以接口 `result == 0` 为成功 |
| `acoin()` | `dict \| None` | **需登录**；蕉币账户数据（`result == 0` 返回 `data`，否则 `None`） |
| `setup_signature(text: str)` | `bool` | **需登录**；修改签名，返回 `result == 0`。平台不支持清空为空字符串/纯空白（返回成功但不生效）；如需“清空”可传入不可见字符（如 `'\u3000'` 全角空格） |
| `throw_banana(rtype, rid, count: int)` | `bool` | **需登录**；投蕉，`count` 会被夹在 1~5，返回 `result == 0` |
| `like_add(otype, oid)` | `bool` | **需登录**；点赞，`otype` 为资源类型（`'1'` 番剧映射为 18），返回 `result == 1` |
| `like_delete(otype, oid)` | `bool` | **需登录**；取消点赞，返回 `result == 1` |
| `history(page: int = 1, limit: int = 10, obj: bool = False)` | `dict` | **需登录**；浏览历史；`result != 0` 抛 `WabbyWabbo`；`obj=True` 时把 `histories` 中 `resourceType` 为 1~3 的条目替换为 `acfun.resource(rtype, rid)` 对象（其余类型被丢弃） |
| `history_del_all(rtype: Literal['', '1,2', '3'] = '')` | `bool` | **需登录**；清空历史：`''` 全部、`'1,2'` 视频、`'3'` 文章；返回 `result == 0` |
| `update_token(data: dict)` | `dict` | 原地更新并返回 `data`：登录时附加 `acfun.midground.api_st = tokens['api_st']`，访客时附加 `acfun.api.visitor_st = tokens['visitor_st']`；缺少对应字段抛 `WabbyWabbo` |

**内部/辅助成员**（文档列出以便扩展与测试）：

- `_request(method: str, url: str, **kwargs) -> httpx.Response`：统一请求入口；仅 GET 使用 `retries`，对 `TimeoutException`、`ConnectError`、`HTTPError` 以及 GET 的 5xx/429 重试（退避 `min(0.5 * (attempt + 1), 2.0)` 秒；429 优先按 `Retry-After`，上限 10 秒）；重试耗尽后分别抛出 `AcExploded('网络请求超时: ...')`、`AcExploded('网络连接失败: ...')` 或 `AcExploded('网络请求失败: ...')`，并带 `url`。
- `_from_parts(cls, client, *, did=None, tokens=None, config=None) -> Acer`：用已有 client/did/tokens 构造 Acer，不发网络请求（`AsyncAcer` 的同步 facade 使用）。
- `_get_personal()`：获取 `did`、token、个人信息并初始化账号模块（`auto_signin=True` 时调用 `signin()`）；Web 的 `app` 页或 `personalInfo` 返回 403 时跳过/回退到 App 个人资料，单个账号模块初始化失败只记录警告。
- `_build_client()`、`_cookie_path(username)`、`_like(on_off, otype, oid)`、`__enter__` / `__exit__`（上下文管理器，退出调用 `close()`）。

```python
from acfunsdk import Acer

with Acer(cookie_dir='./cookies', loading='your_username') as acer:
    print(acer.uid, acer.username, acer.is_logined)
    video = acer.get('https://www.acfun.cn/v/ac4741185')
    print(acer.history(page=1, limit=5, obj=True))
```

---

## acfunsdk.async_api — AsyncAcer

`acfunsdk.async_api.AsyncAcer`（顶层导出为 `acfunsdk.AsyncAcer`）。

```python
AsyncAcer(*, timeout=10, follow_redirects=True, proxy=None, trust_env=True,
          transport=None, sync_acer=None, **kwargs)
```

**构造参数**

| 参数 | 默认值 | 说明 |
| --- | --- | --- |
| `timeout` | `10` | `httpx.AsyncClient` 超时（秒） |
| `follow_redirects` | `True` | 是否自动跟随重定向 |
| `proxy` | `None` | 代理地址 |
| `trust_env` | `True` | 是否读取环境变量代理配置 |
| `transport` | `None` | 自定义 `httpx.AsyncBaseTransport`（如 `httpx.MockTransport`） |
| `sync_acer` | `None` | 预置的同步 `Acer` facade；`None` 时在首次需要时用共享 Cookie 构造 |
| `**kwargs` | — | 透传配置，支持 `header` 自定义请求头 |

**实例属性**：`client`（`httpx.AsyncClient`）、`config`（`dict`）、`did`、`tokens`、`is_logined`（恒为 `False`）、`_inited`（是否已完成惰性初始化）。

**方法**

| 方法（签名） | 返回值 | 说明 |
| --- | --- | --- |
| `async get(url_str, title=None)` | 页面对象 \| `None` | 惰性初始化（app 页 `_did` + 访客 token）；`http://` 升级为 `https://`；`m.acfun.cn/v/?ac=...` 归一化为视频页；对视频/文章/合辑/番剧/动态内容页用 `AsyncClient` 异步 GET 并解析（`page_text`/`page_obj`/`pagelets` 均填充，`loading_more()` 在线程中执行；若响应状态码非 2xx 则回退到同步 `AcFun.get()`）；其余 URL 同样回退到同步 `AcFun.get()`（`asyncio.to_thread`） |
| `async video(ac_num)` | `AcVideo` | `await self.get(f"{AcSource.routes['video']}{ac_num}")` |
| `async comment(rtype, rid)` | `AcComment` | 先 `await self.get(主内容页)` 得到 `main`，再构造 `AcComment(sync_acer, rtype, rid, main=main)`；`rtype` 仅支持 `1`/`2`/`3`/`10`，否则抛 `ValueError` |
| `async danmaku(video_id, parent)` | `AcDanmaku` | 以 `resourceType=9`、每页 200 条循环拉取全量弹幕，构造 `AcDanmaku(sync_acer, video_id, parent, data=all_data)` |
| `async close()` | `None` | 若已构造同步 facade 则关闭之，并 `await client.aclose()` |
| `async get_async(url_str, title=None)` | 页面对象 \| `None` | `get()` 的别名，保留用于迁移 |
| `acfun`（property） | `AcFun` | 返回同步 `AcFun` 工厂（通过 `_build_sync_acer()` 复用当前 Cookie/did/tokens） |
| `app`（property） | `AcApp` | 返回同步 facade 的 `AcApp`；同步 client 透传 `transport`，并刷新已缓存 facade 的 did/tokens/cookies |

**上下文管理与内部方法**：`async __aenter__()` 返回 `self`；`async __aexit__(*exc)` 调用 `close()` 并返回 `False`；`async _ensure_init()` 完成首次初始化并校验 app 页状态码（非 200 抛 `AcExploded`）与 token `result`（非 0 抛 `WabbyWabbo`）；`_build_sync_acer()` / `async _sync_acer()` 构造或返回同步 facade。

```python
import asyncio
from acfunsdk import AsyncAcer

async def main():
    async with AsyncAcer() as aa:
        video = await aa.get('https://www.acfun.cn/v/ac4741185')
        comment = await aa.comment(2, 4741185)
        danmaku = await aa.danmaku(video.video(0).vid, video)
        print(video.title, comment, len(danmaku.danmaku_data))

asyncio.run(main())
```

---

## acfunsdk.page — AcFun 对象工厂

`acfunsdk.page.AcFun`。通常通过 `acer.acfun` 访问；构造签名：`AcFun(acer)`。

**类属性**：`channel_data`（`AcSource.channel_data`）、`AcInfo`、`AcReport`、`AcAcademy`、`AcHelp`、`AcLab`（后五者直接是 `page.extra` 中的类，不是工厂方法；`AcLab` 需自行实例化 `AcLab(acer)`）。

**属性**

| 属性 | 类型 | 说明 |
| --- | --- | --- |
| `cdn_domain` | `list \| None`（property，可赋值） | 懒加载 CDN 域名列表；请求失败/空时缓存为 `[]` |
| `nav_data` | `dict`（property，可赋值） | 懒加载导航频道字典，键为 `cid` 字符串（含一级与二级频道） |
| `referer` | `str`（property） | `https://www.acfun.cn` |
| `acer` | `Acer` | 所属的 Acer |

**方法**

| 方法（签名） | 返回值 | 说明 |
| --- | --- | --- |
| `search_user(keyword: str, page: int = 1, obj: bool = False)` | `dict` | 用户搜索；`obj=True` 时 `userList` 转为 `AcUp` 列表 |
| `username_check(name: str)` | `bool` | 检查用户名是否可用（`result == 0` 为可用，否则记录 warning 并返回 `False`） |
| `AcIndex()` | `AcIndex` | 首页 |
| `AcChannel(cid)` | `AcChannel` | 频道（`cid` 会转为 `str`） |
| `AcBangumiList()` | `AcBangumiList` | 番剧列表页 |
| `AcWen(realm_ids: list \| None = None, sort_type: str = 'createTime', time_range: str = 'all', only_original: bool = False, limit: int = 10)` | `AcWen` | 文章流；参数映射到 `AcWen(acer, realmIds, sortType, timeRange, onlyOriginal, limit)` |
| `AcRank(cid: int \| None = None, sub_cid: int \| None = None, limit: int = 50, date_range: str \| None = None)` | `AcRank` | 排行榜 |
| `AcSearch(keyword: str \| None = None, s_type: str \| None = None)` | `AcSearch` | 搜索 |
| `AcUp(uid)` | `AcUp` | UP 主 |
| `AcLiveUp(uid, data=None)` | `AcLiveUp` | 直播间/主播（`data` 可预填） |
| `AcIM(**kwargs)` | `AcIM` | 私信 WebSocket 客户端（需登录；参数透传给 `AcIM`，含 `user_agent`） |
| `AcArticle(ac_num, data=None)` | `AcArticle` | 文章（`data` 可预填） |
| `AcVideo(ac_num, data=None)` | `AcVideo` | 视频（`data` 可预填） |
| `AcBangumi(aa_num, data=None)` | `AcBangumi` | 番剧（`data` 可预填） |
| `AcAlbum(ac_num, data=None)` | `AcAlbum` | 合辑（`data` 可预填） |
| `AcLive()` | `AcLive` | 直播列表 |
| `AcDoodle(doodle_id: str)` | `AcDoodle` | 涂鸦单页 |
| `AcMoment(am_num, data=None)` | `AcMoment` | 动态（`data` 可预填） |
| `AcDownload()` | `AcDownload` | 下载相关 |
| `AcScreeningRoom()` | `AcScreeningRoom` | 放映厅 |
| `AcComment(rtype: int, rid: int, main=None)` | `AcComment` | 评论；`rtype`：1 番剧 / 2 视频 / 3 文章 / 10 动态；`main` 可传已加载的主资源对象以避免重复请求 |
| `AcDanmaku(video_id: int, parent)` | `AcDanmaku` | 弹幕；`parent` 为所属内容对象（`AcVideo`/`AcBangumi`） |
| `AcImage(src, url=None, name=None)` | `AcImage` | 图片封装 |
| `AcLink(url, title=None)` | `AcLink` | 链接封装 |
| `resource(rtype: int, rid: int)` | 页面对象 | 按资源类型构造：`1` 番剧、`2` 视频、`3` 文章、`4` 合辑、`5` 用户、`10` 动态；其他抛 `ValueError`；`6`（评论）虽在映射表中，但 `AcComment` 需要 `(rtype, rid)` 两个参数，`resource(6, rid)` 会抛 `ValueError` 并提示改用 `AcComment(rtype, rid)` |
| `get(url_str: str, title=None)` | 页面对象 \| `None` | URL 路由（规则见 [guide.md 第 4 节](guide.md#4-acerget-url-路由表)） |
| `async get_async(url_str: str, title=None)` | 页面对象 \| `None` | `await asyncio.to_thread(self.get, url_str, title)` |

---

## acfunsdk.page.utils — AcDetail 与 VideoItem

### `AcDetail`

所有内容详情对象的基类（`AcVideo`、`AcArticle`、`AcAlbum`、`AcBangumi`、`AcMoment`）。

```python
AcDetail(acer, rtype: str | int, rid: str | int, data: dict | None = None)
```

| 成员 | 类型/签名 | 说明 |
| --- | --- | --- |
| `resource_type` / `resource_id` | 类属性，子类在 `super().__init__` 中设置 | 资源类型编号与资源 id（`int`） |
| `raw_data` | `dict` | 解析后的页面数据或预填的 `data` |
| `page_text` / `page_obj` | `str \| None` / `BeautifulSoup \| None` | 页面原文与解析树（传入 `data` 预填时不请求页面，均为 `None`） |
| `pagelets` | `list[str]` | 页面 `pagelet_*` 元素 id 列表（末尾可能附 `footer`） |
| `is_404` | `bool` | 页面 HTTP 状态非 2xx 时为 `True` |
| `referer` | `str`（property） | 根据 `type_routes_map` 生成的内容页 URL |
| `qrcode` | `str`（property） | 内容页二维码图片 URL（`AcSource.apis['qrcode']`） |
| `title` | `str`（property） | 基类返回 `''`，子类重写 |
| `view_count` / `like_count` / `stow_count` / `banana_count` / `share_count` | `int`（property） | 分别读取 `viewCount` / `likeCount` / `stowCount` / `bananaCount` / `shareCount`，缺失为 0（`AcBangumi` 覆写为 `playCount`/`bangumiLikeCount`/`stowCount`/`bananaCount`/`commentCount`，`AcAlbum` 覆写 `view_count`=`viewsCount`、`stow_count`=`stowCount`） |
| `comment_count` | `int`（property） | 读取 `commentCountRealValue`，缺失为 0 |
| `create_time` | `datetime`（property） | 由 `createTimeMillis` 转换，缺失时使用当前时间 |
| `parse_page_text(objname: str, text: str)` | `classmethod -> dict` | 按 `objname` 从页面文本提取内嵌 JSON；番剧返回 `{'data': ..., 'list': ...}`；解析失败抛 `WabbyWabbo` |
| `loading()` | `None` | 请求 `referer` 页面并解析；非 2xx 时置 `is_404=True` 并返回 `False`；成功后填充 `page_text`/`page_obj`/`pagelets`/`raw_data`，绑定方法并调用 `loading_more()` |
| `loading_more()` | `None` | 子类扩展钩子（基类为空） |
| `save_all(force=False)` | `SaveResult` | 调用内置 saver 保存当前资源；未配置保存目录时抛 `RuntimeError`，部分失败抛 `SavePartialError` |
| `report(crime: str, proof: str, description: str)` | `bool` | `@not_404`；转调 `AcReport.submit(...)` |

**按子类动态绑定的方法/属性**（`_bind_funcs()`，在成功加载或传入 `data` 后绑定；404 对象未绑定）：

| 绑定成员 | 签名/类型 | 说明 |
| --- | --- | --- |
| `up()` | `() -> AcUp` | 内容作者；`@not_404` |
| `up_uid` / `up_name` | `int` / `str`（property） | 作者 id / 名称；`@not_404` |
| `get_video(video_id: int, sub_title: str, referer: str)` | `-> VideoItem` | 构造分 P 播放项；`@not_404` |
| `comment()` | `() -> AcComment` | 构造对应评论对象；`@not_404` |
| `like(on_off: bool)` | `-> bool` | `True` 调 `acer.like_add`，`False` 调 `acer.like_delete`（需登录）；`@not_404` |
| `favorite(on_off: bool)` | `-> bool` | `True` 调 `acer.favourite.add`，`False` 调 `acer.favourite.cancel`（需登录）；`@not_404` |
| `banana(count: int)` | `-> bool` | 投蕉，`count` 须在 1~5，否则抛 `ValueError`（需登录）；`@not_404` |

各子类可用的绑定成员（以源码 `AcDetail.__funcs` 为准）：

- `AcBangumi`：`get_video`、`comment`、`like`、`favorite`、`banana`
- `AcVideo`：`up`、`up_uid`、`up_name`、`get_video`、`comment`、`like`、`favorite`、`banana`
- `AcArticle`：`up`、`up_uid`、`up_name`、`comment`、`like`、`favorite`、`banana`
- `AcAlbum`：`favorite`
- `AcMoment`：`up`、`up_uid`、`up_name`、`comment`、`like`、`banana`
- `AcDoodle`：`comment`

### `VideoItem`

`acfunsdk.page.utils.VideoItem`（视频/番剧的分 P 播放项）。

```python
VideoItem(acer, video_id: int, sub_title: str, referer: str, parent)
```

| 成员 | 类型/签名 | 说明 |
| --- | --- | --- |
| `vid` | `int` | 视频 `videoId` |
| `sub_title` | `str` | 分 P / 分集标题 |
| `referer` | `str` | 所属内容页 URL（带分 P 后缀） |
| `parent` | `AcVideo \| AcBangumi` | 所属内容对象 |
| `raw_data` | `dict` | 播放信息（`playInfo`） |
| `quality` | `list`（property） | `raw_data['transcodeInfos']` 清晰度列表（每项含 `qualityType`、`sizeInBytes`、`hdr` 等） |
| `m3u8_url(quality: int \| str = 0, hevc: bool = True, only_url: bool = True)` | `tuple[str, list] \| dict \| None` | 取播放地址。`quality` 可为清晰度下标（`int`）或 `qualityType` 字符串（如 `'1080p'`）；`only_url=True` 返回 `(url, backupUrl列表)` 元组；`only_url=False` 返回包含 `qualityType`、`url`、`backupUrl` 等的字典。缺少播放数据/清晰度抛 `WabbyWabbo`，越界或未知清晰度抛 `ValueError`，`quality` 为其他类型返回 `None` |
| `play(player_path: os.PathLike \| str \| None = None, quality: int \| str = '1080p', hevc: bool = True)` | `subprocess.Popen \| None` | 播放指定清晰度。`player_path=None` 时使用系统默认播放器（Windows 读取 `.m3u/.m3u8/.mp4` 默认关联命令，读不到时 `os.startfile`；macOS `open`；其他 `xdg-open`）；传入路径时调用该播放器（文件名含 `potplayer` 时附带 `/title`）。路径不存在抛 `FileNotFoundError`；`quality` 不存在抛 `ValueError` |
| `scenes` | `dict \| None`（property） | 视频雪碧图与时间点：`{'sprite_images': [...], 'pos': [[开始, 结束, 'x,y,w,h', 图片下标], ...]}`；接口失败返回 `None` |
| `hotspot` | `dict \| None`（property） | 视频热力图分布 `hotSpotDistribution`；接口失败返回 `None` |
| `loading()` | `None` | 重新请求 `video_ksplay` 接口刷新 `raw_data` |
| `danmaku` | `AcDanmaku`（property） | 等价于 `acer.acfun.AcDanmaku(self.vid, self.parent)` |

---

## 内容对象

### `AcVideo` / `VideoItem`

`acfunsdk.page.video.AcVideo`（继承 `AcDetail`）。

```python
AcVideo(acer, rid: str | int, data: dict | None = None)
```

- `resource_type = 2`。`rid` 为字符串时去掉开头的 `ac` 与第一个 `_` 之后的后缀（如 `'ac4741185_2'` → `4741185`）。
- 传入 `data` 时直接作为 `raw_data` 并绑定方法，不请求页面；否则请求页面并解析 `videoInfo`。
- `loading_more()`：若 `raw_data['staffContribute'] is True`，请求 `getStaff` 接口并把 `staffInfos`、`upInfo` 写入 `raw_data`。

| 成员 | 类型/签名 | 说明 |
| --- | --- | --- |
| `title` | `str`（property） | 视频标题；404 时返回 404 文案 |
| `cover` | `str \| None`（property） | 封面 `coverUrl` |
| `video_list` | `list[dict]`（property） | 分 P 列表 `videoList`（每项含 `id`、`title` 等）；`@not_404` |
| `video(index: int = 0)` | `VideoItem` | 取第 `index` 个分 P（从 0 开始）；越界抛 `IndexError`；`@not_404` |
| `mobile_url` | `str`（property） | `https://scan.acfun.cn/vd/{ac号}` |
| `mobile_qrcode` | `str`（property） | 移动端页面二维码 URL |
| `recommends(obj: bool = False)` | `list \| None` | 相关推荐；`obj=False` 返回原始 dict 列表，`obj=True` 返回 `AcVideo` 列表；响应缺少 fetch-stream 尾标或 `#recommendList` 时抛 `WabbyWabbo`；`@not_404` |
| `AcChannel()` | `AcChannel \| None` | 所在频道；404 返回 `None` |
| `up()` / `up_uid` / `up_name` | 见 `AcDetail` | 作者信息 |
| `comment()` / `like(on_off)` / `favorite(on_off)` / `banana(count)` / `report(...)` | 见 `AcDetail` | 交互 |

### `AcArticle` / `AcWen`

`acfunsdk.page.article.AcArticle`（继承 `AcDetail`）。

```python
AcArticle(acer, rid: str | int, data: dict | None = None)
```

- `resource_type = 3`；字符串 `rid` 去掉开头的 `ac`；`data` 可预填（不请求页面）。
- 页面解析 `articleInfo`（或 `ssrContext` 中的对应结构）。

| 成员 | 类型/签名 | 说明 |
| --- | --- | --- |
| `title` | `str`（property） | `contentTitle` 或 `title`；404 时返回 404 文案 |
| `tags` | `list`（property） | 标签列表 `tagList`；404 时返回 404 文案 |
| `contents` | `list`（property） | 正文分段 `parts`；404 时返回 404 文案 |
| `cover` | `str \| None`（property） | 封面 `coverUrl` |
| `recommends(obj: bool = False)` | `list` | 从页面 DOM 解析相关文章；`obj=False` 返回 dict 列表，`obj=True` 返回 `AcArticle` 列表；`@not_404` |
| `AcWen()` | `AcWen \| None` | 同分区文章流 `AcWen(acer, [realmId])`；404 返回 `None` |
| `AcChannel()` | `AcChannel \| None` | 所在频道；404 返回 `None` |
| `up()` / `up_uid` / `up_name` / `comment()` / `like(on_off)` / `favorite(on_off)` / `banana(count)` / `report(...)` | 见 `AcDetail` | |

#### `AcWen`

`acfunsdk.page.article.AcWen`（文章流，也可由 `acer.acfun.AcWen(...)` 构造）。

```python
AcWen(acer, realmIds: list | None = None, sortType: str = 'createTime',
      timeRange: str = 'all', onlyOriginal: bool = False, limit: int = 10)
```

| 成员 | 类型/签名 | 说明 |
| --- | --- | --- |
| `realmIds` / `sortType` / `timeRange` / `onlyOriginal` / `limit` | 构造参数 | `sortType` 须为 `createTime` / `lastCommentTime` / `hotScore`；`timeRange` 须为 `all` / `oneDay` / `threeDay` / `oneWeek` / `oneMonth`，非法值抛 `ValueError` |
| `cursor` | `str` | 分页游标，初始 `'first_page'`，无更多时为 `'no_more'` |
| `article_data` | `list[dict]` | 累计的文章原始数据 |
| `referer` | `str`（property） | `https://www.acfun.cn/v/list63/index.htm` |
| `feed(obj: bool = True)` | `list \| None` | 拉取一页；`obj=True` 返回 `AcArticle` 列表，`False` 返回原始 dict 列表；`cursor == 'no_more'` 或接口 `result != 0` 返回 `None` |
| `clean_cache()` | `bool` | 清空 `article_data` 并返回 `True` |

### `AcAlbum`

`acfunsdk.page.album.AcAlbum`（继承 `AcDetail`）。

```python
AcAlbum(acer, rid: str | int, data: dict | None = None)
```

- `resource_type = 4`；字符串 `rid` 去掉开头的 `aa`；`data` 可预填（不请求页面）。
- 构造时 `loading_more()` 会拉取全部合辑内容写入 `content_list`。

| 成员 | 类型/签名 | 说明 |
| --- | --- | --- |
| `info` | `dict`（property） | `raw_data['albumInfo']` |
| `title` / `cover` | `str \| None`（property） | `info['title']` / `info['coverImage']`；404 时 `title` 返回 404 文案、`cover` 返回 `None` |
| `up_uid` / `up_name` | `int` / `str`（property） | `info['authorId']` / `info['authorName']`；`@not_404` |
| `up()` | `AcUp` | 作者；`@not_404` |
| `loading_more()` | `None` | 拉取全部合辑内容到 `content_list` |
| `list(obj: bool = False)` | `list \| None` | `obj=False` 返回原始内容列表；`obj=True` 返回 `AcVideo`/`AcArticle` 列表（按 `resourceTypeValue` 2/3 判断）；`@not_404` |
| `favorite(on_off: bool)` | `bool` | 收藏/取消收藏（需登录）；`@not_404` |

### `AcBangumi` / `AcBangumiList`

`acfunsdk.page.bangumi.AcBangumi`（继承 `AcDetail`）。

```python
AcBangumi(acer, rid: str | int, data: dict | None = None)
```

- `resource_type = 1`；字符串 `rid` 去掉开头的 `aa`，并截断 `_36188_` 后缀（如 `'6147910_36188_123'` → `'6147910'`）；`data` 可预填（`{'data': {...}, 'list': {...}}`）。

| 成员 | 类型/签名 | 说明 |
| --- | --- | --- |
| `bangumi_data` | `dict`（property） | `raw_data['data']`；`@not_404` |
| `bangumi_list` | `dict`（property） | `raw_data['list']`；`@not_404` |
| `episode_data` | `list`（property） | `bangumi_list['items']` 分集列表；`@not_404` |
| `title` / `cover` | `str \| None`（property） | `bangumi_data['bangumiTitle']` / `cover_image()`；404 时 `title` 返回 404 文案 |
| `cover_image(v_or_h: Literal['v', 'h', 'V', 'H'] = 'h')` | `str \| None` | 读取 `bangumiCoverImage{H/V}` |
| `video(index: int = 0)` | `VideoItem` | 取第 `index` 集；越界抛 `IndexError`；`@not_404` |
| `season(obj: bool = False)` | `list \| None` | 关联番剧 `relatedBangumis`；`obj=True` 返回 `AcBangumi` 列表；`@not_404` |
| `get_part_list(aa_num: str \| None = None)` | `list` | `aa_num` 为 `None` 时返回 `bangumi_list['items']`；否则请求 `pagelet_partlist` 解析 `partsData['items']`，响应异常抛 `WabbyWabbo` |
| `get_video(...)` / `comment()` / `like(on_off)` / `favorite(on_off)` / `banana(count)` / `report(...)` | 见 `AcDetail` | |

#### `AcBangumiList`

`acfunsdk.page.bangumi.AcBangumiList`。

```python
AcBangumiList(acer)
```

构造时调用 `loading()` 解析番剧列表页的筛选菜单。

| 成员 | 类型/签名 | 说明 |
| --- | --- | --- |
| `menu_filter` | `list[dict]` | 筛选项：`{'title': ..., 'item': {id: 名称}, 'menu_id': int}` |
| `default_filter` | `str \| None` | 默认筛选 id 串（逗号分隔） |
| `page_obj` | `BeautifulSoup \| None` | 列表页解析树 |
| `referer` | `str`（property） | 番剧列表页 URL |
| `loading()` | `None` | 重新请求并解析筛选菜单 |
| `tans_filters(words: str \| list)` | `str \| bool` | 把筛选项**名称**转换为 id 串；数量或名称不匹配返回 `False` |
| `page_from_url(full_url: str, obj: bool = False)` | `dict \| None` | 解析 URL 中的 `filters`、`pageNum` 后调用 `page()` |
| `page(filters: str \| list \| None = None, page: int = 1, obj: bool = False)` | `dict \| None` | 查询番剧列表；返回 `{'items': [...], 'page_now', 'page_total', 'page_size', 'total_count'}`；`obj=True` 时 `items` 为 `AcBangumi` 列表；筛选非法、响应缺少 fetch-stream 尾标或无列表时返回 `None` |

### `AcMoment` / `MyMoment`

`acfunsdk.page.moment.AcMoment`（继承 `AcDetail`）。

```python
AcMoment(acer, rid: str | int, data: dict | None = None)
```

- `resource_type = 10`；字符串 `rid` 去掉开头的 `am`；`data` 可预填（不请求页面）。
- `loading_more()` 将页面 `__INITIAL_STATE__` 中的 `moment` 取出作为 `raw_data`。

| 成员 | 类型/签名 | 说明 |
| --- | --- | --- |
| `title` | `str`（property） | `thin_string(raw_data['replaceUbbText'])`；404 时返回 404 文案 |
| `moment_data` | `dict \| None`（property） | `raw_data.get('moment')` |
| `source_data` | `dict \| None`（property） | 转发源 `raw_data.get('repostSource')` |
| `source_obj` | 页面对象 \| `None`（property） | 由 `source_data` 的 `resourceType`/`resourceId` 调 `acer.acfun.resource()`；无转发源返回 `None` |
| `source_describe` | `str \| None`（property） | 转发源摘要，形如 `⋙视频@UP名#内容`；无转发源返回 `None` |
| `mobile_url` / `mobile_qrcode` | `str`（property） | 移动端页面 URL / 二维码 URL |
| `up()` / `up_uid` / `up_name` / `comment()` / `like(on_off)` / `banana(count)` / `report(...)` | 见 `AcDetail` | 无 `favorite` 绑定 |

#### `MyMoment`

`acfunsdk.page.moment.MyMoment`（登录后通过 `acer.moment` 访问）。

```python
MyMoment(acer)
```

| 成员 | 类型/签名 | 说明 |
| --- | --- | --- |
| `rts` | 类属性 `dict` | `{'all': 0, 'video': 2, 'article': 3, 'moment': 10}` |
| `cursor` / `limit` / `moment_data` / `resourceTypes` | 实例属性 | 当前游标、默认条数（10）、累计的原始动态列表、当前类型 |
| `referer` | `str`（property） | 关注动态页 URL（按 `resourceTypes` 追加 `?tab=`） |
| `set_tab(tab: str = 'all')` | `bool` | 切换类型；类型变化时重置 `cursor='0'`、清空 `moment_data` 并返回 `True`，否则 `False` |
| `feed(limit: int = 10, obj: bool = False, refresh: bool = False)` | `list` | 拉取一页关注动态；`refresh=True` 先重置游标与缓存；`obj=False` 返回原始 `feedList`，`obj=True` 返回经 `acer.acfun.resource()` 构造的对象列表；同时更新 `cursor` 并累计 `moment_data` |

### `AcUp`

`acfunsdk.page.member.AcUp`。

```python
AcUp(acer, uid: str | int, up_data: dict | None = None)
```

- `resource_type = 5`；`uid` 会转换为 `int`；构造时请求 `userInfo` 接口并把 `profile` 合并进 `raw_data`，接口 `result != 0` 时 `is_404=True`。
- `up_data` 仅作为初始 `raw_data`；传入 `up_data` 时不请求 `userInfo`（`is_404` 保持默认 `False`）。

| 成员 | 类型/签名 | 说明 |
| --- | --- | --- |
| `uid` / `raw_data` / `page_obj` / `is_404` | 实例属性 | 用户 id、原始数据、空间页解析树、是否存在 |
| `name` / `avatar` | `str \| None`（property） | `userName`（或 `name`）/ `headUrl`；404 时返回 `None` |
| `referer` | `str`（property） | `https://www.acfun.cn/u/{uid}` |
| `loading()` | `None` | 请求空间页并解析计数：`video_count`、`article_count`、`album_count`、`following_count`、`followed_count`（均为页面文本 `str`）；404 时直接返回 `None` |
| `video(page=1, limit=10, orderby='newest')` | `list[AcVideo]` | 投稿视频；`orderby` 仅支持 `newest` / `hotest`，否则抛 `ValueError` |
| `article(page=1, limit=10, orderby='newest')` | `list[AcArticle]` | 投稿文章 |
| `album(page=1, limit=10, orderby='newest')` | `list[AcAlbum]` | 投稿合辑 |
| `following(page=1, limit=10, orderby='newest')` | `list[AcUp]` | 关注列表 |
| `followed(page=1, limit=10, orderby='newest')` | `list[AcUp]` | 粉丝列表 |
| `AcLive()` | `AcLiveUp` | 对应的直播间对象 `AcLiveUp(self.uid)` |
| `follow_add(attention: bool \| None = None)` | `bool` | 关注；`attention=True` 特别关注、`False` 取消特别关注；内部调用 `acer.follow.add(self.uid, attention)`（需登录） |
| `follow_remove()` | `bool` | 取消关注；内部调用 `acer.follow.remove(self.uid)`（需登录） |
| `report(crime: str, proof: str, description: str)` | `bool` | 转调 `AcReport.submit(self.referer, self.resource_type, self.uid, self.uid, crime, proof, description)`（`rtype=5` 用户、`rid=uid`、`defendantUserId=uid`） |

---

## 直播：AcLive / AcLiveUp / LiveItem

### `AcLive`

`acfunsdk.page.live.AcLive`（直播列表页）。

```python
AcLive(acer)
```

| 成员 | 类型/签名 | 说明 |
| --- | --- | --- |
| `raw_data` / `last_update` | 实例属性 | 直播列表接口原始 JSON 与上次更新时间 |
| `referer` | `str`（property） | `https://live.acfun.cn` |
| `list(obj: bool = False)` | `list \| None` | 直播列表；`obj=False` 返回原始 `liveList`，`obj=True` 返回 `AcLiveUp` 列表；距上次更新超过 60 秒会重新请求 |
| `get(uid: int \| str)` | `AcLiveUp` | 等价于 `AcLiveUp(self.acer, uid)` |

### `LiveItem`

`acfunsdk.page.live.LiveItem`（直播播放信息，挂在 `AcLiveUp.live` 上）。

```python
LiveItem(acer, uid: int, parent)
```

构造时调用 `loading()` 请求 `live_play` 接口；`result == 129004` 或非 1 时 `is_open=False` 并返回 `False`。

| 成员 | 类型/签名 | 说明 |
| --- | --- | --- |
| `is_open` | `bool` | 是否开播 |
| `liveId` / `enterRoomAttach` / `availableTickets` / `raw_data` | 实例属性 | 直播 id、进房附加信息、可用票、播放接口 `data` |
| `representation` | `list` | 清晰度列表（由 `videoPlayRes.liveAdaptiveManifest[0].adaptationSet.representation` 解析） |
| `title` | `str`（property） | 开播时返回 `caption`，未开播返回 `'当前主播未开播'` |
| `start_time` | `str`（property） | 开播时间 `YYYY-MM-DD HH:MM:SS`；未开播返回 `'????????'` |
| `m3u8_url(quality: int \| str = -1, only_url: bool = True)` | `str \| dict \| None` | 未开播抛 `RuntimeError`；`quality=-1` 取 `defaultSelect` 档，`quality` 为下标取对应档；`only_url=True` 返回 URL 字符串，`False` 返回该档字典；下标无效返回 `None` |
| `play(player_path: os.PathLike \| str \| None = None, quality: int \| str = -1)` | `subprocess.Popen \| None` | 播放直播。`player_path=None` 时使用系统默认播放器（规则同上）；传入路径时调用该播放器（文件名含 `potplayer` 时附带 `/title`）。未开播抛 `RuntimeError`，路径不存在抛 `FileNotFoundError`，无效清晰度抛 `ValueError` |

### `AcLiveUp`

`acfunsdk.page.live.AcLiveUp`（主播/直播间）。

```python
AcLiveUp(acer, uid: int | str, data: dict | None = None)
```

- `data` 为 `None` 时调用 `loading()`（请求直播信息接口）；否则直接把 `data` 作为 `raw_data`（不再请求直播信息接口）。`AcUp` 是惰性 property：首次访问 `live.AcUp` 或 `live.up()` 时才创建 `acer.acfun.AcUp(uid)` 并同步 `is_404`。
- 保存器在调用 `save_all()` 时按 `acer.saver` 实时解析，不再在构造时缓存。

| 成员 | 类型/签名 | 说明 |
| --- | --- | --- |
| `uid` / `raw_data` / `report_data` / `live` / `is_404` | 实例属性 | `live` 为 `LiveItem \| None`（`past_time > -1` 时创建） |
| `AcUp` | `AcUp`（惰性 property） | 首次访问时创建 `acer.acfun.AcUp(uid)` 并同步 `is_404` |
| `referer` / `qrcode` / `mobile_url` / `mobile_qrcode` | `str`（property） | 直播间页面 URL、二维码 URL、移动端分享 URL 与二维码 URL |
| `title` | `str`（property） | 未开播返回 `'未开播'`；`data` 预填且未加载 `live` 时返回预填的 `title`（缺失则 `'未开播'`）；开播返回 `raw_data.get('title', '')` |
| `cover` | `str \| None`（property） | `coverUrls[0]` |
| `username` | `str`（property） | `raw_data['user']['name']` |
| `up()` | `AcUp` | 返回 `self.AcUp`（惰性创建，与 `live.AcUp` 为同一对象） |
| `loading()` | `None` | 请求 `live_info`；`past_time > -1` 时创建 `LiveItem`；登录态下额外拉取 `report_data`（主播/观众举报码表） |
| `save_all(force=False)` | `SaveResult` | 调用内置 `LiveSaver`；未配置保存目录时抛 `RuntimeError` |
| `past_time` | `int`（property） | 距开播的毫秒数；`createTime` 缺失返回 `-1` |
| `contents(obj: bool = False)` | `dict \| list[AcVideo]` | 主播投稿；`obj=False` 返回原始 JSON，`obj=True` 返回 `contributeList.feed` 中的 `AcVideo` 列表 |
| `my_balance()` | `dict` | `{'acb': ..., 'banana': ...}` 余额 |
| `medal_info()` | `dict` | 勋章信息；接口 `result != 0` 抛 `WabbyWabbo` |
| `push_danmaku(content: str)` | `bool` | 发送直播弹幕；未开播返回 `False`，成功为 `result == 1`（需登录态） |
| `like(times: int, max_retry: int = 10)` | `bool` | 连续点赞 `times` 次，每次间隔 1 秒，失败重试至 `max_retry`；未开播返回 `False`，全部成功返回 `True`，重试耗尽返回 `False` |
| `gift_list()` | `dict \| bool` | 礼物字典（键为 `giftId` 字符串）；未开播返回 `False` |
| `send_gift(gift_id: int, size: int, times: int = 1, max_retry: int = 10)` | `bool` | 送礼；会校验礼物存在、批量数量合法、余额充足；未开播、校验失败或重试耗尽返回 `False`，全部成功返回 `True` |
| `report_host(code: int, reason: str \| None = None)` | `dict` | **需登录**；举报主播，`code` 须在 `report_data['host']` 码表内，否则抛 `ValueError` |
| `report_audience(code: int, reason: str \| None = None)` | `dict` | **需登录**；举报观众，`code` 须在 `report_data['audience']` 码表内 |
| `watch(*, on_event=None, filters=None, auto_reconnect=True, log_path=None, gift_provider=None, request_timeout=10.0, max_queue_size=0, origin=None, ws_links=None, user_agent=None, cookie=None)` | `AcLiveRoom` | 创建直播 WS 会话；未开播抛 `RuntimeError`；`with` 进入时启动并等待 EnterRoomAck；`user_agent` 透传 WS 握手 `User-Agent`，默认取 `AcSource.websocket_user_agent`；`cookie` 可选透传 WS 握手 Cookie |

---

## 评论：AcComment / Comment

### `AcComment`

`acfunsdk.page.comment.AcComment`。

```python
AcComment(acer, rtype: str | int, rid: str | int, main=None)
```

- `resource_type_map = {'1': 2, '2': 3, '3': 1, '10': 4}`（`rtype` → 接口 `sourceType`：1 番剧、2 视频、3 文章、10 动态）。
- `main` 为所属主内容对象（如 `AcVideo`）；不传时自动 `acer.acfun.resource(rtype, rid)` 加载。构造本身不拉取评论。

| 成员 | 类型/签名 | 说明 |
| --- | --- | --- |
| `sourceId` / `sourceType` / `main` | 实例属性 | 资源 id 字符串、接口 sourceType、主内容对象 |
| `hot_comments` / `root_comments` / `sub_comments` / `commentIds` / `commentsMap` | 实例属性 | 热评列表、主楼列表、子评论字典、楼层 id 列表、楼层评论字典 |
| `referer` | `str`（property） | `self.main.referer` |
| `get_all_comments(limit: int \| None = None, max_pages: int \| None = None)` | `None` | 分页拉取全部热评/主楼/子评论并写入上述属性；`limit` 为兼容旧参数（限制主楼最大页数，不是评论条数），`max_pages` 同义且优先；接口 `result != 0` 时记录 warning 并停止；子评论按 `pcursor` 翻页（等待间隔取 `acer.interval`，默认 0.1s） |
| `get_all_floors(limit: int \| None = None, max_pages: int \| None = None)` | `None` | 楼层模式：填充 `commentIds` 与 `commentsMap`；`limit`/`max_pages` 限制最大页数（`max_pages` 优先）；后续页 `result != 0` 抛 `WabbyWabbo` |
| `add(content: str, reply_id: str \| int \| None = None)` | `bool` | **需登录**；发表评论，返回 `result == 0` |
| `delete(floor: int)` | `bool` | **需登录**；删除 `root_comments` 中指定楼层的评论；找不到返回 `False` |
| `hot()` | `list[Comment]` | 热评 `Comment` 列表 |
| `list()` | `list[Comment]` | 主楼 `Comment` 列表 |
| `get(floor: int)` | `Comment \| None` | 按楼层查找主楼评论 |
| `find(cid: int \| str)` | `Comment \| None` | 按 `commentId` 在主楼与子评论中查找 |

### `Comment`

`acfunsdk.page.comment.Comment`。

```python
Comment(acer, data: dict, main_obj: AcComment)
```

| 成员 | 类型/签名 | 说明 |
| --- | --- | --- |
| `resource_type` | 类属性 `6` | 评论资源类型 |
| `data` / `ac_num` / `main_obj` | 实例属性 | 原始评论字典、`sourceId`、所属 `AcComment` |
| `cdata(name, default=None)` | 任意 | 读取 `data.get(name, default)`（如 `cdata('content')`、`cdata('userName')`、`cdata('floor')`、`cdata('commentId')`） |
| `up()` | `AcUp` | 评论者 |
| `referer` | `str`（property） | `{main_obj.referer}#ncid={commentId}` |
| `api_data` | `dict`（property） | `{'sourceId': ..., 'sourceType': ..., 'commentId': ...}` |
| `like()` | `bool` | **需登录**；点赞（`isLiked is True` 直接返回 `True`；`False`/缺失时发请求），成功为 `result == 0` |
| `unlike()` | `bool` | **需登录**；取消点赞（`isLiked is False` 直接返回 `True`；`True`/缺失时发请求） |
| `delete()` | `bool` | **需登录**；删除评论，返回 `result == 0` |
| `report(crime: str, proof: str, description: str)` | `bool` | 举报该评论（转调 `AcReport.submit`，`resource_type=6`） |

---

## 弹幕：AcDanmaku / Danmaku

### `AcDanmaku`

`acfunsdk.page.danmaku.AcDanmaku`。

```python
AcDanmaku(acer, video_id: int, parent, data=None)
```

- `video_id` 为视频 `vid`（`video_list[i]['id']` / `VideoItem.vid`），不是 ac 号；`parent` 为 `AcVideo` 或 `AcBangumi`。
- `data` 为 `None` 时构造即分页拉取全部弹幕（每页 200 条；`result == 11` 时回退到 `danmaku_lab` 接口），写入 `danmaku_data`；传入 `data` 时直接复用。

| 成员 | 类型/签名 | 说明 |
| --- | --- | --- |
| `vid` / `parent` / `danmaku_data` | 实例属性 | 视频 id、所属内容对象、原始弹幕列表 |
| `list()` | `list[Danmaku]` | 包装为 `Danmaku` 对象列表 |
| `add(words, ms, color=16777215, mode=1, size=25)` | `bool` | **需登录**；发送弹幕；`ms` 为出现时间（毫秒），`color` 为十进制 RGB，`mode=1`，`size` 常用 25（中）/16（小）；根据 `parent._objname` 自动区分 `bangumi`/`douga`；返回 `result == 0` |

### `Danmaku`

`acfunsdk.page.danmaku.Danmaku`。

```python
Danmaku(acer, video_id: int, data: dict, parent)
```

| 成员 | 类型/签名 | 说明 |
| --- | --- | --- |
| `data` / `video_data` / `parent` / `vid` / `ac_num` / `isLike` | 实例属性 | 原始弹幕字典、视频数据、所属内容对象、视频 id |
| `userId` / `position` / `body` / `danmakuId` | `int` / `int` / `str` / `int`（property） | 发送者 id、出现时间（毫秒）、内容、弹幕 id |
| `up()` | `AcUp` | 发送者 |
| `like()` | `bool` | **需登录**；点赞弹幕，更新 `isLike` |
| `like_cancel()` | `bool` | **需登录**；取消点赞 |
| `block_words(word=None)` | `bool` | **需登录**；屏蔽弹幕词（默认屏蔽本条 `body`） |
| `block_acer()` | `bool` | **需登录**；屏蔽发送者 |
| `block_words_delete()` | `bool` | **需登录**；取消屏蔽本条的词 |
| `block_acer_delete()` | `bool` | **需登录**；取消屏蔽发送者 |
| `report()` | `bool` | **需登录**；举报该弹幕 |

---

## 首页：AcIndex / AcPagelet

### `AcIndex`

`acfunsdk.page.index.AcIndex`。

```python
AcIndex(acer=None)
```

| 成员 | 类型/签名 | 说明 |
| --- | --- | --- |
| `index_obj` | `BeautifulSoup` | 首页解析树 |
| `index_pagelets` | `list[str]` | 页面中 `pagelet_*` 元素 id 列表 |
| `pagelets_from_page` | 类属性 `list[str]` | 来自首页内嵌数据的 pagelet：`pagelet_banner`、`pagelet_navigation`、`pagelet_top_area`、`pagelet_monkey_recommend`、`pagelet_live`、`pagelet_spring_festival`、`pagelet_list_banana`、`footer` |
| `pagelets_from_api` | 类属性 `list[str]` | 需再请求接口的 pagelet：`pagelet_header`、`pagelet_douga`、`pagelet_game`、`pagelet_amusement`、`pagelet_bangumi_list`、`pagelet_life`、`pagelet_tech`、`pagelet_dance`、`pagelet_music`、`pagelet_film`、`pagelet_fishpond`、`pagelet_sport` |
| `nav_list()` | `list[AcChannel]` | 按 `acer.acfun.nav_data` 的 cid 构造频道对象列表 |
| `get(area: str, obj=False)` | `dict \| list \| None` | 获取指定区域；`area` 非 `footer` 且不以 `pagelet_` 开头时自动补前缀；未知区域抛 `ValueError('area not support')`；区域数据缺失返回 `None` |

### `AcPagelet`

`acfunsdk.page.index.AcPagelet`。

```python
AcPagelet(acer, pagelet_data: bs4.element.Tag | dict)
```

| 成员 | 类型/签名 | 说明 |
| --- | --- | --- |
| `pagelet_id` | `str \| None` | pagelet id；`dict` 输入时取 `pagelet_data['id']` |
| `pagelet_raw` / `pagelet_obj` | 原始数据 / `BeautifulSoup` | `Tag` 输入直接作为对象；`dict` 输入解析其 `html` |
| `pagelet_sp` / `pagelets_area` | 类属性 `tuple` | 支持的页面级与分区级 pagelet id |
| `to_dict(obj=False)` | `dict \| None` | 解析该 pagelet；解析过程出现 `AttributeError`/`KeyError`/`TypeError`/`IndexError`/`JSONDecodeError` 时记录 warning 并返回 `None` |

---

## 频道：AcChannel / ChannelBlock / BlockContent

### `AcChannel`

`acfunsdk.page.channel.AcChannel`。

```python
AcChannel(acer, cid)
```

- `cid` 会转为 `str`；构造时调用 `loading()`：从 `AcSource.channel_data` 匹配一级/二级频道；主频道（`is_main=True`）会请求频道页并解析 `__INITIAL_STATE__`，找不到则 `is_404=True`；子频道只记录 `parent_data`/`nav_data`，不请求页面。

| 成员 | 类型/签名 | 说明 |
| --- | --- | --- |
| `cid` / `nav_data` / `parent_data` / `sub_data` / `raw_data` / `page_obj` / `is_main` / `is_404` | 实例属性 | 频道 id、当前频道信息、父频道信息、子频道列表、页面 JSON、解析树、是否主频道、是否无效 |
| `ctype` | `str \| None`（property） | `'main'`（主站视频频道）、`'wen'`（cid 63 及文章子频道）、`'videos'`（其他子频道）；404 返回 `None` |
| `referer` | `str`（property） | `https://www.acfun.cn/v/list{cid}/index.htm` |
| `name` | `str \| None`（property） | 频道名称（来自 `nav_data`） |
| `loading()` | `bool` | 重新加载频道信息；404 或非主频道返回 `False` |
| `hot_words()` | `list \| None` | 主频道热搜词 `raw_data['channel']['hotWordList']`；非主频道返回 `None` |
| `blocks()` | `list[ChannelBlock] \| None` | 主频道的内容区块；cid 63 取 `raw_data['article']['blockList']`，其他取 `raw_data['channel']['blockList']`；非主频道返回 `None` |
| `ranks(limit: int = 50, date_range: str = None)` | `AcRank` | 频道排行；主频道用 `cid`，子频道用父频道 cid + 子 cid |
| `articles()` | `AcWen \| None` | 仅 `ctype == 'wen'` 时可用；cid 63 返回 `AcWen()`，其他文章子频道按 `realms` 构造 `AcWen(rids)` |
| `videos(page: int = 1, sortby: str \| None = None, duration: str \| None = None, datein: str \| None = None, obj: bool = True)` | `list \| None` | 仅 `ctype == 'videos'` 时可用（主频道视频列表不在本方法内）；参数非法抛 `ValueError`；响应缺少 fetch-stream 尾标抛 `WabbyWabbo`；`obj=True` 返回 `AcVideo` 列表，`False` 返回 dict 列表 |

`videos()` 参数可选值：

- `sortby`：`rankScore`（综合）、`createTime`、`viewCount`、`commentCount`、`bananaCount`、`danmakuCount`
- `duration`：`all`、`0,5`、`5,30`、`30,60`、`60,`
- `datein`：`default`（近三个月）、`20200101,20210101` 等年份区间、`,20100101`（更早）

### `ChannelBlock`

`acfunsdk.page.channel.ChannelBlock`。

```python
ChannelBlock(acer, raw_data: dict)
```

| 成员 | 类型/签名 | 说明 |
| --- | --- | --- |
| `raw_data` | `dict` | 区块原始数据 |
| `name` / `blockType` | `str` / 任意（property） | 区块名称与类型 |
| `list(obj: bool = True)` | `list \| None` | `obj=False` 返回原始 `content` 列表；`True` 返回 `BlockContent` 列表 |

### `BlockContent`

`acfunsdk.page.channel.BlockContent`。

```python
BlockContent(acer, raw_data: dict)
```

| 成员 | 类型/签名 | 说明 |
| --- | --- | --- |
| `raw_data` | `dict` | 内容块原始数据 |
| `blockId` / `name` / `keyname` / `contentCount` | 实例属性（property） | 区块 id、名称、`interfaceParameter`、内容数量 |
| `list(obj: bool = True)` | `list \| None` | `obj=False` 返回原始 `webContents`；`True` 按 `mediaType` 构造对象：0 视频、1 文章、2 番剧、4 UP、8 图片 |

---

## 搜索：AcSearch

`acfunsdk.page.search.AcSearch`。

```python
AcSearch(acer, keyword: str | None = None, s_type: str | None = None)
```

- 构造时请求热词接口；`keyword` 为 `None` 时尝试使用 `searchKeywords[0]['keyword']`，仍为空抛 `ValueError`；`s_type` 不在 `search_types` 中时回退为 `'complex'`。

| 成员 | 类型/签名 | 说明 |
| --- | --- | --- |
| `sort_type` | 类属性 `list` | `['相关', '最多观看', '最多评论', '最多收藏', '最新发布']`（`sortby` 1~5） |
| `search_types` | 类属性 `dict` | `{'complex': 'complex-list', 'video': 'video-list', 'user': 'user-list', 'article': 'article-list', 'bangumi': 'bangumi-list', 'album': 'album-list'}` |
| `keyword` / `search_type` / `hot_keywords` | 实例属性 | 关键词、搜索类型、热词接口返回 |
| `reqID` / `result_raw` / `result_obj` | 实例属性 | 请求序号、最近一次响应 JSON、解析树 |
| `referer` | `str`（property） | 搜索结果页 URL |
| `page(num=1, sortby: int = 1, channel_id: int = 0)` | `list` | 搜索一页；`sortby` 超出 1~5 回退为 1；响应缺少 fetch-stream 尾标抛 `WabbyWabbo`；按 DOM 返回 `AcVideo` / `AcArticle` / `AcAlbum` / `AcBangumi` / `AcUp` 列表（可能为空列表） |

---

## 排行：AcRank

`acfunsdk.page.rank.AcRank`。

```python
AcRank(acer, cid: int | None = None, sub_cid: int | None = None,
       limit: int = 50, date_range: Literal['DAY', 'THREE_DAYS', 'WEEK', None] = None)
```

| 成员 | 类型/签名 | 说明 |
| --- | --- | --- |
| `date_ranges` | 类属性 `list` | `['DAY', 'THREE_DAYS', 'WEEK']` |
| `cid` / `sub_cid` / `limit` / `date_range` / `raw_data` | 实例属性 | `cid`/`sub_cid` 非 `int` 时置为 `''`；`date_range` 非法时回退为 `'DAY'`；`raw_data` 为 `rankList` |
| `referer` | `str`（property） | 排行页 URL（`pcid`/`cid`/`range`） |
| `get_data()` | `None` | 请求排行接口；`result == 0` 时更新 `raw_data` |
| `channel()` | `AcChannel` | 对应频道 `AcChannel(sub_cid or cid)` |
| `contents()` | `list \| None` | `raw_data is None` 返回 `None`；否则把 `contentType` 为 2/3 的条目转为 `AcVideo`/`AcArticle` 列表 |
| `ups()` | `list[AcUp] \| None` | `raw_data is None` 返回 `None`；否则按 `userId` 构造 `AcUp` 列表 |

---

## 涂鸦：AcDoodle

`acfunsdk.page.doodle.AcDoodle`。

```python
AcDoodle(acer, doodle_id: str)
```

- `doodle_id` 末尾的 `.html` 会被去掉；构造时调用 `loading()`。

| 成员 | 类型/签名 | 说明 |
| --- | --- | --- |
| `doodle_id` / `doodle_title` / `raw_data` / `page_obj` | 实例属性 | 涂鸦 id、页面标题、解析后的 `__schema__`、页面解析树 |
| `doodle_bg` / `doodle_video` / `doodle_image` / `doodle_text` / `doodle_button` / `doodle_vote` | 实例属性 | 背景、视频、图片（按 offset-y 排序）、文本、按钮、投票组件数据 |
| `referer` | `str`（property） | `https://hd.acfun.cn/doodle/{id}.html` |
| `loading()` | `None` | 请求页面并解析 `__schema__`；缺少数据或 JSON 解析失败抛 `WabbyWabbo` |
| `vote_data()` | `dict \| None` | 无投票组件返回 `None`；否则请求投票数据，`result != 1` 抛 `WabbyWabbo` |
| `comment_feed(pcursor: str \| None = None)` | `dict \| None` | 获取涂鸦评论流；`result != 1` 抛 `WabbyWabbo`。依赖活动页面挂载的 `PcAcfunComment` 组件与 `zt.gifshow.com/rest/zt/comment/list` 接口；实测该接口当前返回 502（页面显示“获取评论信息失败”），且部分活动未挂载评论组件（页面无评论区） |

---

## acfunsdk.page.extra — 辅助类

### `AcLink`

```python
AcLink(acer, url, title=None)
```

| 成员 | 类型/签名 | 说明 |
| --- | --- | --- |
| `title` / `url` | `str \| None` / `str` | 链接标题与补全后的 URL（`url_complete`：`//` 补 `https:`，站内相对路径补主站域名） |
| `container()` | 页面对象 \| `None` | 调用 `acer.get(self.url)` 再次路由 |

### `AcImage`

```python
AcImage(acer, src, url=None, name=None)
```

| 成员 | 类型/签名 | 说明 |
| --- | --- | --- |
| `src` / `url` / `name` | `str` / `str \| None` / `str \| None` | 图片地址、点击跳转地址、名称（均经 `url_complete`） |
| `container()` | 页面对象 \| `None` | 调用 `acer.get(self.url)` |

### `AcHelp`

```python
AcHelp()
```

帮助中心；构造时调用 `loading()`，内部直接使用 `httpx.post(..., timeout=10)`（不经过 `Acer._request()`）。

| 成员 | 类型/签名 | 说明 |
| --- | --- | --- |
| `banner` | 类属性 `str` | 帮助页 banner 图片 URL |
| `category` / `hots` | 实例属性 | 分类字典（id → 分类）与常见问题分组 |
| `referer` | `str`（property） | `https://www.acfun.cn/about/help` |
| `loading()` | `None` | 拉取分类与热词；`result != 1` 抛 `WabbyWabbo` |
| `tab(parent_id: str)` | `list \| None` | 某分类下的问题列表；`parent_id` 不在 `category` 返回 `None`；`result != 1` 抛 `WabbyWabbo` |
| `get(question_id: str)` | `dict` | 问题详情；`result != 1` 抛 `WabbyWabbo` |

### `AcInfo`

`AcInfo` 只有类属性，没有实例方法，不发起网络请求：`referer`、`about`、`contact`、`agreement`、`privacy`、`children_privacy`、`children_guard`、`experience`、`limit`（每项为含 `url`、`title`、`subtilte` 等字段的说明字典）。

### `AcReport`

举报与反馈，全部为静态方法，内部直接使用 `httpx.post(..., timeout=10)`。

| 成员 | 类型/签名 | 说明 |
| --- | --- | --- |
| `referer` / `complaint_doc` / `email` | 类属性 `str` | 举报页 URL、举报申诉表下载地址、联系邮箱（源码中 `email` 为脱敏占位符） |
| `submit(url: str, rtype: str, rid: str, uid: str, crime: str, proof: str, description: str)` | `staticmethod -> bool` | 提交举报；`rtype` 须在 `(1, 2, 3, 4, 5, 6, 8, 10)`，`crime` 为 1~13 的编号（色情、血腥、暴力、猎奇、政治、辱骂、广告、挖坟、剧透、其他、话题不符、少儿不宜、未成年不良信息），`uid` 须为数字字符串，`url`/`proof`/`description` 至少 5 个字符，否则抛 `ValueError`；返回 `result == 0` |
| `feedback(title: str, content: str, tel: str)` | `staticmethod -> bool` | 提交反馈；`title`/`content` 至少 5 个字符，`tel` 须为 11 位，否则抛 `ValueError`；返回 `result == 0` |

### `AcAcademy`

阿普学院，全部为类属性与静态方法：

| 成员 | 类型/签名 | 说明 |
| --- | --- | --- |
| `referer` / `banner` / `background` / `question_image` / `answer_image` | 类属性 `str` | 页面与图片 URL |
| `acer_class` | 类属性 `list[dict]` | 萌新 UP 入门教程列表（`resourceType`、`resourceId`、`title`、`coverUrl`） |
| `acer_teacher()` | `staticmethod -> list \| None` | 请求教师列表接口，返回 `teacherList`（内部直接 `httpx.post`） |

### `AcDownload`

```python
AcDownload(acer)
```

| 成员 | 类型/签名 | 说明 |
| --- | --- | --- |
| `referer` | `str`（property） | `https://www.acfun.cn/app/` |
| `emots()` | `list[dict]` | 表情包下载列表（`title`、`url`、`details`） |
| `Android_apk()` | `str \| None` | Android 安装包地址（接口 `url`） |
| `iOS_link()` | `str` | iOS 下载链接（解析 app 页） |
| `LiveMate_win()` | `str` | 直播伴侣 Windows 下载链接 |
| `VirtualView_win()` | `tuple[str, str]` | 虚拟演播室 Windows 下载链接与 PSD 链接 |
| `FaceCatcher_win()` | `tuple[str, str]` | 人脸捕捉工具下载链接与 PSD 链接 |
| `emot_zips()` | `list[dict]` | 表情包 zip 列表（`url`、`filename`） |

### `AcLab`

```python
AcLab(acer)
```

| 成员 | 类型/签名 | 说明 |
| --- | --- | --- |
| `subjects` | `dict` | 实验室项目名 → 链接 |
| `history` | `list` | 历史条目（`date`/`title`/`des`，为 DOM 节点） |
| `screen_room` | `AcScreeningRoom` | 放映厅对象 |
| `page_obj` | `BeautifulSoup` | 实验室页面解析树 |
| `referer` | `str`（property） | `https://lab.acfun.cn` |
| `loading()` | `None` | 请求实验室页面并解析上述内容 |

### `AcScreeningRoom`

```python
AcScreeningRoom(acer)
```

| 成员 | 类型/签名 | 说明 |
| --- | --- | --- |
| `page_obj` / `raw_data` | `BeautifulSoup` / `dict` | 页面解析树与片单字典（按 key 索引） |
| `referer` | `str`（property） | `https://lab.acfun.cn/screening-room` |
| `loading()` | `None` | 请求放映厅页面并解析 `window.dataMap` |
| `get_video(key: str, num: int)` | `VideoItem` | 取某片单第 `num` 项；未知 `key` 抛 `KeyError`，序号越界抛 `IndexError` |

---

## acfunsdk.page.message — 消息

### `MyMessage`

`acfunsdk.page.message.MyMessage`（登录后通过 `acer.message` 访问）。

```python
MyMessage(acer)
```

| 成员 | 类型/签名 | 说明 |
| --- | --- | --- |
| `means` | 类属性 `dict` | 未读分类名称映射：`new_comment`、`at_notify`、`new_comment_like`、`new_gift`、`new_content_notify`、`new_system_notify` |
| `req_count` | 实例属性 | 请求序号计数 |
| `unread` | `dict \| None`（property） | 未读计数 `unReadCount`；未登录或接口 `result != 0` 返回 `None` |
| `reply(page: int = 1, obj: bool = False)` | `list` | 评论/回复消息；`obj=True` 返回 `ReplyMsg` 列表 |
| `like(page: int = 1, obj: bool = False)` | `list` | 点赞消息；`obj=True` 返回 `LikeMsg` 列表 |
| `at(page: int = 1, obj: bool = False)` | `list` | @ 我的消息；`obj=True` 返回 `AtMsg` 列表 |
| `gift(page: int = 1, obj: bool = False)` | `list` | 礼物消息；`obj=True` 返回 `GiftMsg` 列表 |
| `notice(page: int = 1, obj: bool = False)` | `list` | 站内公告；`obj=True` 返回 `NoticeMsg` 列表 |
| `system(page: int = 1, obj: bool = False)` | `list` | 系统通知；`obj=True` 返回 `SystemMsg` 列表 |

### `Message`

```python
Message(acer, **kwargs)
```

| 成员 | 类型/签名 | 说明 |
| --- | --- | --- |
| `raw_data` | `dict` | 构造时传入的全部关键字参数 |
| `raw_link` / `intro` / `create_at` | 实例属性 | `content_url`、`intro`、`create_at` |
| `whom` | `dict \| None` | 存在 `uid` 参数时为 `{'userId': uid, 'name': username}` |
| `user()` | `AcUp \| None` | `whom` 为 `None` 返回 `None`，否则 `acer.acfun.AcUp(whom['userId'])` |

### `ReplyMsg(Message)`

```python
ReplyMsg(acer, **kwargs)
```

| 成员 | 类型/签名 | 说明 |
| --- | --- | --- |
| `content_title` / `replied` / `content` / `ncid` / `username` | 实例属性 | 内容标题、被回复内容、回复正文、评论 id、发送者用户名 |
| `content_obj()` | 页面对象 \| `None` | `acer.get(raw_data['content_url'])` |
| `replay()` | `Comment \| None` | 取 `content_obj().comment()` 后按 `ncid` 查找被回复评论（方法名拼写为 `replay`） |

### `LikeMsg(ReplyMsg)` / `AtMsg(ReplyMsg)`

```python
LikeMsg(acer, **kwargs)
AtMsg(acer, **kwargs)
```

继承 `ReplyMsg` 的全部成员；`LikeMsg` 的 `replied` 为被点赞内容，`AtMsg` 使用 `raw_link`、`ncid`、`username`。

### `GiftMsg(Message)`

```python
GiftMsg(acer, **kwargs)
```

额外属性：`content_title`、`username`、`banana`（默认 0）。

### `NoticeMsg(Message)`

```python
NoticeMsg(acer, **kwargs)
```

额外属性：`content_title`。

### `SystemMsg(Message)`

```python
SystemMsg(acer, **kwargs)
```

额外属性：`classify`（默认 `None`）；`raw_data` 可能包含 `up`、`video`、`article` 等链接列表，用于 `__repr__` 生成关注/审核通过/收藏等提示。

---

## acfunsdk.page.acer — 账号模块

以下类在登录后由 `Acer._get_personal()` 实例化并挂在 `acer` 属性上；未登录时对应属性为 `None`。

### `MyFansClub`（`acer.fansclub`）

```python
MyFansClub(acer)
```

| 成员 | 类型/签名 | 说明 |
| --- | --- | --- |
| `referer` | `str`（property） | `https://www.acfun.cn/medallist` |
| `medal_list()` | `list \| None` | 我的守护团勋章列表 `medalList`；`result != 0` 抛 `WabbyWabbo` |
| `medal_info(uid: str \| int)` | `dict` | 指定主播的勋章信息；`result != 0` 抛 `WabbyWabbo` |
| `medal_wear(uid: str \| int, on_off: bool)` | `dict` | 佩戴（`True`）/卸下（`False`）勋章；`result != 0` 抛 `WabbyWabbo` |

### `MyFollow`（`acer.follow`）

```python
MyFollow(acer)
```

| 成员 | 类型/签名 | 说明 |
| --- | --- | --- |
| `referer` | `str`（property） | `https://www.acfun.cn/member/feeds/following` |
| `groups()` | `list \| None` | 关注分组列表；`result != 0` 返回 `None` |
| `group_add(name: str)` | `bool` | 新建分组（`action=4`） |
| `group_rename(gid: int \| str, name: str)` | `bool` | 重命名分组（`action=6`） |
| `group_remove(gid: int \| str)` | `bool` | 删除分组（`action=5`） |
| `add(uid, attention: bool \| None = None)` | `bool` | 关注；`attention=True` → `action=14`（特别关注），`False` → `action=15`（取消特别关注），`None` → `action=1` 普通关注 |
| `remove(uid)` | `bool` | 取消关注（`action=2`） |
| `my_fans(page: int = 1, limit: int = 10, obj: bool = False)` | `list \| None` | 粉丝列表；`obj=True` 返回 `AcUp` 列表；接口 `result != 0` 返回 `None` |

### `MyFavourite`（`acer.favourite`）

```python
MyFavourite(acer)
```

构造时调用 `video_groups()` 加载视频收藏夹。

| 成员 | 类型/签名 | 说明 |
| --- | --- | --- |
| `folders` / `default_fid` | `list` / 任意 | 收藏夹列表与默认收藏夹 id（第一个） |
| `referer` | `str`（property） | `https://www.acfun.cn/member/favourite` |
| `add(rtype: int, rid: str, fids: str \| None = None)` | `bool` | 收藏；`rtype` 为 `2` 时映射为 `9`（视频）；视频（`rtype==9`）会带 `addFolderIds`（默认 `default_fid`）；返回 `result == 0` |
| `cancel(rtype: int, rid: str, fids: str \| None = None)` | `bool` | 取消收藏；视频（`rtype=2`，接口类型 9）走 `favorite/resource/remove`（`delFolderIds`，为空时用 `default_fid`）；番剧/文章/合辑走 `unFavorite`（`resourceIds` + `resourceType`） |
| `video_groups()` | `list \| None` | 刷新视频收藏夹并更新 `folders`/`default_fid`；失败返回 `None` |
| `video_group_add(name: str)` | `bool` | 新建视频收藏夹 |
| `video_group_rename(fid: int \| str, name: str)` | `bool` | 重命名视频收藏夹 |
| `video_group_remove(fid: int \| str)` | `bool` | 删除视频收藏夹 |
| `video_list(fid: int \| str, page: int = 1, limit: int = 10)` | `list \| None` | 收藏夹内视频列表 `favoriteList`；失败返回 `None` |
| `article_list(page: int = 1, limit: int = 10)` | `list \| None` | 收藏的文章列表 |
| `bangumi_list(page: int = 1, limit: int = 10)` | `list \| None` | 收藏的番剧列表 |
| `album_list(page: int = 1, limit: int = 10)` | `list \| None` | 收藏的合辑列表 |

### `MyAlbum`（`acer.album`）

```python
MyAlbum(acer)
```

| 成员 | 类型/签名 | 说明 |
| --- | --- | --- |
| `referer` | `str`（property） | `https://www.acfun.cn/member/album` |
| `list(page: int = 1, size: int = 10)` | `dict` | 我的收藏合集列表；`result != 0` 抛 `WabbyWabbo` |
| `add(title: str, rtype: Literal[2, 3], cover: str, intro: str, status: Literal[1, 2])` | 任意 | 新建合集，返回 `arubamuId`；`result != 0` 抛 `WabbyWabbo` |
| `remove(album_id: str \| int)` | `bool` | 删除合集，返回 `result == 0` |
| `update(album_id: str \| int, title: str, rtype: Literal[2, 3], cover: str, intro: str, status: Literal[1, 2])` | `bool` | 修改合集，返回 `result == 0` |
| `get_contents(album_id: str \| int, page: int = 1, size: int = 10)` | `dict` | 合集内容；`result != 0` 抛 `WabbyWabbo` |
| `contents_add(album_id: str \| int, rtype: Literal[2, 3], rids: str \| list)` | `bool` | 添加内容；`rids` 可为逗号分隔字符串或列表；返回 `result == 0` |
| `contents_del(album_id: str \| int, rids: str \| list)` | `bool` | 移除内容；返回 `result == 0` |

### `MyContribute`（`acer.contribute`）

```python
MyContribute(acer)
```

| 成员 | 类型/签名 | 说明 |
| --- | --- | --- |
| `referer` | `str`（property） | `https://member.acfun.cn` |
| `my_articles(page: int = 1, status: str = 'all', sortby: str = 'recently', keyword: str \| None = None)` | `list \| None` | 我的文章；`status`：`all`/`passed`/`posting`/`returned`；`sortby`：`viwed`（源码拼写）/`banana`/`recently`；失败返回 `None` |
| `my_videos(page: int = 1, status: str = 'all', sortby: str = 'recently', keyword: str \| None = None)` | `list \| None` | 我的视频，参数同上 |
| `data_center(days: int = 1)` | `dict \| None` | 数据中心总览；`days < 1` 时按 1 处理；失败返回 `None` |
| `data_center_detail(rtype: str, days: int = 1, sortby: str = 'viewCount')` | `dict \| None` | 内容数据明细；`rtype`：`video`/`article`/`live`；`sortby`：`viewCount`/`commentCount`/`stowCount`/`shareCount`/`bananaCount`；非法值抛 `ValueError`；失败返回 `None` |
| `get_live_config()` | `dict` | 直播 OBS 配置（带 token 参数） |
| `post_article()` / `post_video()` | `None` | 占位方法，未实现 |

### `MyDanmaku`（`acer.danmaku`）

```python
MyDanmaku(acer)
```

| 成员 | 类型/签名 | 说明 |
| --- | --- | --- |
| `referer` | `str`（property） | `https://member.acfun.cn/inter-active/danmaku-manage` |
| `advance_config()` | `dict` | 高级弹幕配置；`result != 0` 抛 `WabbyWabbo` |
| `advance_setup(n: Literal['1', '2', '3', '4', 1, 2, 3, 4])` | `bool` | 设置高级弹幕权限：1 任何人、2 仅限粉丝、3 仅限互相关注、4 关闭；返回 `result == 0` |
| `forbidden_words()` | 任意 | 屏蔽词数据 `data`；`result != 0` 抛 `WabbyWabbo` |
| `forbidden_add(words: str)` | `bool` | 添加屏蔽词 |
| `forbidden_del(words: str)` | `bool` | 删除屏蔽词 |
| `advance_list(page: int = 1, ac_num: int \| str \| None = None, vid: int \| str \| None = None, search: str \| None = None)` | `dict` | 高级弹幕列表；`ac_num`→`dougaId`，`vid`→`videoId`，`search`→`danmakuText`；`result != 0` 抛 `WabbyWabbo` |
| `danmaku_list(page: int = 1, ac_num: int \| str \| None = None, vid: int \| str \| None = None, search: str \| None = None)` | `dict` | 普通弹幕列表；参数同上；`result != 0` 抛 `WabbyWabbo` |
| `danmaku_protect(ac_num: int \| str, danmaku_id: int \| str, on_off: bool = True)` | `dict` | 保护/取消保护弹幕（`rank` 9/5）；仅 UP 主自有视频可调整弹幕级别；成功返回 dict，失败（含 `errMsg` 结构）抛带错误码与信息的 `WabbyWabbo`（无权限时服务端返回 `128014`） |
| `danmaku_del(danmaku_ids: int \| str)` | `dict` | 删除弹幕（`danmakuIdList`）；成功返回 dict，失败（含 `errMsg` 结构）抛带错误码与信息的 `WabbyWabbo` |

### `BananaMall`（`acer.bananamall`）

```python
BananaMall(acer)
```

| 成员 | 类型/签名 | 说明 |
| --- | --- | --- |
| `referer` | `str`（property） | `https://www.acfun.cn/member/mall` |
| `shop_list(page: int = 1, size: int = 30, stype: Literal[1, 2, 3] = 1, asc: bool = False)` | `dict` | 商城列表；`result != 0` 抛 `WabbyWabbo` |
| `my_items(page: int = 1, size: int = 30)` | `dict` | 我的商品；`result != 0` 抛 `WabbyWabbo` |
| `set_item(pid: int, on_off: bool = True)` | `bool` | 上架/下架商品；返回 `result == 0` |
| `my_orders()` | 不返回 | 当前直接抛 `PermissionError('接口未知：缺少足够样本获取翻页接口请求')` |

## App 接口：AcApp（`acer.app`）

`acfunsdk.app.AcApp`，通过 `acer.app` 访问；覆盖**匿名只读 P0/P1 + 登录态只读查询（P2，含钱包查询）**，方法返回 App 接口原始 JSON（`dict`/`list`）。请求自动附带 `https://api-new.app.acfun.cn` 公共 query 与 App headers；HTTP 非 200 抛 `AcExploded`，`result != 0` 抛 `WabbyWabbo`。写操作、系统推送、充值/支付等见 `docs/plans/20261230-app-feature-catalog.md`。钱包与 `comment/list` 等需要 `sign` 的接口当前可能返回 `result=105001`。

```python
from acfunsdk import Acer

with Acer() as acer:
    print(acer.app.nav_bar())
    print(acer.app.selection_feed(count=10))
    print(acer.app.douga_info(4741185))
    print(acer.app.new_danmaku_list(6430725))  # videoId, resourceType=9
    print(acer.app.search_video('猫'))
```

**P0（已验证匿名只读）**

| 方法 | 接口 |
| --- | --- |
| `nav_bar()` | `GET /rest/app/configuration/navigationBar` |
| `search_recommend()` | `GET /rest/app/search/recommend` |
| `selection(mkey=None)` | `GET /rest/app/selection` |
| `selection_feed(pcursor='', count=10, ext_params=None, mkey=None)` | `POST /rest/app/selection/feed` |
| `discovery_tags(pcursor='', resource_count_per_tag=3)` | `POST /rest/app/discovery/feed/tags` |
| `douga_info(douga_id, mkey=None, video_id=None)` | `GET /rest/app/douga/info` |
| `video(douga_id, data=None)` | 复用现有 `AcVideo`：未传 `data` 时调用 `douga_info` 并返回 `AcVideo` 对象（预填 App 数据，不再回源 Web 详情页覆盖） |
| `danmaku(video_id, parent=None, count=200, enable_advanced=True, sort_type=1, asc=False, max_pages=10)` | 复用现有 `AcDanmaku`：自动分页调用 `new_danmaku_list` 并返回弹幕集合 |
| `search_video(keyword, request_id=None, sort_type=1, channel_id=None, pcursor='', mkey=None, arubamu_id=None)` | `GET /rest/app/search/video` |
| `new_danmaku_list(resource_id, resource_type=9, enable_advanced=True, pcursor='', count=20, sort_type=1, asc=False)` | `POST /rest/app/new-danmaku/list`；`resource_id` 为视频 `videoId`（分 P id），`resource_type=9` |

**P1（匿名只读）**

| 分类 | 方法 |
| --- | --- |
| 首页/发现 | `discovery_resources`、`tag_feed`、`feed_profile`、`feed_hot_bangumi`、`feed_related_general`、`feed_square`、`tag_recommend`、`tag_categories`、`tag_resources`、`operations` |
| 频道/文章 | `channel_all`、`channel_second_level`、`channel_resources`、`article_channel_home`、`article_channel_search`、`article_channel_reco`、`article_info`（`ac` 前缀会自动剥离） |
| 视频/播放 | `play_m3u8_v2`、`play_mp4` |
| 弹幕 | `new_danmaku_poll`、`new_danmaku_poll_by_position`、`new_danmaku_preload` |
| 番剧 | `new_bangumi_detail`、`new_bangumi_list`、`new_bangumi_index`、`new_bangumi_item_list`、`new_bangumi_schedule` |
| 用户/排行 | `user_info`、`rank_condition`、`rank_channel`、`rank_hot`、`rank_banana`、`rank_young_star` |
| 搜索 | `search_complex`、`search_user`、`search_article`、`search_bgm`、`search_album`、`search_tag`、`search_suggest`、`search_recommend_resource` |
| 直播观看 | `live_info`、`live_tab_list`、`live_channel`、`live_schedule_list` |

**登录态查询（P2，需登录）**

| 分类 | 方法 |
| --- | --- |
| 用户/消息 | `personal_info`、`message_load(type=1, pcursor='')`、`message_clear`、`message_config(mkey=None)`、`clock(access_token=None)` |
| 历史/稍后再看 | `history_list(pcursor='', resource_types=None)`、`later_list(pcursor='', count=20)` |
| 任务/标签 | `task_panel`、`task_completion`、`tag_stow_list(pcursor='', count=20)` |
| 钱包查询 | `wallet_balance`、`wallet_coupons`、`wallet_coupon_records(status=0, pcursor='')`、`wallet_pay_records(type=0, pcursor='')`、`wallet_deposit_products`、`wallet_deposit_gifts`、`wallet_reward_card_info(resource_id, resource_type=2, position='')` |
| 关注/追番 feed | `favorite_bangumi_feed(...)`、`follow_feed(...)`、`follow_douga_feed(...)` |
| 关注/粉丝团 | `relation_groups`、`relation_follows(to_user_id='', pcursor='', count=20, action=0, page=None, group_id=None)`、`relation_is_following(to_user_ids)`、`relation_followings_with_groups`、`relation_specify_group(to_user_id)`、`fansclub_medal_list(uper_id)`、`fansclub_medal_detail(uper_id)`、`fansclub_medal_extra_info(uper_id)`、`fansclub_user_info(user_id)`、`fansclub_live_medal_info(uper_id)` |
| 收藏/专辑/稿件 | `favorite_folders(resource_id=None)`、`favorite_folder_info(folder_id)`、`favorite_douga_list(cursor='', count=20)`、`favorite_article_list(cursor='', count=20)`、`favorite_album_list(cursor='', count=20)`、`favorite_bangumi_list(cursor='', count=20)`、`favorite_is_favorite(resource_ids, resource_type=2)`、`arubamu_get_by_id(arubamu_id)`、`arubamu_content_list(arubamu_id, page=1, size=20)`、`arubamu_my_list(page=1, size=20)`、`manage_video_list(douga_id='')`、`manage_douga_list` |

其他：

- `raw(method, path, params=None, data=None, check=True)`：直接调用尚未封装的 App 接口，`path` 必须以 `/` 开头。
- `AsyncAcer.app`：返回同步 facade 的 `AcApp`（方法为同步调用）。
- 评论列表 `comment/list` 暂未封装：匿名与当前登录态请求均返回 `result=105001`，待解决 App `sign` 后再补；Web 端评论仍用 `AcComment`。
- 钱包查询接口已封装，但当前未带 App `sign` 时同样返回 `result=105001`，待后续补充签名能力。

---

## acfunsdk.saver — 保存、资料库与本地浏览

`acfunsdk.saver` 为懒加载子包：`import acfunsdk` 不导入它；首次访问 `acer.saver`（或 `save_all()`）时加载。

```python
from acfunsdk import Acer
from acfunsdk.saver import AcSaver, SaverConfig, SaveResult

acer = Acer(saver_path=r"D:/acfun-save", saver_config=SaverConfig(quality="1080P"))
video = acer.get("https://www.acfun.cn/v/ac4741185")
result = video.save_all(force=False)   # SaveResult
acer.saver.serve(port=666, background=True)
acer.saver.sync_web()                  # 按 manifest 下载/校验 acsaver-ui 前端
acer.saver.rebuild_index()
acer.saver.verify()
acer.close()
```

- `Acer(saver_path=..., saver_config=...)`：`saver_path`/`acsaver_path` 指向不同目录抛 `ValueError`；构造时不导入 saver、不做 I/O；首次访问 `acer.saver` 时创建目录、拒绝旧布局并懒加载。`acer.saver`/`acer.acsaver` 未配置时为 `None`。
- 页面对象：`AcVideo`/`AcBangumi`/`AcArticle`/`AcMoment`/`AcLiveUp` 提供 `save_all(force=False)`；`AcUp` 提供 `save_all(include_contributions=True, force=False)`。未配置抛 `RuntimeError`，部分分P失败抛 `SavePartialError`（含 `.result`）。
- `AcSaver`：`get(url)`、`resource(rtype, rid)`、`get_saver(obj)`、`serve(port=666, *, background=False)`、`shutdown()`、`close()`、`sync_web(manifest_url=None, manifest_sha256=None)`、`rebuild_index()`、`verify()`。`get_saver` 对不支持的 album/doodle 返回 `None`。
- `SaverConfig`：`quality`、`ffmpeg`、`web_path`、`web_manifest_url`、`web_manifest_sha256`、`include_video`、`include_comments`、`include_danmaku`、`include_scenes`、`timeout`、`retries`。
- 异常：`SaverError` 基类；`SaverConfigError`、`FfmpegNotFoundError`、`DownloadError`、`SavePartialError`、`WebAssetsError`。
- 数据契约、JSON Schema 与 fixture 见 `docs/saver-data-contract.md`、`docs/saver-contract/schemas/`、`tests/fixtures/saver_contract/`。
- CLI：`python -m acfunsdk.saver download|serve|migrate|record-live|log-danmaku|rebuild-index|verify|sync-web`。

## acfunsdk.ws — WebSocket

WS 能力位于独立子包 `acfunsdk.ws`，默认安装即可使用；`import acfunsdk` 不会加载 WS 依赖。直播发送弹幕/点赞/送礼仍走 HTTP。

### `AcLiveUp.watch(...)` / `AcLiveRoom`

`AcLiveRoom`（`acfunsdk.ws.AcLiveRoom`）是直播主入口，由 `AcLiveUp.watch()` 创建；也可直接构造或通过 `enter_room(uid)` 使用旧版阻塞入口。

- 构造参数支持 `ws_links`、`origin`、`user_agent`、`cookie`、`on_event`、`max_reconnect_attempts`、`max_queue_size`、`reconnect_delay`、`transport_factory` 等。`origin` 默认取 `AcSource.websocket_origin`，`user_agent: str | None = None` 默认取 `AcSource.websocket_user_agent`，均透传到 WS 握手；`cookie` 可选透传 WS 握手 Cookie；握手只发送单个 `Origin` 头。
- `max_reconnect_attempts=0` 表示不限制重连次数（直播与 IM 统一；IM 默认 5）。
- `events()` 是普通方法：调用时若已设置 `on_event` 立即抛 `ValueError`；否则返回迭代器。正常关闭/直播结束（`LIVE_CLOSED`/`LIVE_BANNED`/ticket 耗尽/主动 `close()`）迭代器正常结束；不可恢复错误（重连耗尽、登录被拒/禁用等）会先产出 `error`/`status` 事件，再抛出对应 WS 异常（`WSConnectionError`/`WSRemoteError`/`WSProtocolError`）。`on_event` 模式下错误只通过 `error`/`status` 事件回调呈现。

| 成员 | 类型/签名 | 说明 |
| --- | --- | --- |
| `start(timeout=None)` | `AcLiveRoom` | 连接、注册并进房，等待 EnterRoomAck；未开播/无票抛 `RuntimeError`，连接/协议失败抛 WS 异常 |
| `events()` | `Iterator[LiveEvent]` | 普通方法，逐条产出直播事件；设置 `on_event` 时调用立即抛 `ValueError`；正常关闭/直播结束时正常结束；不可恢复错误先产出 `error`/`status` 事件再抛对应 WS 异常 |
| `close()` | `None` | 停止心跳，尽力发送 UserExit/Unregister 并释放连接；主动关闭使 `events()` 正常结束 |
| `join(timeout=None)` | `bool` | 等待会话关闭 |
| `connected` / `is_open` | `bool`（property） | 注册完成 / EnterRoomAck 已收到且未关闭 |
| `dropped_events` | `int`（property） | 队列上限导致的丢弃数 |
| `enter_room(uid)` | `bool` | 旧版兼容入口：加载直播间、启动并阻塞运行 |
| `reader(seq_id, command, result)` / `output(seq_id, command, result)` | `None` | 旧版兼容回调；`reader` 会被调用（旧命令格式），默认把 `LivePush.*` 转发给 `output`；子类可覆盖 |

`LiveEvent`：`kind`（`action`/`state`/`notify`/`status`/`error`/`raw`）、`signal`、`payload`（解析后的 dict 或 `None`）、`raw_data`、`received_at`、`message_type`；`signal_path` 返回完整 signal 路径。

### `AcLiveReader` / `AcLiveScreen` / `AcLiveDanmaku`

| 类 | 说明 |
| --- | --- |
| `AcLiveReader(**config)` | 旧版文本格式化器；支持 `filters`、`output_temp`、`type_name`、`time_tans`、`userid_only`、`gift`；实例状态隔离 |
| `AcLiveScreen(acer, ws_links=None, ...)` | 旧版屏幕输出：`enter_room(uid, msg_temp=None, filters=None)`、`display(data)` |
| `AcLiveDanmaku(acer, ws_links=None, ...)` | 旧版评论落盘：`enter_room(uid, log_path)`，文件名 `{uid}_{createTime}.log` |

### `AcFun.AcIM(...)` / `AcIM`

`AcIM`（`acfunsdk.ws.AcIM`）需要登录；`acer.acfun.AcIM()` 未登录抛 `NotInCar`。注册后自动发送 `ClientConfigGet + Message.Session` 并缓存会话。

> 验证状态（2026-12-30）：IM 的 6 个方法已用真实登录态验证。`Message.Send` 的真实响应为 `SendMessageResponse`（`clientSeqId`/`messageTimestamp`/`seqId`/`content` 等），`send_text`/`send_image` 返回该 dict；`pull_messages` 请使用会话的 `maxSeqId` 作为 `max_seq`（`maxSeq=0` 时服务端可能返回 `20001` 参数错误）。

- 构造参数支持 `ws_links`、`origin`、`user_agent`、`cookie`、`on_event`、`max_reconnect_attempts`（默认 5）、`max_queue_size`、`image_uploader` 等；`user_agent: str | None = None` 默认取 `AcSource.websocket_user_agent` 并透传到 WS 握手 `User-Agent`，`origin` 默认取 `AcSource.websocket_origin`；`max_reconnect_attempts=0` 表示不限制重连次数。
- `events()` 是普通方法：调用时若已设置 `on_event` 立即抛 `ValueError`；否则返回迭代器。正常关闭/终态迭代器正常结束；不可恢复错误（重连耗尽、登录被拒/禁用等）会先产出 `error`/`status` 事件，再抛出对应 WS 异常（`WSConnectionError`/`WSRemoteError`/`WSProtocolError`）。`on_event` 模式下错误只通过 `error`/`status` 事件回调呈现。
- `AcIM.reader` 兼容回调在独立线程执行，第三参为业务 dict。

| 成员 | 类型/签名 | 说明 |
| --- | --- | --- |
| `get_sessions(refresh=False)` | `dict` | 获取私信会话列表；未启动时自动注册；已就绪返回缓存，`refresh=True` 强制重新请求；旧名 `im_get_sessions()` |
| `open_session(uid)` | `dict` | 创建/打开与指定用户的会话；旧名 `im_session_start(uid)` |
| `close_session(uid)` | `bool` | 关闭会话；旧名 `im_session_close(uid)` |
| `pull_messages(uid, min_seq, max_seq, count=20)` | `dict` | 拉取历史私信，默认 `count=20`；旧名 `im_pull_message(...)`（默认 `count=10`） |
| `send_text(uid, content)` | `dict` | 发送文本私信，返回 `SendMessageResponse` dict（`clientSeqId`/`messageTimestamp`/`seqId`/`content` 等）；旧名 `im_send(uid, content)` |
| `send_image(uid, image_data)` | `dict` | 上传并发送图片私信，返回 `SendMessageResponse` dict；旧名 `im_send_image(uid, image_data)` |
| `events()` | `Iterator[IMEvent]` | 普通方法，逐条产出推送/状态/错误事件；设置 `on_event` 时调用立即抛 `ValueError`；正常关闭/终态正常结束；不可恢复错误先产出 `error`/`status` 事件再抛对应 WS 异常 |
| `ready` / `sessions` / `status` / `connected` | property | 首次会话列表是否到达 / 最近会话列表 / 当前状态 / 注册状态 |
| `start(timeout=None)` / `close()` | `AcIM` / `None` | 启动并等待注册 / 关闭并释放连接 |

`IMEvent`：`command`、`seq_id`、`payload`、`raw_data`、`received_at`。`payload` 中的 `text`/`image` 为按 contentType 解码的结果；无法解码时保留 `content_raw`（base64）。

### 底层与异常

`AcWebSocket(acer, ws_links=None, origin=None, role='live', **kwargs)` 保留 `run()`（阻塞）、`close()`、`restart()`、`task()`、`ans_task()`、`reader()` 兼容入口。`run()` 运行期间周期发送 `Basic.KeepAlive` 保活；`reader` 收到旧版业务 dict/list（`Basic.Register`、`LiveCmd.*`、`LivePush.*` 等），`tasks`/`commands` 保留旧结构，`protos.client_config` 可用。`AcWebSocket`/`AcIM` 的兼容回调在独立线程执行。

`ProtosMaker` 保留全部旧 Request 方法（`BasicRegister_Request`、`KeepAlive_Request`、`ZtLiveCsEnterRoom_Request`、`MessagePullOld_Request` 等），并提供 `PushAck_Request(header_seq_id)`；兼容旧构造 `ProtosMaker(acer, task_callback)` 与旧调用方式：`MessagePullOld_Request(..., minSeq=, maxSeq=)`、无参 `ZtLiveCsHeartbeat_Request()`、两参 `ZtLiveInteractive_CsCmd(cmd, payload)`、`MessageImage_Request(uid, image_data)`（需设置 `image_uploader` 或走新三参）、`ZtLiveCsEnterRoom_Request(room)`（默认取 `room.tickets[0]`）。`decode()` 修复 `CsCmdAck.errorCode` 与 gzip 完整性检查；gzip 解压严格校验流完整性（截断/缺 CRC/尾随垃圾/多成员按规范处理），仍保留 8 MiB 上限。

`AcSource.websocket_links` 现为 3 个 `kuaishouzt` 地址（`ws1`/`ws2`/`ws3`，均带尾斜杠）；原 `kwaizt` 地址移入 `AcSource.websocket_fallback_links` 并作为默认回退。`AcSource.websocket_origin` / `AcSource.websocket_user_agent` 常量实际生效，并可被 `AcLiveUp.watch()`、`AcLiveRoom`、`AcIM`、`AcWebSocket` 的 `origin` / `user_agent` 参数覆盖。

WS 异常沿用现有异常语义：`WSConnectionError`/`WSClosed`/`WSTimeoutError` 继承 `AcExploded`；`WSProtocolError`/`WSRemoteError` 继承 `WabbyWabbo`。`WSRemoteError` 额外带 `code`、`command`、`seq_id`。

---

## acfunsdk.exceptions — 异常

`acfunsdk/exceptions.py` 的 `__all__`：`need_login`、`not_404`、`AcExploded`、`NotInCar`、`ShuiNi`、`NiShuiA`、`LuanJiangHua`、`WabbyWabbo`。

| 异常 | 基类 | 构造签名 | 属性 | 说明 |
| --- | --- | --- | --- | --- |
| `AcExploded` | `ConnectionError` | `AcExploded(message: str, url: str = None, status_code: int = None)` | `url`、`status_code` | 阿禅爆炸：网络请求失败/超时，或接口 HTTP 状态异常（`Acer._request()` 重试耗尽后抛出；部分接口非 200 也直接抛出） |
| `NotInCar` | `PermissionError` | `NotInCar(message: str = '先登录啊！')` | — | 没上车：未登录时调用 `@need_login` 方法 |
| `ShuiNi` | `FileNotFoundError` | `ShuiNi(message: str = '水逆 (你想要的并不存在)', resource_id: str = None)` | `resource_id` | 水逆：内容不存在（404），`@not_404` 装饰的方法抛出 |
| `NiShuiA` | `PermissionError` | 继承基类构造 | — | 你谁啊：非本人无权操作；当前 SDK 代码中已定义但未直接抛出 |
| `LuanJiangHua` | `ConnectionRefusedError` | 继承基类构造 | — | 乱讲话：401 被服务器拒绝；当前 SDK 代码中已定义但未直接抛出 |
| `WabbyWabbo` | `ValueError` | 继承基类构造 | — | 歪比巴卜：数据格式已变更、页面/接口解析失败、接口 `result` 非预期、`tokens` 缺少字段、Cookie 格式错误等 |

**装饰器**：

| 装饰器 | 说明 |
| --- | --- |
| `need_login(f)` | 包装方法：若 `self.is_logined` 为 `False`（无 `is_logined` 时取 `self.acer`），抛 `NotInCar`；用于 `Acer` 与页面对象 |
| `not_404(f)` | 包装方法/属性：若 `self.is_404` 为 `True`，抛 `ShuiNi`；用于 `AcDetail` 及其子类成员 |

```python
from acfunsdk.exceptions import (
    AcExploded, NotInCar, ShuiNi, NiShuiA, LuanJiangHua, WabbyWabbo,
)

try:
    ...
except AcExploded as e:
    print(e, e.url, e.status_code)
except NotInCar as e:
    print('需要登录:', e)
except ShuiNi as e:
    print('内容不存在:', e, e.resource_id)
except WabbyWabbo as e:
    print('解析失败:', e)
```
