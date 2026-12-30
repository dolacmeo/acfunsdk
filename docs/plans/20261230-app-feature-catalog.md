# AcFun App 功能目录（SDK 化对照）

> 状态：**方向已确认；首期 P0/P1、统一登录、账号只读查询已落地；写操作/推送/充值等待后续**
> 分支：`develop-app`（独立 worktree，不占用 `develop-saver`）  
> 日期：2026-12-30  
> 依据：[APK 7.11.0.1334 调研报告](../acfun-app-7.11.0.1334-research.md)、[441 条接口清单](../acfun-app-7.11.0.1334-endpoints.csv)、现有 [API 参考](../api.md)

## 1. 口径：哪些保留、后置、剥离

目标是做“**SDK 版的 App 能力**”，不是复刻 Android 客户端。判断标准：

- **保留**：服务端数据/账号能力，PC 端也能调用，且不依赖 Android 页面、系统权限或本地播放器。
- **后置**：依赖登录态、`sign`/`__NS_sig3`、人脸核验或写操作的接口；目录保留，默认排在 P2/P3。
- **剥离**：客户端专属能力（开屏广告、本地播放/缓存、直播推流、图片编辑、人脸采集、设备指纹、日志埋点等）；推送、支付/充值、直播主播端单列分析，不再直接一刀切。
- **复用**：现有 SDK 已有、无需重做的能力（登录、saver、IM/直播 WebSocket、Web 端辅助类）。

## 2. SDK 现有目录 vs App 版目录总览

