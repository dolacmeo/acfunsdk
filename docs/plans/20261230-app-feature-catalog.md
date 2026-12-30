# AcFun App 功能目录（SDK 化对照）

> 状态：**待确认（未执行）**  
> 分支：`develop-app`（独立 worktree，不占用 `develop-saver`）  
> 日期：2026-12-30  
> 依据：[APK 7.11.0.1334 调研报告](../acfun-app-7.11.0.1334-research.md)、[441 条接口清单](../acfun-app-7.11.0.1334-endpoints.csv)、现有 [API 参考](../api.md)

## 1. 口径：哪些保留、后置、剥离

目标是做“**SDK 版的 App 能力**”，不是复刻 Android 客户端。判断标准：

- **保留**：服务端数据/账号能力，PC 端也能调用，且不依赖 Android 页面、系统权限或本地播放器。
- **后置**：依赖登录态、`sign`/`__NS_sig3`、人脸核验或写操作的接口；目录保留，默认排在 P2/P3。
- **剥离**：客户端专属能力（推送接收、开屏广告、本地播放/缓存、直播推流、图片编辑、人脸采集、支付收银台、设备指纹、日志埋点等）。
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
| 直播（观看端） | `AcLive`、`AcLiveUp`、`AcLiveRoom`/WS | `live/info`、`liveTabList`、`live/channel`、`schedule/*`（13 路径）+ `KwaiLiveService` 观看子集 | 复用 `AcLive`/`AcLiveUp`/`AcLiveRoom` + App live provider | **补齐观看端** P1/P2；开播/推流剥离 |
| 消息中心/IM | `MyMessage`、`AcIM`、`AcLiveRoom` | `notify/load`、`notify/clear`、`clock/r` + KwaiLink IM | 复用 `MyMessage`/`AcIM` + App notify provider | **补齐读取** P1；推送接收剥离 |
| 关注/粉丝 | `MyFollow`（Web） | `relation/follow`、`getFollows`、`getGroups`、`group`、`followBatch` | 复用 `MyFollow` + App relation provider | **补齐** P2 |
| 收藏/追番/历史 | `MyFavourite`、`MyAlbum`、`Acer.history`（Web） | `favorite/*`、`favorite/bangumiList`、`browse/history/*`（36 路径） | 复用 `MyFavourite`/`MyAlbum` + `MyHistory` | **补齐** P1/P2 |
| 稍后再看 | 无独立模块 | `waitingList`、`addWaiting`、`cancelWaiting`（3 路径，`LaterPageList`/`LaterContentManager`） | 新增 `MyLater` | **新增** P1/P2 |
| 任务/资产 | `Acer.signin`、`Acer.acoin`、`BananaMall`；`app_apis` 仅 URL | `task/taskPanel`、`reportTaskAction`、`receive*TaskAward`、`user/signIn`、`clock/r`、`pay/wallet/balance`（28 路径） | 新增 `MyTask`、`MyWallet`（只读） | **补齐** P1/P2；支付交易剥离 |
| 创作中心/弹幕管理 | `MyContribute`、`MyDanmaku`（Web；发布为占位） | `ContributionService` 25 路径、`manage/*`、`new-danmaku` 管理子集 | 复用 `MyContribute`/`MyDanmaku` + App provider | **补齐只读** P1/P2；发布/上传 P3 |
| 粉丝团/勋章 | `MyFansClub`（Web） | `fansClub/*`（10 路径） | 复用 `MyFansClub` + App provider | **补齐** P2 |
| 辅助/保存 | `saver`、`AcReport`、`AcHelp`、`AcInfo`、`AcDoodle`、`AcAcademy`、`AcLab`、`AcScreeningRoom` | `exposures/spam` 等 | 复用现有；`AcReport` 可补 App 举报 | **复用为主** |

## 3. App 版目录（按 SDK 模块，建议 API 名称为示意）

### 3.1 入口与会话

| 建议对象/方法 | App 接口 | 现有对照 | 优先级 |
| --- | --- | --- | --- |
| `acer.app` / `AppClient` | 统一 `https://api-new.app.acfun.cn`、公共 query/headers | 新增；复用 `Acer` 的 token/cookie | P0 |
| `acer.app.home.nav()` | `GET /rest/app/configuration/navigationBar` | 现有 `app_apis.nav_bar` 仅 URL | P0 |
| `acer.app.home.search_recommend()` | `GET /rest/app/search/recommend` | 现有 `app_apis.search_recommend` | P0 |

剥离：`system/startup`、`abTest/config`、`system/applist`、`system/speed`、`app_download`、更新/安装、设备信息采集、KSecurity/MXSec 签名实现（只保留请求层内部处理）；`LoginService` 的短信/一键/第三方登录、手机号绑定、密码重置、扫码登录等也不纳入 App 目录，登录继续沿用现有 `Acer` 的 Web 登录与 Cookie 体系。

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
| `AcDanmaku.list(resource_id, resource_type, ...)` | `POST /rest/app/new-danmaku/list` | 现有 `AcDanmaku` 用 Web | P0（已验证） |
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

### 3.6 直播（只保留观看端）

