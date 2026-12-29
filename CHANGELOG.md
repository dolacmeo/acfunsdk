# Changelog

本项目的所有重要变更都会记录在此文件中。

格式参考 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)，
版本号遵循 [语义化版本](https://semver.org/lang/zh-CN/)。

## [Unreleased]

## [0.10.0] - 2026-12-30

### Added

- 新增 `acfunsdk.ws` 独立子包，完整整合 `acfunsdk-ws` 的直播 WebSocket 与私信 WebSocket 能力；默认安装即包含，不再需要单独安装 `acfunsdk-ws`。
- 直播：`AcLiveUp.watch()` 返回 `AcLiveRoom`，支持 `events()` 事件流、`on_event` 回调、评论日志 `log_path`、心跳、重连、ticket 轮换；保留 `AcLiveScreen`、`AcLiveDanmaku`、`AcLiveReader` 旧入口。
- 私信：`AcFun.AcIM()` 返回 `AcIM`，支持会话列表、创建/关闭会话、历史消息、发送文本/图片、`Push.Message` 与未处理推送事件；旧 `im_*` 方法名保留为兼容别名。
- 新增 `LiveEvent`、`IMEvent`、`AcWebSocket`、`ProtosMaker` 及 WS 异常；底层帧/AES/Protobuf 编解码与最新 `AcFunDanmaku v3.0.0` 的 493 个 proto 对齐。
- 新增离线 WS 测试（codec、live、IM、公共入口、风格/懒加载）与 `docs/ws-style-guide.md`、模块模板。

### Changed

- 直播 WebSocket 端点更新为 `ws1/ws2/ws3.kuaishouzt.com`，Origin 为 `https://live.acfun.cn`，User-Agent 为 `kuaishou 1.9.0.200`；关闭 WebSocket 层 ping，改用协议心跳。
- `AcSource.websocket_links` 同步最新端点；新增 `websocket_origin`、`websocket_user_agent` 常量。
- `Acer.close()` / `logout()` 会联动关闭由 `AcLiveUp.watch()` / `AcFun.AcIM()` 创建的活跃 WS 会话。
- 核心依赖新增 `websocket-client`、`pycryptodome`、`protobuf`、`filetype`；开发依赖新增 `grpcio-tools`；CI 构建导入检查扩展到 Python 3.10–3.14。

### Fixed

- 修复旧 WS 实现中访客/字符串 `uid` 未转 `int`、类级共享状态、阻塞心跳、Push Ack 使用新 seqId 等问题。
- 按最新参考修复 `RegisterResponse` 字段 11 解析、`ImcMessageType` 新值、直播 `uint64/uint32` 字段与 `Push.Sesssion` 等未处理推送。
- 公开 API 沿用现有 SDK 描述式风格：中文 docstring、`AcExploded`/`TingBuDong`/`NotInCar` 异常语义、`raw_data` 命名与懒加载边界。

## [0.9.9] - 2026-12-29

### Fixed

- 修复 `acfunsdk/page/utils.py` 缺少 `resource_type_map`、`AcExploded` 导入导致的 `NameError`。
- 修复 `AcDetail` 及其子类（`AcVideo`、`AcArticle`、`AcAlbum`、`AcBangumi`、`AcMoment`、`AcLiveUp` 等）构造器不支持 `data` 参数的问题，支持从已有数据直接构造对象。
- 修复 `AcUp` 的 `uid` 未统一转换为 `int` 导致的接口参数与比较问题。
- 修复 `AcChannel` 主频道 `nav_data` 误用 `parent_data` 的问题。
- 修复 `AcFun.get()` 路由：支持移动端分享链接（`m.acfun.cn/v/?ac=...`、`m.acfun.cn/live/detail/...`）、多 P 链接（`ac123_2`）、带 query/fragment 的链接，以及番剧 `_36188_` 后缀解析。
- 修复 `AcFun.get_async()` 与 `Acer.get_async()` 的异步实现：改为 `asyncio.to_thread()` 包装同步 `get()`，不阻塞事件循环。
- 修复 `AcReport` 传入整数 `uid` 时 `.isdigit()` 报错的问题（统一转为字符串）。
- 修复 `Danmaku.report()` 调用错误接口的问题（`danmaku_block_delete` → `danmaku_report`）。
- 修复 `Acer.history_del_all()` 调用错误接口的问题（`history` → `history_del_all`）。
- 修复 `AcUp.follow_add()` / `follow_remove()` 调用不存在的 `acer.follow_add` / `acer.follow_remove` 的问题（改为 `acer.follow.add` / `acer.follow.remove`）。
- 修复类级可变默认值（`list` / `dict`）在实例间共享的问题，涉及 `AcDetail`、`AcAlbum`、`AcWen`、`AcBangumiList`、`AcChannel`、`AcComment`、`AcDanmaku`、`Danmaku`、`AcIndex`、`AcLive`、`LiveItem`、`AcLiveUp`、`AcSearch`、`MyMoment`、`Comment`、`AcDoodle`、`AcLab` 等。
- 修复页面与接口解析容错：`AcDetail.loading()` 解析失败抛出 `TingBuDong`；`VideoItem.m3u8_url()` 缺少播放数据或清晰度时兜底并抛出 `TingBuDong`；`AcBangumiList`、`AcIndex`、`AcVideo.recommends()`、`AcComment`、`AcMoment.source_describe()`、`AcDoodle` 等增加空值与缺字段保护。
- 修复 `AcSearch` 的 `sortby` 范围判断（`1 > sortby > 5` → `not (1 <= sortby <= 5)`）。
- 修复 `AcLiveUp` 未开播时的保护：`title`、`push_danmaku()`、`like()`、`gift_list()`、`send_gift()` 在 `live is None` 或未开播时安全返回。
- 修复 `AcLiveUp.send_gift()` 礼物类型映射越界问题（列表下标改为字典 `.get()`）。
- 修复消息模块：`Message.user` 使用 `whom['userId']`；`ReplyMsg.content` 重命名为 `content_obj` 避免与属性冲突；`MyMessage.reply/like/at/gift/notice/system` 构造消息对象时传入 `self.acer` 而非 `self`。
- 修复 `need_login` / `not_404` 装饰器对 `Acer` 与页面对象的判断，避免缺少 `acer` 属性或 `is_404` 属性时出错。
- 修复 `Acer.logout()` 关闭旧 client 并重建、清理状态；`Acer.loading()` 对 Cookie 文件缺失或格式错误给出明确异常；`Acer.update_token()` 缺少 token 字段时抛出 `TingBuDong`。
- 修复 `Acer._get_personal()` 的异常链（`raise ... from e`），并仅在 `auto_signin=True` 时自动签到。
- 修复 `AcUp`、`AcRank`、`AcSearch`、`AcIndex`、`AcChannel` 等直接构造页面对象，避免错误调用 `acer.acfun.AcVideo(...)` 等。
- 修复 `AcArticle`、`AcVideo`、`AcMoment`、`AcUp` 的 `__repr__` 在 404 或空值场景下的异常。
- 修复 `AcFun.get()` 中 `cdn_domain` 为空时的成员判断；`AcFun.resource()` 缺少 `resource_type_map` 导入的问题。
- 全模块请求统一改走 `Acer._request()`：GET 按 `retries` 重试（网络异常/5xx），网络异常统一映射为 `AcExploded`，POST 不重试；`AcDoodle` 与涂鸦短链不再直接使用 `httpx.get`。
- `AcHelp`、`AcReport`、`AcAcademy` 的静态 `httpx.post` 保留并补充 `timeout=10`。
- 修复 `AcFun.get()` 对涂鸦短链（`hd.acfun.cn/s/...`）在 `follow_redirects=True` 下被自动跟随、`Location` 取不到而返回 `AcLink` 的回归：该请求改为 `follow_redirects=False`。
- `AcDetail.parse_page_text()`：JSON 解析失败与 `ssrContext` 非 dict 统一抛 `TingBuDong`。
- `Acer._request()` GET 重试加入退避（0.5s 起、上限 2s）；`Acer.loading()` 的异常捕获收窄；`login()` 写 Cookie 前自动创建 `cookie_dir`。
- `AsyncAcer`：用 `Acer._from_parts()` 构造同步 facade（不再重复发初始化请求）、`get()` 补齐 `page_text`/`page_obj`/`pagelets`、`danmaku()` 分页取全量、支持移动端分享链接归一化、`_ensure_init()` 校验响应、新增 `acfun` 属性。
- `AcFun.cdn_domain` 注解修正为 `list | None` 并用 `or []` 缓存空结果；`_` 后缀截断只对 video/bangumi 生效。
- 修复 `AcUp.report()` 与 `Comment.report()` 调用 `AcReport.submit(url, rtype, rid, uid, ...)` 时 `rtype`/`rid` 参数顺序颠倒的问题。
- 修复 `AcFun.resource(6, rid)` 因 `AcComment` 需要 `(rtype, rid)` 而抛 `TypeError`：现在抛明确的 `ValueError` 并提示改用 `AcComment(rtype, rid)`。
- `VideoItem.m3u8_url()` 返回类型注解修正为 `tuple | dict | None`。
- 修复 `AcLiveUp.title` 对 `data` 预填对象（如 `AcLive.list(obj=True)`）恒返回 `未开播` 的回归：未加载 `live` 时返回预填的 `title`。
- `AcLiveUp.AcUp` 改为惰性属性（首次访问 `AcUp`/`up()` 才请求 `userInfo`）；`AcUp(..., up_data=...)` 传入 `up_data` 时不再请求 `userInfo`。
- `AcDetail._comment()` 现在把自身作为 `main` 传给 `AcComment`（`AcFun.AcComment(rtype, rid, main=None)` 透传），`video.comment()` 不再重复拉主页面。
- 新增 `AcDetail._ensure_loaded()`：`data` 预填对象在调用 `AcVideo.video()`、`AcBangumi.video()`、`AcArticle.recommends()` 等需要完整页面的方法时自动补拉页面。
- 修正 `Acer.login()` 的 docstring（Cookie 是简单编码，非加密）。
- 修复 `Comment.like()`/`unlike()` 在 `isLiked` 缺失（None）时直接返回 True 不发请求的问题。
- 修复 `AcBangumi`/`AcAlbum` 的 `view_count`/`like_count`/`stow_count` 等计数属性恒为 0 的问题（按实际嵌套数据取值）。
- `AcDetail.up()` 按 uid 缓存 `AcUp` 对象，避免重复请求 `userInfo`。
- `get_all_comments()` / `get_all_floors()` 新增 `max_pages` 参数并说明 `limit` 为页数（兼容旧参数）；翻页/点赞等待间隔改由 `Acer.interval` 控制（`rate_sleep`）。
- `Acer._request()` 对 429 也重试（支持 `Retry-After`）。
- 修复 `Acer.logout()` 重建客户端时丢失 `_from_parts()` 客户端配置（`trust_env`、超时、重定向、请求头）的问题，并在重建失败时仍关闭旧 client、清理会话状态。
- 修复 `AcComment.get_all_floors()` 多拉一页的边界错误与首页错误码未校验；`get_all_comments()` 对缺失/异常的 `curPage`/`totalPage` 做防御，避免死循环；子评论翻页兼容缺失字段。
- 修复 `AcDetail.favorite()`、`AcUp.follow_add()` / `follow_remove()` 在访客态未抛出 `NotInCar` 而是访问空模块报错的问题。
- 修复 `AcDetail.parse_page_text()` 对非 dict JSON 的校验；`AcDetail.report()` 对无作者资源（如番剧）的 uid 兜底为 `0`。
- 修复 `AsyncAcer._ensure_init()` / `danmaku()` 未校验 HTTP 状态、未处理 `result == 11` 时回退 `danmaku_lab` 的问题。
- 修复 `AcLiveUp.like()` / `send_gift()` 在重试耗尽后仍返回 `True` 的问题，并补充礼物字段空值保护。
- 修复 `Danmaku.report()` 对番剧弹幕固定传 `douga` 的问题；`BlockContent.list()` 对 `mediaType=4/8` 与空 `webContents` 的处理；补充 `AcChannel` / `AcHelp` / `AcScreeningRoom` / `MyMessage` 的空值与错误响应保护。
- 补充 `AcBangumi` / `AcAlbum` / `AcArticle` 等属性在缺失数据或页面加载失败时的空值保护。

### Added

- `Acer` 新增初始化参数：`timeout`、`follow_redirects`、`proxy`、`trust_env`、`retries`、`cookie_dir`、`auto_signin`（均有默认值，保持向后兼容）。
- `Acer` 新增 `close()` 方法与上下文管理器支持（`with Acer() as acer:`）。
- `Acer` 新增 `_request()` 统一请求入口，支持 GET 重试与网络异常映射。
- 新增离线测试 `tests/test_offline.py`（基于 `httpx.MockTransport` / monkeypatch，不访问网络）。
- 新增 GitHub Actions 工作流 `.github/workflows/ci.yml`（ruff 检查 + 离线测试）。
- 新增 ruff 配置（`pyproject.toml` 中 `[tool.ruff]` / `[tool.ruff.lint]`）。
- 新增 `brotli` 依赖（`pyproject.toml`、`requirements.txt`）。
- 新增 `AsyncAcer`（`acfunsdk/async_api.py`，基于 `httpx.AsyncClient`）：覆盖 `get`、`video`、`comment`、`danmaku` 四条热路径，支持 `async with`；新增离线测试 `tests/test_async.py`。
- 新增文档：`docs/guide.md`（使用指南）、`docs/api.md`（API 参考）、`docs/development.md`（开发与测试）；重写 `README.md`（目录、快速开始、路由表、常用示例、登录、配置、异步、异常、测试、开发、已知限制），移除 JetBrains Special Thanks。
- 为 `acfunsdk` 公开类与方法补全中文 docstring（61/61 类、公开方法全覆盖）。
- 新增 `Acer` 构造参数 `interval`（翻页/点赞等操作的等待间隔，默认沿用各接口值，0 不等待）。
- `AcFun.get()` 支持搜索页 URL（`/search?keyword=...&type=...` → `AcSearch`）。
- 新增 `acfunsdk/py.typed` 与 mypy 基础配置；CI 增加 mypy、Python 3.10–3.14 矩阵与 build 检查。
- 新增离线测试：`tests/test_api_offline.py`（个人中心模块）、`tests/test_acer_core.py`（Acer 核心）、`tests/test_extra_offline.py`（extra）、`tests/test_live_offline.py`（live）及若干语义用例；离线覆盖率约 62%。
- 新增回归测试 `tests/test_review_fixes.py`（0.9.9 审查修复）。
- 支持 Python 3.13 / 3.14（3.14.4 离线测试全部通过）；`pyproject.toml` classifiers 增加 3.13、3.14。
- CI 测试矩阵扩展为 Python 3.10–3.14。

### Changed

- `get_async()` 改为 `asyncio.to_thread()` 包装（不阻塞事件循环）；页面对象本身仍为同步对象。
- 更新默认 User-Agent（Chrome 104 → Chrome 131）。
- 修正 README：标题拼写、番剧示例链接、依赖列表、示例与链接清理，并补充初始化参数、同步实现说明与已知限制。
- README 重写并新增 docs/（指南 / API 参考 / 开发说明）。
- 升级依赖：httpx 0.29.0、lxml 6.2.1、beautifulsoup4 4.15.0、packaging 26.4、brotli 1.2.1、pytest 9.2.0；同步 `uv.lock` 与 `requirements.txt`。
- 文档版本更新为 0.9.9，并修正开发文档中的测试文件表格。
- 文档补充 Python 支持范围说明（要求 >= 3.10，支持至 3.14），并修正开发文档中的 CI job 说明。