| 功能域 | SDK 现有（Web 为主） | App 对应（APK 模块/关键接口） | App 版目录建议 | 结论 |
| --- | --- | --- | --- | --- |
| 入口与会话 | `Acer`、`AsyncAcer`、`AcSource`、`AcFun` | `api-new.app.acfun.cn`、`AcFunApiService`、公共 headers/query | `AppClient`（建议 `acer.app`）+ 复用 `Acer` | **补齐基础层** P0 |
| 首页/推荐/频道 | `AcIndex`、`AcChannel`（页面/DOM） | `selection`、`selection/feed`、`discovery/*`、`feed/*`、`tag/feed`、`channel/*`、`navigationBar`（35+4 路径） | `AcAppHome`、`AcAppChannel` | **新增 App 首页/推荐/频道** P0/P1 |
| 发现/话题/标签 | 无独立模块 | `tag/getRecommendList`、`tag/getCategoryList`、`tag/getResourceFeed`、`feedSquareV3`、`user/stowTag` | `AcAppDiscover`、`MyTag` | **新增** P1/P2 |
| 视频/播放 | `AcVideo`、`VideoItem`（Web 页面/`ksPlayJson`） | `douga/info`、`play/playInfo/m3u8V2`、`mp4`、`spriteVtt`、`maskVtt`、`multiInteraction`（14 路径） | 复用 `AcVideo` + App data/play provider | **补齐 App 详情/播放数据** P0/P1 |
| 文章 | `AcArticle`、`AcWen`（Web） | `article/info`、`articleChannel/home`、`articleChannel/search`、`articleChannel/recoNew` | 复用 `AcArticle` + App info provider | **部分补齐** P1 |
| 合辑 | `AcAlbum`（Web） | `arubamu/getById`、`arubamu/content/list`、`arubamu/my/list` | 复用 `AcAlbum` + App provider | **补齐** P1 |
| 番剧 | `AcBangumi`、`AcBangumiList`（Web） | `new-bangumi/detail`、`list`、`index`、`itemList`、`schedule`、`favorite/bangumiList` | 复用两者 + App provider | **补齐** P1 |
| 动态/UP 主 | `AcMoment`、`MyMoment`、`AcUp`（Web） | `moment/detail`、`feed/profile`、`user/userInfo`、`user/resource/*`、`user/related/*`、`user/liveUserInfo` | 复用 `AcMoment`/`MyMoment`/`AcUp` + App provider | **补齐** P1 |
| 评论 | `AcComment`（Web） | `comment/list`、`listByFloor`、`sublist`、`listPivot`、`add`、`like`、`unlike`、`delete`（11 路径） | 复用 `AcComment` + App data provider | **补齐** P1/P2；列表 105001 待解 |
| 弹幕 | `AcDanmaku`（Web） | `new-danmaku/list`、`poll`、`pollByPosition`、`preload`、`add`、`like`、`report`、`blockWords/*`（22 路径） | 复用 `AcDanmaku` + App data provider | **补齐** P0/P1/P2 |
| 搜索 | `AcSearch`（Web） | `search/video`、`complex`、`user`、`article`、`bgm`、`album`、`tag`、`suggest`、`recommend`（10 路径） | 复用 `AcSearch` + App provider | **补齐** P0/P1 |
| 排行 | `AcRank`（Web） | `rank/condition`、`channel`、`hot`、`banana`、`youngStar`（6 路径） | 复用 `AcRank` + App provider | **补齐** P1 |
| 直播（观看端） | `AcLive`、`AcLiveUp`、`AcLiveRoom`/WS | `live/info`、`liveTabList`、`live/channel`、`schedule/*`（13 路径）+ `KwaiLiveService` 观看子集 | 复用 `AcLive`/`AcLiveUp`/`AcLiveRoom` + App live provider | **先做观看端** P1/P2；主播相关后续再定 |
| 消息中心/IM | `MyMessage`、`AcIM`、`AcLiveRoom` | `notify/load`、`notify/clear`、`clock/r` + KwaiLink IM | 复用 `MyMessage`/`AcIM` + App notify provider | **补齐读取** P1；推送单列分析（见 6.2） |
| 关注/粉丝 | `MyFollow`（Web） | `relation/follow`、`getFollows`、`getGroups`、`group`、`followBatch` | 复用 `MyFollow` + App relation provider | **补齐** P2 |
| 收藏/追番/历史 | `MyFavourite`、`MyAlbum`、`Acer.history`（Web） | `favorite/*`、`favorite/bangumiList`、`browse/history/*`（36 路径） | 复用 `MyFavourite`/`MyAlbum` + `MyHistory` | **补齐** P1/P2 |
| 稍后再看 | 无独立模块 | `waitingList`、`addWaiting`、`cancelWaiting`（3 路径，`LaterPageList`/`LaterContentManager`） | 新增 `MyLater` | **新增** P1/P2 |
| 任务/资产 | `Acer.signin`、`Acer.acoin`、`BananaMall`；`app_apis` 仅 URL | `task/taskPanel`、`reportTaskAction`、`receive*TaskAward`、`user/signIn`、`clock/r`、`pay/wallet/balance` 等（28 路径） | 新增 `MyTask`、`MyWallet`（查询全集） | **补齐查询** P1/P2；充值/支付待分析（见 6.3） |
| 创作中心/弹幕管理 | `MyContribute`、`MyDanmaku`（Web；发布为占位） | `ContributionService` 25 路径、`manage/*`、`new-danmaku` 管理子集 | 复用 `MyContribute`/`MyDanmaku` + App provider | **补齐只读** P1/P2；发布/上传 P3 |
| 粉丝团/勋章 | `MyFansClub`（Web） | `fansClub/*`（10 路径） | 复用 `MyFansClub` + App provider | **补齐** P2 |
| 辅助/保存 | `saver`、`AcReport`、`AcHelp`、`AcInfo`、`AcDoodle`、`AcAcademy`、`AcLab`、`AcScreeningRoom` | `exposures/spam` 等 | 复用现有；`AcReport` 可补 App 举报 | **复用为主** |

## 3. App 版目录（按 SDK 模块，建议 API 名称为示意）

### 3.1 入口与会话

| 建议对象/方法 | App 接口 | 现有对照 | 优先级 |
| --- | --- | --- | --- |
| `acer.app` / `AcApp` | 统一 `https://api-new.app.acfun.cn`、公共 query/headers | 新增；复用 `Acer` 的 token/cookie；账号能力复用现有类（检查后接入） | P0（已落地首期） |
| `acer.app.home.nav()` | `GET /rest/app/configuration/navigationBar` | 现有 `app_apis.nav_bar` 仅 URL | P0 |
| `acer.app.home.search_recommend()` | `GET /rest/app/search/recommend` | 现有 `app_apis.search_recommend` | P0 |

剥离：`system/startup`、`abTest/config`、`system/applist`、`system/speed`、`app_download`、更新/安装、设备信息采集、KSecurity/MXSec 签名实现（只保留请求层内部处理）。登录不新增独立入口：在现有 `Acer.login()` 上增加 mode 参数（`web`/`app`，默认 `web`）统一区分，凭证差异见 6.1；短信/一键/第三方登录、手机号绑定、密码重置、扫码登录不在首期范围。

### 3.2 首页 / 推荐 / 发现 / 频道