| 建议对象/方法 | App 接口 | 现有对照 | 优先级 |
| --- | --- | --- | --- |
| `AcAppLive.info(author_id)` / `tabs(...)` / `channels(...)` | `POST /rest/app/live/info`、`liveTabList`、`live/channel` | 现有 `AcLive`/`AcLiveUp` 为 Web | P1 |
| `AcAppLive.schedule_list(time)` / `schedule_info(activity_id)` / `reserve(...)` | `live/schedule/list`、`info`、`reserve` | 无 | P1/P2 |
| `AcAppLive.start_play(author_id)` / `get_play_urls(live_id)` | `POST /rest/zt/live/startPlay`、`getPlayUrls` | 现有 `AcLive`/WS 可看直播 | P1 |
| `AcAppLive.audience_comment(...)` / `like(...)` / `gift_list(...)` / `gift_send(...)` / `watching_list(...)` | `KwaiLiveService` 观看子集 | 现有直播发送/点赞/礼物走 Web | P2 |
| `AcLiveRoom` / `AcIM` | 现有 WS 协议 | 复用；App 用 KwaiLink（`Global.ZtLiveInteractive.CsCmd`/`Push.ZtLiveInteractive.Message`） | 复用并复核 |

剥离：直播开播/推流（`liveself`、`startPush`、`stopPush`、`authorAuth`、`authorLiveConfig`、`ksmedialivekit`）、主播管理（manager/kick/authorChat）、付费直播（`paidShow`）、红包（`redpack`）、PK、主播端 OBS/推流配置。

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

剥离：推送接收（`push_config.json` 4 个回调、厂商推送、通知栏/角标）、消息通知设置（`notify/updateMessageNotifyConfig`、`updateMessageDisplayConfig`、`updateFollowedReplyPrivateMessageConfig`、`getMessageConfig`）、自动回复、消息红点/推送 token 绑定。

### 3.8 个人中心与资产

| 建议对象/方法 | App 接口 | 现有对照 | 优先级 |
| --- | --- | --- | --- |
| `MyHistory.list(resource_types, pcursor)` / `delete(...)` / `delete_all(...)` | `browse/history/list`、`delete`、`deleteAll` | 现有 `Acer.history` 为 Web | P1/P2 |
| `MyLater.list(pcursor, count)` / `add(resource_id, resource_type)` / `remove(resource_ids, resource_type)` | `waitingList`、`addWaiting`、`cancelWaiting` | 无；`LaterPageList`/`LaterContentManager` 已确认 | P1/P2 |
| `MyTask.panel()` / `completion()` / `report_task(...)` / `receive_*_award(...)` | `task/taskPanel`、`taskCompletionStatus`、`reportTaskAction`、`receiveNewbieTaskAward`、`receiveTaskAward`、`receiveLimitedTaskAward` | 现有 `app_apis.task_panel` 仅 URL | P1/P2 |
| `MyTag.list(...)` / `recommend(...)` / `categories()` / `follow(...)` / `unfollow(...)` / `batch_follow(...)` | `user/getStowTagList`、`tag/getRecommendList`、`tag/getCategoryList`、`user/stowTag`、`unStowTag`、`batchStowTag` | 无 | P1/P2 |
| `MyWallet.balance()` | `POST /rest/app/pay/wallet/balance` | 现有 `Acer.acoin` 为 Web | P2（只读，可选） |
| `MyContribute` App provider：`my_videos(...)` / `my_articles(...)` | `user/resource/query`、`manage/getVideoList`、`manage/getDougaList` | 现有 `MyContribute` 为 Web；发布占位 | P1/P2 |
| `MyDanmaku` App provider：`advanced_config` / `advanced_setup` / `forbidden_words` / `danmaku_list` / `protect` / `delete` | `new-danmaku/*`、`manage/searchDanmaku` | 现有 `MyDanmaku` 为 Web | P2 |
| `MyAlbum` App provider | `arubamu/my/list`、`add`、`modify`、`delete`、`content/*` | 现有 `MyAlbum` 为 Web | P2 |
| `BananaMall` | App 未发现独立商城接口（可能 H5） | 复用现有 Web `BananaMall` | 复用 |

剥离/后置：支付收银台、押金、优惠券、充值、提现、打赏/付费直播、直播红包、道具/周边商城交易、免流量服务、好友邀请/权益中心（运营活动）；个人资料编辑（昵称/头像/签名/封面）若要做放 P2，隐私/青少年模式/设置/手机号/密码不在本目录。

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
5. **持续剥离**：推送、开屏/广告、本地播放/缓存、直播推流/主播管理、支付交易、图片/视频编辑、人脸/实名、设备/日志/安全 SDK。

## 6. 待确认

1. App 版目录是否按“**复用现有内容类 + 新增 `acer.app` 入口和账号 provider**”的方式落地？（推荐；避免复制一套 `AcVideo`/`AcComment`）
2. 首期是否只做**匿名只读 P0/P1**，登录态与写操作全部后置？
3. 直播是否只保留**观看端**，开播/推流/主播管理/付费直播/红包全部剥离？
4. 消息中心是否保留**读取**（`notify/load`、`notify/clear`），只剥离推送接收与通知设置？
5. 钱包是否只保留**余额查询**，支付/押金/优惠券/充值/付费直播全部剥离？
6. 任务中心/稍后再看/标签关注是否纳入 App 首批？（目录已列，建议 P1/P2）
7. `acfunsdk/app` 目前被 `pyproject.toml` 排除出 wheel；App 功能最终是否要进入 wheel？

---

修订记录：v1.0（2026-12-30）待确认目录；依据 APK 7.11.0.1334 与现有 SDK 文档。
