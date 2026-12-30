# Changelog

本项目的所有重要变更都会记录在此文件中。

格式参考 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)，
版本号遵循 [语义化版本](https://semver.org/lang/zh-CN/)。

## [Unreleased]

### Added

- 新增 `acfunsdk.app.AcApp`（`acer.app`），封装匿名只读 P0/P1 App 接口（导航、精选/发现、频道/标签、视频详情/播放信息、弹幕列表/轮询、搜索、排行、番剧、文章、用户、直播基础信息等）与登录态只读查询（个人资料、消息中心、历史、稍后再看、任务、钱包查询、关注/追番 feed、关注分组、粉丝团、收藏夹、专辑、稿件管理列表等），并提供 `raw()` 直调；`acfunsdk/app` 现已纳入 wheel 与 sdist。
- 统一登录入口：`Acer.login(..., mode='app')`；App 模式调用 `/rest/app/login/signin` 与 `/rest/app/token/get`，以 v2 Cookie 文件结构保存 cookies/tokens/data；`loading()` 兼容旧版平铺 Cookie 与 v2 结构；`Acer.login_mode` 记录当前模式。
- 新增 `tests/test_app_offline.py`、`tests/test_app_login_offline.py`，离线测试增至 253 项；新增 App 功能目录与凭证/推送/钱包分析文档。
- 新增 `AcApp.danmaku(video_id)`：自动分页 App 弹幕列表并复用现有 `AcDanmaku`/`Danmaku`。
- 修复登录健壮性：Web 的 app 页/`personalInfo` 返回 403 时回退到 App 个人资料；App 登录/令牌/退出请求携带 App 公共 headers/query；`MyFavourite.video_groups()` 对非 JSON 响应返回 None，单个账号模块初始化失败不再阻断登录；登录/`loading()` 中途失败回滚状态（保留 Cookie domain/path），已登录会话重新登录失败时保留原会话；主动写入的凭据 Cookie 限定 `domain=.acfun.cn` 避免跨域泄漏；读取/持久化 Cookie 遍历 jar 避免同名 `CookieConflict`；`AcApp.video()` 预填数据不再回源 Web 详情页覆盖或触发 403/404 误判。
- 新增登录态 App 只读查询：个人资料、消息中心（读取/清空/配置）、时钟、历史、稍后再看、任务面板/完成状态、关注标签、钱包查询全集（余额/优惠券/券记录/支付记录/押金商品/礼包/打赏卡片信息）、追番/关注 feed。
- 新增 `AcApp.video(douga_id)`：把 App `douga/info` 响应适配到现有 `AcVideo`（标题/封面/计数/分 P/UP）；`article_info` 自动剥离 `ac` 前缀；修正 `new_danmaku_list` 默认参数为 `resource_type=9`（`resourceId` 需为视频 `videoId`）。
- 内置 `acfunsdk.saver` 子包：内容保存（视频/番剧/文章/动态/直播/成员）、版本化 JSON 数据契约（`schema: 1`）、索引分片/原子写/文件锁/`rebuild-index`/`verify`、HTML 消毒、旧 `acsaver` 0.1.5 保存库迁移工具、本地只读 HTTP 服务（Range/安全/SPA）、前端产物同步（manifest/zip 校验）与 `python -m acfunsdk.saver` CLI。
- 新增数据契约文档 `docs/saver-data-contract.md`、JSON Schema 与契约 fixture/测试。
- 新增 `AcUp.save_all()`；`Acer(saver_path=...)`、`acer.saver` 懒加载属性与 `acsaver_path`/`acer.acsaver` 兼容别名。
- 新增 `acsaver-ui` 独立前端项目（新仓库，Vite + Vue 3 + TypeScript）；旧 `dolaCmeo/acsaver` 仓库不再改造。
- 弹幕契约保留高级弹幕：`danmaku_to_contract` 输出 `type`（`danmakuType` 0 普通 / 1 高级），并在 `danmakuType=1` 且 `advancedDanmakuExtData` 可解析为对象时输出 `advanced`；同步 `docs/saver-contract/schemas/danmaku.schema.json` 与 fixture。
- 新增 `python -m acfunsdk.saver backfill-danmaku <root> [--dry-run] [--limit N] [--type all|video|bangumi] [--json]`：扫描 `data/{video,bangumi}/*.json` 的 parts，用保存的 `parts[].id` 重拉弹幕并写回契约 JSON（含高级字段），接口 0 条/失败保留原文件并汇总 warning，内容一致不写盘（幂等）。

### Changed

- **Breaking**：最低 Python 版本由 3.10 提升到 3.11.5（3.10 已 EOL；修复版 `soupsieve` 4.x 要求 ≥3.11.5），同步更新 `pyproject.toml`、`.python-version`（3.12）、CI 矩阵（3.11–3.14）与 `uv.lock`。
- 升级锁文件中的依赖以修复 Dependabot 告警：`anyio 4.16.0`、`certifi 2026.11.20`、`lxml 6.2.1`、`soupsieve 4.1.6`（移除 Python 3.10 用的 2.10）、`idna 3.22`、`pytest 9.2.0`。
- `save_all()` 未配置保存目录时由 `ImportError` 改为抛 `RuntimeError`；部分分 P 失败抛 `SavePartialError` 并保留 `partial` 数据。
- 移除对旧 `acsaver` Python 包的运行时检测/依赖；`import acfunsdk` 不加载 `acfunsdk.saver`。

### Fixed

- 修复 `MyFavourite.cancel()` 取消收藏失败：视频改用 `POST /rest/pc-direct/favorite/resource/remove`（`resourceId` + `delFolderIds`），番剧/文章/合辑改用 `POST /rest/pc-direct/unFavorite`（`resourceIds` 复数 + `resourceType`）；此前统一走 `unFavorite` + `delFolderIds` 会返回 `result=11` 无法取消。
- 修复 `MyFavourite.article_list()` / `bangumi_list()` / `album_list()` 的接口路径（去掉多余的 `/resource/`），此前返回 404 HTML 导致 JSON 解析失败。
- 修复 `MyMessage.notice()` 在无链接的站内公告项上抛 `AttributeError` 的问题（无链接时 `content_url` 为空字符串）。
- 修复 `MyDanmaku` 写接口（`advance_setup` / `forbidden_add` / `forbidden_del` / `danmaku_protect` / `danmaku_del`）缺少 `Referer`/`Origin` 导致 `member.acfun.cn` 返回 403 的问题；并兼容 `{"errMsg": {...}, "isError": true}` 错误响应，抛出带错误码与信息的 `WabbyWabbo`。
- 修复 `AcFun.get()` 无法识别无尾斜杠的排行榜 URL（`/rank/list?...`），以及 `pcid`/`cid` 为 `-1` 时未转换为 `None` 的问题。
- 补充真实账号全量实测与回归测试（收藏取消/列表接口、弹幕管理请求头与 `errMsg`、公告无链接解析、排行榜路由），离线测试增至 213 项；测试报告见 `docs/test-report.md`。
- `VideoItem.play()` / `LiveItem.play()` 的播放器参数改为可选 `player_path`：省略时使用系统默认播放器（Windows 读取 `.m3u/.m3u8/.mp4` 默认关联命令，读不到时 `os.startfile`；macOS `open`；其他 `xdg-open`）；传入路径时调用该播放器，仅文件名含 `potplayer` 时附带 `/title` 标题参数（可兼容 VLC/mpv 等）。`LiveItem.play()` 对无效清晰度改为抛 `ValueError`。**Breaking**：关键字参数 `potplayer_path=` 需改为 `player_path=`（位置参数调用不变）。
- `Acer.setup_signature()` 文档注明：平台不支持清空签名为空字符串/纯空白（返回成功但不生效），如需“清空”可传入不可见字符（如 `'\u3000'` 全角空格）。
- 文档补充 `AcDoodle.comment_feed()` 说明：依赖活动页面挂载的 `PcAcfunComment` 组件与 `zt.gifshow.com/rest/zt/comment/list` 接口；实测该接口当前返回 502（页面显示“获取评论信息失败”），部分活动未挂载评论组件（页面无评论区）。
- 新增 `play()` / 默认播放器相关离线测试，离线测试增至 216 项。
- 修复旧版 `ProtosMaker(acer, task_callback)` 收到直播推送不触发 Push Ack 的问题（按 `LivePush.*` 回 Ack，并修正原先无效的回归测试）。
- 修复 `AcWebSocket.run()`/`restart()` 共用状态导致的竞态：每次运行使用独立的 closed/keepalive/reader 队列，旧运行在 restart 后立即退出；`ws_link` 在端点回退后更新。
- 修复 `Connection.close()` 清空回调导致复用 `start()` 后收不到注册/下行回调的问题。
- 修复直播重连：已有重连进行时 `_trigger_reconnect()` 返回 `True`，避免调用方误判为不可重连而终止会话；直播结束/无票或致命远端错误码（10002/10004/10020/10025–10028/10032）不再无限重连；关闭/重启时清理 `_reenter_pending`。
- 修复 `on_event` 模式下启动失败（注册/进房错误）事件未回调的问题（连接前启动 dispatcher）；IM 自动握手发送失败改为抛出 `WSConnectionError`。
- 修复事件队列背压：`max_queue_size=1` 保留最新事件、不再被背压标记挤掉；`max>=2` 为标记预留位置；为队列/预缓冲切换加锁。
- 直播/IM/`AcWebSocket` 的兼容 `reader` 队列按运行隔离，避免重启后旧 sentinel 影响新会话。
- 修复 `.github/workflows/publish.yml` 摘要中未转义的反引号。
- WebSocket 复审补充回归测试，离线测试增至 227 项。
- **Breaking**：异常 `TingBuDong` 改名为 `WabbyWabbo`（歪比巴卜，来自《植物大战僵尸》疯狂戴夫的口头禅）；所有抛出/捕获该异常的接口、测试与文档同步更新。

## [0.10.0] - 2026-12-30

### Added

- 新增 `acfunsdk.ws` 独立子包，完整整合 `acfunsdk-ws` 的直播 WebSocket 与私信 WebSocket 能力；默认安装即包含，不再需要单独安装 `acfunsdk-ws`。
- 直播：`AcLiveUp.watch()` 返回 `AcLiveRoom`，支持 `events()` 事件流、`on_event` 回调、评论日志 `log_path`、心跳、重连、ticket 轮换；保留 `AcLiveScreen`、`AcLiveDanmaku`、`AcLiveReader` 旧入口。
- 私信：`AcFun.AcIM()` 返回 `AcIM`，支持会话列表、创建/关闭会话、历史消息、发送文本/图片、`Push.Message` 与未处理推送事件；旧 `im_*` 方法名保留为兼容别名。
- 新增 `LiveEvent`、`IMEvent`、`AcWebSocket`、`ProtosMaker` 及 WS 异常；底层帧/AES/Protobuf 编解码与最新 `AcFunDanmaku v3.0.0` 的 493 个 proto 对齐。
- 新增离线 WS 测试（codec、live、IM、公共入口、风格/懒加载）与 `docs/ws-style-guide.md`、模块模板。
- `AcLiveUp.watch()`、`AcLiveRoom`、`AcIM` 新增 `user_agent` 参数（`str | None = None`），透传 WS 握手 `User-Agent`，默认取 `AcSource.websocket_user_agent`；新增可选 `cookie` 参数透传 WS 握手 Cookie。
- 恢复旧版兼容层：`AcWebSocket.run()` 运行期间周期发送 `Basic.KeepAlive` 保活；`reader` 收到旧版业务 dict/list（`Basic.Register`、`LiveCmd.*`、`LivePush.*` 等），`tasks`/`commands` 保留旧结构，`protos.client_config` 可用；`AcIM.reader` 兼容回调在独立线程执行且第三参为业务 dict；`AcLiveRoom.reader` 会被调用（旧命令格式），默认把 `LivePush.*` 转发给 `output`；`ProtosMaker` 兼容旧构造 `ProtosMaker(acer, task_callback)` 与旧 Request 调用方式（`MessagePullOld_Request(..., minSeq=, maxSeq=)`、无参 `ZtLiveCsHeartbeat_Request()`、两参 `ZtLiveInteractive_CsCmd(cmd, payload)`、`MessageImage_Request(uid, image_data)`、`ZtLiveCsEnterRoom_Request(room)` 默认取 `room.tickets[0]`）。

### Changed

- 直播 WebSocket 端点更新为 `ws1/ws2/ws3.kuaishouzt.com`，Origin 为 `https://live.acfun.cn`，User-Agent 为 `kuaishou 1.9.0.200`；关闭 WebSocket 层 ping，改用协议心跳。
- `AcSource.websocket_links` 同步最新端点；新增 `websocket_origin`、`websocket_user_agent` 常量。
- `Acer.close()` / `logout()` 会联动关闭由 `AcLiveUp.watch()` / `AcFun.AcIM()` 创建的活跃 WS 会话。
- 核心依赖新增 `websocket-client`、`pycryptodome`、`protobuf`、`filetype`；开发依赖新增 `grpcio-tools`；CI 构建导入检查扩展到 Python 3.10–3.14。
- **Breaking**：`AcSource.websocket_links` 由 4 个改为 3 个（`ws1`/`ws2`/`ws3.kuaishouzt.com`，均带尾斜杠）；原 `kwaizt` 地址移入 `AcSource.websocket_fallback_links` 并作为默认回退。依赖旧 `websocket_links` 列表长度或 `kwaizt` 地址的代码请改用 `websocket_fallback_links`。`AcSource.websocket_origin` / `AcSource.websocket_user_agent` 常量现在真正生效，并可被 `origin`/`user_agent` 构造参数覆盖；握手只发送单个 `Origin` 头（修复重复 `Origin`）。
- `AcLiveRoom.events()` / `AcIM.events()` 改为普通方法：调用时若已设置 `on_event` 立即抛 `ValueError`；否则返回迭代器。正常关闭/直播结束（`LIVE_CLOSED`/`LIVE_BANNED`/ticket 耗尽/主动 `close()`）迭代器正常结束；不可恢复错误（重连耗尽、登录被拒/禁用等）会先产出 `error`/`status` 事件，再抛出对应 WS 异常（`WSConnectionError`/`WSRemoteError`/`WSProtocolError`）；`on_event` 模式下错误只通过 `error`/`status` 事件回调呈现。
- `AcIM.pull_messages` 默认 `count` 由 10 改为 20；旧别名 `im_pull_message` 保持默认 `count=10`。
- `max_reconnect_attempts=0` 在直播与 IM 中统一表示不限制重连次数（IM 默认 5）。

### Fixed

- 修复旧 WS 实现中访客/字符串 `uid` 未转 `int`、类级共享状态、阻塞心跳、Push Ack 使用新 seqId 等问题。
- 按最新参考修复 `RegisterResponse` 字段 11 解析、`ImcMessageType` 新值、直播 `uint64/uint32` 字段与 `Push.Sesssion` 等未处理推送。
- 公开 API 沿用现有 SDK 描述式风格：中文 docstring、`AcExploded`/`WabbyWabbo`/`NotInCar` 异常语义、`raw_data` 命名与懒加载边界。
- 修复连接层 pending 请求与错误路由问题（含真实网关返回的空 `command` 错误帧）。
- 修复 `Connection` 世代竞态与并发 `start` 问题。
- 修复快速 `close` 与端点回退问题。
- 修复直播重连竞态与终态状态机问题。
- 修复事件队列无界增长问题。
- 修复 IM 错误分类与重连问题。
- 修复 reader 回调线程模型问题。
- 修复 gzip 解压完整性校验（截断/缺 CRC/尾随垃圾/多成员按规范处理，保留 8 MiB 上限）。
- 修复 codec 校验（`CsCmdAck.errorCode` 等）。
- 恢复旧版兼容层（见 Added）。
- 新增 CI `mypy` 门禁，补充测试夹具与回归测试，同步文档。
- 已用真实登录态验证 IM 6 个方法：修复 `Message.Send` 响应类型映射为 `SendMessageResponse`（此前按 `Message` 解析会静默错位、发图时解析失败）；`send_text`/`send_image` 返回 `SendMessageResponse` dict；`pull_messages` 使用会话的 `maxSeqId` 作为 `max_seq`。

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
- 修复页面与接口解析容错：`AcDetail.loading()` 解析失败抛出 `WabbyWabbo`；`VideoItem.m3u8_url()` 缺少播放数据或清晰度时兜底并抛出 `WabbyWabbo`；`AcBangumiList`、`AcIndex`、`AcVideo.recommends()`、`AcComment`、`AcMoment.source_describe()`、`AcDoodle` 等增加空值与缺字段保护。
- 修复 `AcSearch` 的 `sortby` 范围判断（`1 > sortby > 5` → `not (1 <= sortby <= 5)`）。
- 修复 `AcLiveUp` 未开播时的保护：`title`、`push_danmaku()`、`like()`、`gift_list()`、`send_gift()` 在 `live is None` 或未开播时安全返回。
- 修复 `AcLiveUp.send_gift()` 礼物类型映射越界问题（列表下标改为字典 `.get()`）。
- 修复消息模块：`Message.user` 使用 `whom['userId']`；`ReplyMsg.content` 重命名为 `content_obj` 避免与属性冲突；`MyMessage.reply/like/at/gift/notice/system` 构造消息对象时传入 `self.acer` 而非 `self`。
- 修复 `need_login` / `not_404` 装饰器对 `Acer` 与页面对象的判断，避免缺少 `acer` 属性或 `is_404` 属性时出错。
- 修复 `Acer.logout()` 关闭旧 client 并重建、清理状态；`Acer.loading()` 对 Cookie 文件缺失或格式错误给出明确异常；`Acer.update_token()` 缺少 token 字段时抛出 `WabbyWabbo`。
- 修复 `Acer._get_personal()` 的异常链（`raise ... from e`），并仅在 `auto_signin=True` 时自动签到。
- 修复 `AcUp`、`AcRank`、`AcSearch`、`AcIndex`、`AcChannel` 等直接构造页面对象，避免错误调用 `acer.acfun.AcVideo(...)` 等。
- 修复 `AcArticle`、`AcVideo`、`AcMoment`、`AcUp` 的 `__repr__` 在 404 或空值场景下的异常。
- 修复 `AcFun.get()` 中 `cdn_domain` 为空时的成员判断；`AcFun.resource()` 缺少 `resource_type_map` 导入的问题。
- 全模块请求统一改走 `Acer._request()`：GET 按 `retries` 重试（网络异常/5xx），网络异常统一映射为 `AcExploded`，POST 不重试；`AcDoodle` 与涂鸦短链不再直接使用 `httpx.get`。
- `AcHelp`、`AcReport`、`AcAcademy` 的静态 `httpx.post` 保留并补充 `timeout=10`。
- 修复 `AcFun.get()` 对涂鸦短链（`hd.acfun.cn/s/...`）在 `follow_redirects=True` 下被自动跟随、`Location` 取不到而返回 `AcLink` 的回归：该请求改为 `follow_redirects=False`。
- `AcDetail.parse_page_text()`：JSON 解析失败与 `ssrContext` 非 dict 统一抛 `WabbyWabbo`。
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