| 建议对象/方法 | App 接口 | 现有对照 | 优先级 |
| --- | --- | --- | --- |
| `AcAppHome.selection(mkey=None)` | `GET /rest/app/selection` | 无 | P0 |
| `AcAppHome.selection_feed(pcursor, count, ext_params=None)` | `POST /rest/app/selection/feed` | 现有 `app_apis.selection_feed` 仅 URL | P0 |
| `AcAppHome.discovery_tags(pcursor, resource_count)` | `POST /rest/app/discovery/feed/tags` | 无 | P0 |
| `AcAppHome.discovery_resources(pcursor)` | `POST /rest/app/discovery/feed/resources` | 无 | P1 |
| `AcAppHome.tag_feed(category_id, pcursor, count)` | `GET /rest/app/tag/feed` | 现有 `app_apis.tag_feed` 仅 URL | P1 |
| `AcAppHome.feed_profile(user_id, pcursor, count, type=None)` | `GET /rest/app/feed/profile` | 无 | P1 |
| `AcAppHome.follow_feed(...)` / `feed_square(...)` | `GET /rest/app/feed/followFeedV2`、`feed/feedSquareV3` | 无（关注 feed 需登录） | P2 |
| `AcAppHome.operations(pcursor, limit)` | `POST /rest/app/operation/getOperations` | 现有 `app_apis.operations` | P1（可选） |
| `AcAppHome.hot_bangumi(...)` / `favorite_bangumi(...)` | `feed/hot/bangumi`、`feed/favorite/bangumi` | 无 | P1 |
| `AcAppChannel.all_channels()` / `second_level(channel_id)` | `channel/allChannels`、`channel/secondLevel/*` | 现有 `AcChannel` 为 Web DOM | P1 |
| `AcAppChannel.article_home()` / `article_search(...)` | `articleChannel/home`、`articleChannel/search` | 现有 `AcWen` 为 Web | P1 |
| `AcAppDiscover.recommend_tags(...)` / `categories()` | `tag/getRecommendList`、`tag/getCategoryList` | 无 | P1 |
| `AcAppDiscover.tag_resources(tag_id, pcursor)` | `tag/getResourceFeed` | 无 | P1 |

剥离：开屏/启动页、AB 实验、弹窗广告（`pop/home`）、首页强制更新、客户端主题/频道 UI。

### 3.3 内容对象

| 建议对象/方法 | App 接口 | 现有对照 | 优先级 |
| --- | --- | --- | --- |
| `AcVideo` App data provider：`detail(douga_id)` | `GET /rest/app/douga/info` | 现有 `AcVideo` 为 Web 页面 | P0 |
| `VideoItem` App play provider：`m3u8_v2(video_id, resource_id, resource_type)` | `GET /rest/app/play/playInfo/m3u8V2` | 现有 `VideoItem.m3u8_url` 用 Web `ksPlayJson` | P1 |
| `VideoItem.mp4(...)` / `sprite_vtt(...)` / `mask_vtt(...)` | `play/playInfo/mp4`、`spriteVtt`、`maskVtt` | 无（App 播放数据） | P1 |
| `AcVideo.multi_interaction(resource_id, resource_type)` | `POST /rest/app/multiInteraction` | 无 | P1 |
| `AcArticle` App info provider | `GET /rest/app/article/info` | 现有 `AcArticle` 为 Web；App 正文可能仍走 H5 | P1（部分） |
| `AcAlbum` App provider | `arubamu/getById`、`arubamu/content/list` | 现有 `AcAlbum` 为 Web | P1 |
| `AcBangumi` / `AcBangumiList` App provider | `new-bangumi/detail`、`list`、`index`、`itemList`、`schedule` | 现有两者为 Web | P1 |
| `AcMoment` / `MyMoment` App provider | `moment/detail`、`feed/profile`、`meow/*`、`drama/*` | 现有为 Web | P1（喵/短剧可选） |
| `AcUp` App provider | `user/userInfo`、`user/resource/queryMatch`、`likeList`、`user/related/category/*`、`user/liveUserInfo` | 现有 `AcUp` 为 Web | P1 |
| `AcAppVideo.download_infos(...)` / `cast(...)` | `play/playInfo/videoDownloadInfos`、`play/playInfo/cast` | — | **剥离**（离线/投屏） |

剥离：本地播放器/全屏播放/后台播放、离线缓存/下载管理、DLNA 投屏、视频/图片编辑、滤镜、人脸采集与实名核验。

### 3.4 评论与弹幕

| 建议对象/方法 | App 接口 | 现有对照 | 优先级 |
| --- | --- | --- | --- |
| `AcComment.list(source_id, source_type, ...)` | `GET /rest/app/comment/list` | 现有 `AcComment` 用 Web；列表 105001 待解 | P1（待验证） |
| `AcComment.list_by_floor(...)` / `sublist(...)` / `pivot(...)` / `sub_comment_session(...)` | `comment/listByFloor`、`sublist`、`listPivot`、`subCommentSession` | 无 App 版 | P1 |
| `AcComment.add(...)` / `like(...)` / `unlike(...)` / `delete(...)` | `comment/add`、`like`、`unlike`、`delete` | 现有 `AcComment` 写操作走 Web | P2（需登录/sign/可能人脸） |
| `AcDanmaku.list(resource_id, resource_type, ...)` | `POST /rest/app/new-danmaku/list` | 现有 `AcDanmaku` 用 Web；`resource_id` 为视频 `videoId`（分 P id），`resource_type=9` | P0（已验证） |
| `AcDanmaku.poll(...)` / `poll_by_position(...)` / `preload(...)` | `new-danmaku/poll`、`pollByPosition`、`preload` | 无 App 版 | P1 |
| `AcDanmaku.add(...)` / `like(...)` / `report(...)` | `new-danmaku/add`、`like`、`like/cancel`、`danmaku/report` | 现有 `AcDanmaku` 写操作走 Web | P2 |
| `AcDanmaku.block_words(...)` / `style_list(...)` / `advanced(...)` | `new-danmaku/blockWords/*`、`styleDanmaku/list`、`getAdvancedAvailable` | 无 App 版 | P2 |

### 3.5 搜索与排行

| 建议对象/方法 | App 接口 | 现有对照 | 优先级 |
| --- | --- | --- | --- |
| `AcSearch.video(keyword, ...)` | `GET /rest/app/search/video` | 现有 `AcSearch` 用 Web DOM | P0（已验证） |
| `AcSearch.complex(...)` / `user(...)` / `article(...)` / `bgm(...)` / `album(...)` / `tag(...)` | `search/complex`、`user`、`article`、`bgm`、`album`、`tag` | 现有 `AcSearch` 支持部分 Web 类型 | P1 |
| `AcSearch.suggest(keyword)` / `recommend()` / `recommend_resource(...)` | `search/suggest`、`search/recommend`、`search/recommend/resource` | 现有 `AcSearch` 热词来自 Web | P1 |
| `AcRank.condition()` / `channel(...)` / `hot(...)` / `banana(...)` / `young_star(...)` | `rank/condition`、`channel`、`hot`、`banana`、`youngStar` | 现有 `AcRank` 为 Web | P1 |

### 3.6 直播（先做观看端，主播端后续再定）

| 建议对象/方法 | App 接口 | 现有对照 | 优先级 |
| --- | --- | --- | --- |
| `AcAppLive.info(author_id)` / `tabs(...)` / `channels(...)` | `POST /rest/app/live/info`、`liveTabList`、`live/channel` | 现有 `AcLive`/`AcLiveUp` 为 Web | P1 |
| `AcAppLive.schedule_list(time)` / `schedule_info(activity_id)` / `reserve(...)` | `live/schedule/list`、`info`、`reserve` | 无 | P1/P2 |
| `AcAppLive.start_play(author_id)` / `get_play_urls(live_id)` | `POST /rest/zt/live/startPlay`、`getPlayUrls` | 现有 `AcLive`/WS 可看直播 | P1 |
| `AcAppLive.audience_comment(...)` / `like(...)` / `gift_list(...)` / `gift_send(...)` / `watching_list(...)` | `KwaiLiveService` 观看子集 | 现有直播发送/点赞/礼物走 Web | P2 |
| `AcLiveRoom` / `AcIM` | 现有 WS 协议 | 复用；App 用 KwaiLink（`Global.ZtLiveInteractive.CsCmd`/`Push.ZtLiveInteractive.Message`） | 复用并复核 |

首期不做：直播开播/推流（`liveself`、`startPush`、`stopPush`、`authorAuth`、`authorLiveConfig`、`ksmedialivekit`）、主播管理（manager/kick/authorChat）、付费直播（`paidShow`）、红包（`redpack`）、PK、主播端 OBS/推流配置。这些**不是永久剥离**，待观看端稳定后再逐项决定；付费直播/红包同时受 6.3 支付可行性约束。

### 3.7 消息、IM 与社交关系

| 建议对象/方法 | App 接口 | 现有对照 | 优先级 |
| --- | --- | --- | --- |
| `MyMessage.load(type, pcursor)` / `clear()` | `GET /rest/app/notify/load`、`notify/clear` | 现有 `MyMessage` 为 Web | P1 |
| `MyMessage.unread`（App 时钟） | `GET /rest/app/clock/r` | 现有 `app_apis.unread_count` + Web | P1/P2 |
| `AcIM` / `AcLiveRoom` | KwaiLink 长连接 | 复用现有 WS 包 | 复用 |
| `MyFollow.add(...)` / `remove(...)` / `my_fans(...)` / `groups()` / 分组操作 | `relation/follow`、`getFollows`、`getGroups`、`group`、`followBatch` | 现有 `MyFollow` 为 Web（action 语义不同） | P2 |
| `MyFavourite.add(...)` / `cancel(...)` / `folders` / `video_list(...)` / `article_list(...)` / `bangumi_list(...)` | `favorite/*`、`favorite/bangumiList` | 现有 `MyFavourite` 为 Web | P2 |
| `MyFansClub.medal_list(...)` / `medal_info(...)` / `wear(...)` | `fansClub/*` | 现有 `MyFansClub` 为 Web | P2 |
| `MyBlock`（可选） | `user/block/*` | 无独立 SDK 模块 | P2（可选） |

消息中心读取（`notify/load`、`notify/clear`、`clock/r`）保留。推送不做“永久剥离”：系统通知栏推送、厂商推送 token/回执与 Android 强绑定，纯 Python 侧只能做消息轮询和 KwaiLink/IM 实时消息；若确实要系统推送，需要配套 Android 端或厂商推送服务端接入。详见 6.2。

### 3.8 个人中心与资产

| 建议对象/方法 | App 接口 | 现有对照 | 优先级 |
| --- | --- | --- | --- |
| `MyHistory.list(resource_types, pcursor)` / `delete(...)` / `delete_all(...)` | `browse/history/list`、`delete`、`deleteAll` | 现有 `Acer.history` 为 Web | P1/P2 |
| `MyLater.list(pcursor, count)` / `add(resource_id, resource_type)` / `remove(resource_ids, resource_type)` | `waitingList`、`addWaiting`、`cancelWaiting` | 无；`LaterPageList`/`LaterContentManager` 已确认 | P1/P2 |
| `MyTask.panel()` / `completion()` / `report_task(...)` / `receive_*_award(...)` | `task/taskPanel`、`taskCompletionStatus`、`reportTaskAction`、`receiveNewbieTaskAward`、`receiveTaskAward`、`receiveLimitedTaskAward` | 现有 `app_apis.task_panel` 仅 URL | P1/P2 |
| `MyTag.list(...)` / `recommend(...)` / `categories()` / `follow(...)` / `unfollow(...)` / `batch_follow(...)` | `user/getStowTagList`、`tag/getRecommendList`、`tag/getCategoryList`、`user/stowTag`、`unStowTag`、`batchStowTag` | 无 | P1/P2 |
| `MyWallet` 查询全集：`balance`、优惠券/券记录/支付记录、押金商品/礼包、打赏卡片信息等 | `pay/wallet/balance`、`pay/coupon/*`、`pay/deposit/products`、`pay/deposit/giftsShow`、`pay/reward/resource/cardInfo` | 现有 `Acer.acoin` 为 Web；其余为新增查询 | P2/P3（查询） |
| `MyContribute` App provider：`my_videos(...)` / `my_articles(...)` | `user/resource/query`、`manage/getVideoList`、`manage/getDougaList` | 现有 `MyContribute` 为 Web；发布占位 | P1/P2 |
| `MyDanmaku` App provider：`advanced_config` / `advanced_setup` / `forbidden_words` / `danmaku_list` / `protect` / `delete` | `new-danmaku/*`、`manage/searchDanmaku` | 现有 `MyDanmaku` 为 Web | P2 |
| `MyAlbum` App provider | `arubamu/my/list`、`add`、`modify`、`delete`、`content/*` | 现有 `MyAlbum` 为 Web | P2 |
| `BananaMall` | App 未发现独立商城接口（可能 H5） | 复用现有 Web `BananaMall` | 复用 |

钱包查询全部纳入目录（余额、优惠券、券记录、支付记录、押金商品/礼包、打赏卡片信息、直播钱包余额），不因“钱包”二字直接剥离；充值/支付/押金预付/领礼/打赏/付费直播属于写操作或第三方收银台，单列 6.3 分析。免流量、好友邀请/权益中心等运营活动不纳入首期；个人资料编辑若要做放 P2，隐私/青少年模式/设置/手机号/密码不在本目录。

### 3.9 辅助与复用

- `saver`：继续复用，App 数据对象可接入现有保存契约，不在本目录重做。
- `AcReport`：现有 Web 举报保留；App `exposures/spam` 可做可选 provider（P1/P2）。
- `AcHelp` / `AcInfo` / `AcAcademy` / `AcLab` / `AcDoodle` / `AcScreeningRoom`：现有 Web 能力保留；App 未发现对应独立接口，不纳入首批。
- `AcDownload`：保留现有 Web 下载信息；App 的更新/安装/游戏下载剥离。

## 4. 与旧占位备注的对应

| 旧占位 | 原备注 | 新目录处理 |
| --- | --- | --- |
| `acfunsdk/app/discover.py` | 发布动态、推荐话题、话题列表/广场列表 feed | 推荐话题/话题/广场 → `AcAppDiscover` + `MyTag`（P1）；发布动态 → `AcMoment` 写操作（P3） |
| `acfunsdk/app/media.py` | 开屏、搜索、导航栏、直播、精选、热门、番剧 | 开屏剥离；搜索 → `AcSearch` App；导航栏/精选/直播/热门/番剧 → `AcAppHome`/`AcAppLive`/`AcRank`/`AcBangumi` |
| `acfunsdk/app/myself.py` | 个人信息、消息、历史、收藏、创作中心、任务、钱包、设置等 | 个人/消息/历史/收藏/创作/任务/钱包 → 第 3.7/3.8 节；隐私/设置/青少年/免流/邀请/周边商城 → 剥离或后置 |

## 5. 建议实施顺序

1. **P0 基础层 + 已验证公开读**：`AppClient` 公共 query/headers + `navigationBar`、`search/recommend`、`selection/feed`、`discovery/feed/tags`、`selection`、`douga/info`、`search/video`、`new-danmaku/list`；离线契约测试。
2. **P1 内容/检索补齐**：首页/频道/标签、视频详情与播放信息、搜索各类型、排行、番剧、文章 info、UP 主页、合辑、历史/稍后再看、任务面板、消息读取。
3. **P2 账号/社交/创作只读**：关注/收藏/粉丝团、App 评论、弹幕管理、创作管理与数据；先解决 `comment/list` 105001 与登录态。
4. **P3 写操作**：评论/弹幕发送、关注/收藏、投稿/上传、资料编辑；需 `sign`/`__NS_sig3`/人脸核验，单独评估。
5. **后续再定**：推送（系统推送 vs IM/轮询，见 6.2）、直播主播端、充值/支付（见 6.3）；永久剥离的是开屏/广告、本地播放/缓存、图片/视频编辑、人脸/实名、设备/日志/安全 SDK。

## 6. 已确认口径与专项分析

### 6.1 已确认口径

| 事项 | 结论 |
| --- | --- |
| 复用现有类 | 复用 `AcVideo`/`AcComment`/`AcDanmaku`/`AcSearch` 等内容类，但**先检查字段/方法契约**再接入；不兼容处加适配层，不复制整套类 |
| 登录入口 | 不新增第二套登录入口；在现有 `Acer.login()` 上增加 mode 参数，默认 `web`；凭证差异见 6.2 |
| 首期范围 | 匿名只读 P0/P1 + 登录态只读查询（含钱包查询）；写操作后置 |
| 直播 | 先做观看端；主播相关（开播/推流/管理/付费/红包）后续再决定，不永久剥离 |
| 消息/推送 | 消息中心读取保留；推送单列分析（6.3），不再直接判定剥离 |
| 钱包 | 所有查询都纳入（余额、优惠券、券记录、支付记录、押金商品/礼包、打赏卡片信息、直播钱包余额）；充值/支付单列分析（6.4） |
| 打包 | `acfunsdk/app` 是之前缺失的功能，应进入 wheel 与 sdist |

### 6.2 凭证差异与统一登录方案

| 项目 | Web 登录 | App 登录 |
| --- | --- | --- |
| 登录接口 | `POST https://id.app.acfun.cn/rest/web/login/signin` | `POST https://id.app.acfun.cn/rest/app/login/signin` |
| 账号密码字段 | `username`、`password`、`key`、`captcha` | 同为 `username`、`password`、`key`、`captcha`（`FieldMap`） |
| 登录响应 | 以 Set-Cookie 为主，`result==0` 判成功 | JSON `LoginInfo`：`token`（access_token）、`acPasstoken`（兼容 `acPassToken`）、`acSecurity`、`userid`、`username`、`avatar` 等 |
| 中台令牌接口 | `POST /rest/web/token/get`，`sid=acfun.midground.api`；返回 `ssecurity`、`acfun.midground.api_st`、`acfun.midground.api.at` | `POST /rest/app/token/get`，`sid=acfun.midground.api`；返回 `acfun.midground.api_st`、`ssecurity`、`userId` |
| 后续请求鉴权 | Cookie：`auth_key`、`acPasstoken`、`acfun.midground.api_st` 等 | 请求头 `uid`、`access_token`；Cookie：`did`、`safety_id`、`auth_key`、`userId`、`acPasstoken`、`acfun.midground.api_st`、`old_token` |
| Token 对应关系 | `acfun.midground.api.at` 可作为 App 的 `access_token`（已用真实账号复核） | `LoginInfo.token` 即 `access_token`，同时写入 Cookie `old_token`；`acPasstoken` 单独保存；`acSecurity` 与 token API 的 `ssecurity` 不是同一字段，需分别保存 |

**统一入口建议**：`Acer.login(username, password, key=None, captcha=None, *, mode: Literal['web', 'app'] = 'web')`。两种模式共享同一套 `is_logined`/`data`/`tokens` 状态与 Cookie 文件，`mode` 只决定登录/令牌接口和响应解析；后续 App 接口请求层统一从 `tokens` 取 `access_token`，没有时从 Cookie `old_token`/`token` 回退。

**关键判断**：

- App 登录接口本身**未观察到强制 `sign`**：用无效测试账号探测，非手机号/邮箱返回 `result=100001017`，未注册邮箱返回 `result=100001004`，均不是签名错误；这说明 `mode='app'` 在账号密码登录层面具备可行性（仅代表本次探测）。
- App 登录响应 `LoginInfo` 与 Web Cookie 的字段可以互相映射，因此两种模式可以统一到一个 `Acer` 会话；已用真实账号验证 Web 登录得到的 `api_at` 可直接作为 App 的 `access_token`。
- Cookie 文件保持旧格式兼容：优先用 Cookie 恢复；若 App 模式需要额外保存 `token`/`acPasstoken`/`acSecurity`，需在 `loading()` 中兼容旧文件，不破坏已有 `<username>.cookies`。
- `LoginService` 的短信、一键、第三方登录、手机号绑定、密码重置、扫码登录不进入首期统一登录；首期只做账号密码登录。

### 6.3 推送分析（消息中心保留，推送单列）

- **消息中心**：`GET /rest/app/notify/load`（`type`、`pCursor`）、`GET /rest/app/notify/clear`、`GET /rest/app/clock/r` 均为普通 HTTP，可纳入 P1/P2；与现有 `MyMessage` 的 Web 列表做适配。
- **站内实时/IM**：App 的 `KwaiIMManager` 复用 KwaiLink 长连接；现有 `acfunsdk.ws.AcIM`/`AcLiveRoom` 已覆盖协议层，可在 Python 中接收 IM/直播推送事件，不依赖 Android。
- **系统通知栏推送**：APK 通过小米/华为/OPPO/vivo/魅族推送与 `com.kwai.android.dispatcher.KwaiPush` 接收，`assets/push_config.json` 给出绑定/到达/点击/状态 4 个 HTTP 回调（`push.gifshow.com`）。这些依赖 Android 厂商推送 SDK、设备 token 与系统通知栏；纯 Python SDK 无法直接接收厂商推送。
- **建议**：首期实现消息中心轮询 + 复用 `AcIM` 实时消息；系统推送需要配套 Android 端或厂商推送服务端接入，暂不作为纯 Python 功能。若后续要支持推送 token 注册/回执，可把 4 个 HTTP 回调做成可选 helper，但“接收”仍受平台限制。

### 6.4 钱包查询与充值可行性

- **查询类全部保留**：`POST /rest/app/pay/wallet/balance`、`GET /rest/app/pay/coupon/userCoupons`、`userCouponRecords`、`payRecords`、`GET /rest/app/pay/deposit/products`、`giftsShow`、`POST /rest/app/pay/reward/resource/cardInfo`；直播钱包余额 `POST /rest/zt/live/pay/wallet/balance` 走 Azeroth，需 `__clientSign`，可作为 P3。
- **充值/支付类**：`pay/deposit/prepay`、`receiveGift`、`pay/reward/resource`、`new-bangumi/pay/*`、直播 `paidShow/pay`，以及 `GatewayPayApiService` 的 `/pay/account/app/...`、`/pay/gateway/app/cashier/...` 依赖支付 SDK、第三方收银台（微信/支付宝 SDK）、安装态参数和签名；`deposit/prepay` 只生成订单，真正支付需要 Android 收银台或第三方渠道。
- **建议**：查询接口全部做；充值/支付先不实现，若后续要做需单独立项（可能需要 Android 端配合或仅生成订单信息，无法保证脱离 Android 完成支付）。

### 6.5 进包

- 移除 `pyproject.toml` 中 `[tool.hatch.build] exclude` 的 `acfunsdk/app`；更新 `README.md` 与 `docs/development.md` 中“不打包进 wheel”的描述；构建后验证 wheel 含 `acfunsdk/app/*.py`。
- `acfunsdk/app` 从“调研占位”转为公开模块，需补 `mypy`/`ruff`/离线测试覆盖。

### 6.6 仍需确认（不阻塞首期）

1. 统一登录 mode 参数与 v2 Cookie 结构已实现并通过真实账号验证：Web/App 两种登录均成功，Web 的 `api_at` 可直接作为 App 的 `access_token`；App 登录需携带 App 公共 headers/query（否则服务端返回 302210085）。Web 的 `app` 页与 `personalInfo` 当前返回 403，已增加 App `personalInfo` 回退。
2. 系统通知栏推送是否需要投入 Android 配套方案；纯 Python 首期只做消息中心 + IM 实时。
3. 充值/支付是否接受“仅查询/仅生成订单”，还是需要专门评估 Android 收银台方案。

### 6.7 首期落地记录（2026-12-30）

- 新增 `acfunsdk/app/client.py` 的 `AcApp`，通过 `acer.app` 访问；已实现匿名只读 P0/P1 接口（导航、精选/发现、频道/标签、视频详情与播放信息、弹幕列表/轮询、搜索各类型、排行、番剧、文章、用户、直播基础信息等）及登录态只读查询。
- `acfunsdk/app` 已从 `pyproject.toml` 的构建排除项移除；`uv build` 生成的 wheel 已包含 `acfunsdk/app/*.py`。
- 新增 `tests/test_app_offline.py`（13 项）与 `tests/test_app_login_offline.py`（13 项）；全量离线测试 253 项通过，ruff/mypy 通过。
- 真实账号验证：Web/App 登录、v2 Cookie 恢复、`personal_info`、`message_load/clear`、`history_list`、`later_list`、`task_panel/task_completion`、`tag_stow_list`、`favorite_bangumi_feed`、`follow_feed`、`follow_douga_feed` 均返回 `result=0`；`wallet_*` 与 `comment/list` 即使已登录仍返回 `105001`（需要 App `sign`，暂保留 Web 回退）。
- 已补 `AcApp.danmaku(video_id)`：自动分页调用 App 弹幕列表并返回现有 `AcDanmaku`（数据项字段与 `Danmaku` 兼容）。
- 已补登录态只读查询：个人资料、消息中心读取/清空、时钟、历史、稍后再看、任务面板/完成状态、关注标签、钱包全部查询（余额/优惠券/券记录/支付记录/押金商品/礼包/打赏卡片信息）、追番/关注 feed、关注分组/粉丝列表、粉丝团勋章/用户信息、收藏夹/收藏列表、专辑、稿件管理列表；写操作仍未实现。
- 已补 `AcApp.video(douga_id)`，把 App `douga/info` 响应直接适配到现有 `AcVideo`（标题/封面/计数/分 P/UP 信息）；`article_info` 自动剥离 `ac` 前缀；弹幕列表默认改为 `resource_type=9`（resourceId 为 videoId）。
- 统一登录 `Acer.login(..., mode='app')` 已实现：Web 保持旧 Cookie 文件格式；App 走 `/rest/app/login/signin` + `/rest/app/token/get`，以 v2 结构保存 cookies/tokens/data；`loading()` 兼容旧格式与 v2；App 登录后 `acer.app` 直接复用 `uid`/`access_token`。
- 尚未实现：`comment/list`（105001 待解）、账号模块 App provider、系统推送、充值/支付、直播主播端；消息中心/钱包查询已封装，但钱包接口与 `comment/list` 当前可能返回 `105001`（需要 App `sign`）。

---

修订记录：v1.0（2026-12-30）待确认目录；v1.1（2026-12-30）按用户确认更新口径，补充凭证/推送/钱包分析，首期 P0/P1 进入实施；v1.2（2026-12-30）记录首期落地结果；v1.3（2026-12-30）补充统一登录 mode 实现记录；v1.4（2026-12-30）补充真实账号验证、登录健壮性与账号查询落地记录。
