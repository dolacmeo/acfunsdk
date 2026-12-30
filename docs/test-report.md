# acfunsdk 功能测试报告

> 测试日期：2026-12-30  
> 测试对象：`develop-ws` 工作区（基于提交 `4025cc2`，包含未提交的 WS 修复、真实登录态 IM 修复及本轮实测修复）  
> 测试环境：Windows、Python 3.10.11、pytest 9.2.0；真实登录态使用专用测试账号，凭据不入库；测试结束后临时 Cookie、脚本与验证环境均已清理。

## 一、测试概览

| 测试层次 | 范围 | 最终结果 |
| --- | --- | --- |
| 离线自动化测试 | `pytest tests -m "not integration"`（协议编解码、假服务端、HTTP 解析、WS/IM、默认播放器等） | ✅ **227 passed, 234 deselected** |
| 静态检查 | `ruff check acfunsdk tests examples`；`mypy`（安装项目依赖的环境） | ✅ 通过（ruff 0 error，mypy 0 error / 19 source files） |
| 真实集成测试（pytest） | `test_acer_authenticated.py`；`test_acer_visitor.py` + `test_ws_integration.py` + `test_index_dom.py` | ✅ **5 passed**；**15 passed, 2 deselected** |
| 真实账号全量实测（脚本） | 188 项检查，覆盖登录、内容解析、评论弹幕、直播与取流、直播 WS、账号中心、异步、辅助页面、IM 等 | ✅ 初测 172 通过 / 16 失败；逐项定位修复后，所有可执行项复验通过（详见第三、四节） |
| 复验与补测 | 22 项修复复验 + 视频点赞/投蕉、`auto_signin`、帮助详情等补测；后续完成涂鸦评论 ego 浏览器核查与 `play()` 默认播放器改造 | ✅ 21/22 通过（唯一失败为涂鸦评论服务端 502）；补测全部通过；默认播放器解析与调用逻辑由离线测试覆盖 |
| 构建与安装冒烟 | `uv build` 生成 wheel + sdist；全新 Python 3.10 venv 安装 wheel 并导入 | ✅ 通过（`acfunsdk 0.10.0`，`Acer`/`AsyncAcer`/`AcFun`/`AcIM`/`AcLiveRoom`/proto 导入正常） |
| GitHub Actions CI | lint、test/build（Python 3.10–3.14） | ✅ 此前提交 `25666c5` 的 run `52651251649` 全绿；该提交已按用户要求回退，本轮修复后本地全量校验通过（工作区未提交，未重新触发远端 CI） |

## 二、功能大类测试结果

| 功能大类 | 主要功能 | 真实账号实测内容 | 最终结果 |
| --- | --- | --- | --- |
| 基础与登录 | `Acer` 初始化、访客会话、账号密码登录、Cookie 保存/加载、`update_token`、`setup_signature`、`acoin`、`signin`、`auto_signin`、`history`/`history_del_all`、`like_add`/`like_delete`、`throw_banana`、`get_async`、登出、关闭/上下文管理、代理/超时配置 | 登录、Cookie 重载、令牌更新、签名修改、签到、香蕉币、历史、视频点赞/取消、投蕉、登出、上下文管理、`auto_signin` 全部实测 | ✅ 通过（签名无法清空为空串，已在方法文档注明可用不可见字符） |
| 内容解析与路由 | `AcFun.get()`：视频、文章、合辑、番剧、UP 主、动态、直播、分享链接、涂鸦、搜索、首页、直播首页、频道、排行榜、番剧列表；`AcFun.resource()` | 9 类内容 URL + 6 类页面 URL 全部解析为预期对象且 `is_404=False`；视频分P清晰度/播放地址/雪碧图/热力图/推荐/频道，文章/番剧/合辑/动态/UP 主各字段，`resource()` 映射 | ✅ 通过 |
| 评论与弹幕 | 评论列表/楼层/热评/查找、点赞/取消、发表/删除（含回复）；弹幕列表/字段/点赞取消/屏蔽词/屏蔽发送者、发送弹幕；`MyDanmaku` 高级设置、屏蔽词增删、弹幕搜索、保护、删除 | 评论拉取 46 条主评论 + 5 条热评，点赞/取消、发表并删除、按楼层删除、回复并删除；弹幕点赞/取消、屏蔽词/发送者屏蔽及撤销、发送并删除；高级弹幕设置切换并恢复、屏蔽词增删、弹幕删除 | ✅ 通过（弹幕保护仅自有视频可用，测试账号无投稿，未测） |
| 直播（HTTP 与取流） | 直播列表/直播间信息、标题/开播时间、清晰度列表、拉流地址、FLV 流、礼物列表、点赞、送礼、余额、粉丝勋章、主播投稿、举报码表、播放器入口 | 列表（raw/obj）、直播间字段、`m3u8_url`（返回 FLV 自适应流）、流式 GET 200 + `FLV` 头、礼物列表 48 个、点赞、送礼（1 根香蕉）、余额、勋章信息、主播投稿、`play()` 默认播放器解析与缺文件报错、举报码表与非法 code 校验 | ✅ 通过（举报未实际提交，见第七节） |
| 直播 WebSocket | `AcLiveUp.watch()`、`events()`、`on_event`、`filters`、`log_path`、心跳重连、`AcLiveScreen`/`AcLiveDanmaku`/`AcLiveReader` 旧入口 | `on_event` 模式推送弹幕后收到自己的评论事件；`events()` 收到事件；`filters` 启动正常；`log_path` 写入推送的弹幕；旧版 `AcLiveDanmaku` 落盘、`AcLiveScreen` stdout 输出 | ✅ 通过 |
| 私信 WebSocket（IM） | `AcIM` 握手、会话列表、打开/关闭会话、拉取历史、发送文本、发送图片、事件队列、图片上传、重连 | `ready=True`、会话列表 4 个、`open_session`、`pull_messages`、`send_text`（`clientSeqId`/`messageTimestamp`/`seqId`）、`send_image`（另含 `content`）、`close_session` | ✅ 通过 |
| 账号中心 | 消息中心 7 类、关注/粉丝、关注分组、特别关注、收藏与收藏夹、合辑 CRUD、投稿中心、弹幕管理、粉丝团、香蕉商城、动态 | 消息列表与 `obj=True` 变体；关注分组增/改名/删、关注/取关、特别关注开/关；视频/文章/番剧/合辑收藏 add/cancel 往返；收藏夹分组 CRUD；合辑增/改/加内容/移除/删除；投稿列表、数据中心、直播配置（无权限 `129017`）；商城列表/道具/无效下架；粉丝团；动态 feed | ✅ 通过（部分写操作受账号权限/无数据限制，见第七节） |
| 异步接口 | `AsyncAcer`：`get`、`video`、`comment`、`danmaku`、`get_async`、异步上下文 | 真实网络下 `get`/`video` → `AcVideo`、`comment` → `AcComment`、`danmaku` 拉取 577 条、`get_async` → `AcArticle` | ✅ 通过 |
| 辅助页面与工具 | 搜索/用户搜索/昵称检查、首页区块、频道、排行榜、番剧列表、文章流、下载页、帮助中心、阿普学院、实验室/放映室、涂鸦页、`AcLink`/`AcImage`/`AcInfo` | 各页面与方法均真实调用；帮助中心取到真实问题详情；放映室获取视频；涂鸦投票数据正常；涂鸦评论用 ego 浏览器核查（评论区组件仍在但接口失败，部分活动未挂载） | ✅ 通过（涂鸦评论接口当前 502/部分活动未启用，见第六节） |
| 协议编解码 | 帧头、AES 加解密、gzip、Protobuf、`ProtosMaker` 响应映射 | 离线自动化测试 + 真实直播/IM 链路验证 | ✅ 通过 |
| 工程与发布 | 懒加载、wheel/sdist 构建与安装、proto 生成脚本、CI（lint/test/build）、publish 工作流（仅 `main` 允许发布） | 离线 227 项、ruff/mypy、真实集成 5 + 15、构建 wheel/sdist 并在全新 venv 安装导入 | ✅ 通过 |

## 三、真实账号全量实测明细（188 项）

### 1. 基础与登录

- 登录成功：`is_logined=True`、`uid` 为 `int`、`tokens` 含 `ssecurity/api_st/api_at`、`did` 以 `web_` 开头，9 个账号子模块初始化正常。
- `Acer(loading=用户名)` 从 Cookie 重新加载成功；`update_token()` 正常；`acoin()`、`signin()` 正常。
- `setup_signature()` 可修改并刷新到 `acer.data['signature']`；平台不支持清空为空串/纯空白（返回成功但不生效），已在方法文档中说明可用不可见字符（如 `'\u3000'` 全角空格）替代，当前签名即不可见全角空格。
- `history()`、`history_del_all()`、`like_add/like_delete`（视频点赞/取消）、`throw_banana`（投蕉 1 根，余额 42→41）、`get_async()`、`auto_signin=True`、上下文管理器、`logout()` 全部通过。
- 未登录访客模式与 `NO_PROXY` 环境问题由仓库集成测试覆盖（见第五节）。

### 2. 内容解析与路由

- `AcFun.get()` 覆盖：视频、文章、合辑、番剧、UP 主、动态、直播、分享链接、涂鸦（9 类内容）以及首页、直播首页、搜索、排行榜、番剧列表、频道（6 类页面），全部返回预期对象。
- 视频：标题/播放/点赞/收藏/投蕉/分享/评论数/创建时间/二维码/移动端链接与二维码；`video_list`、`recommends`、`AcChannel`、`VideoItem.quality`、`m3u8_url`（清晰度字典与 `(url, backups)` 元组，HLS 地址 HTTP 200）、`scenes`、`hotspot`、`loading`、`play()` 默认播放器解析/缺文件报错、`save_all` 未配置保存目录抛 `RuntimeError`（内置 saver）。
- 文章：标题/标签/正文/封面/推荐/`AcWen`/`AcChannel`。
- 番剧：标题/封面/`cover_image`/各项计数/`bangumi_data`/`bangumi_list`/`episode_data`/`season`/`get_part_list`（42 集）/`video(0)`。
- 合辑：`info`/计数/标题/封面/UP 信息/`up()`/`list()`。
- 动态：`title`/`moment_data`/`source_data`/`source_obj`/`source_describe`/`mobile_url`/`mobile_qrcode`。
- UP 主：`name`/`avatar`/`loading`/`video`/`article`/`album`/`following`/`followed`/`AcLive`。
- 首页 `nav_list`/`get('footer')`/`get('douga')`/`get('monkey_recommend')`；频道视频列表（29 条）/区块内容/文章流（10 条）/排行榜；排行榜 `contents`/`ups`/`channel`；番剧列表 5 条；文章流 10 条。
- 搜索（30 条）、用户搜索（7 条）、昵称检查（已占用返回 False）；下载页 7 个方法；帮助中心初始化/分类/问题详情；阿普学院讲师；实验室主题；放映室 16 个放映单并取到视频；涂鸦页（标题/1 视频/14 图片/9 按钮/投票数据）；`AcLink`/`AcImage` 容器解析；`AcInfo` 常量。

### 3. 评论与弹幕

- 评论：`get_all_comments(max_pages=1)` 拉到 46 条主评论 + 5 条热评；`get_all_floors` 46 条；`hot`/`list`/`get(floor)`/`find(commentId)`/字段读取/作者 `up()`。
- 评论点赞/取消往返成功；发表评论 → 查找 → 删除；再发表一条并按楼层删除；回复评论 → 查找 → 删除。
  - 说明：首次连续发表 3 条时回复返回 False（短时间写入触发服务端限制），等待后使用同一 SDK 接口重试成功并删除，非 SDK 缺陷。
- 弹幕：目标弹幕字段/`up()`/`repr`；点赞与取消；按文本屏蔽与移除；屏蔽发送者与移除。
- 弹幕发送（`AcDanmaku.add`）成功，随后按弹幕 ID 删除并确认列表不再出现。
- `MyDanmaku`：`advance_config`、`advance_setup(4)` 后配置变为 4、再恢复为 1；`forbidden_add` → 列表出现 → `forbidden_del` → 列表移除；`advance_list`/`danmaku_list` 正常返回。
- `danmaku_protect`：仅 UP 主自有视频可调整弹幕级别；测试账号无投稿，按用户要求不再测试（不计为失败）。

### 4. 直播与取流

- `AcLive.list()`（raw/obj）与 `get(uid)`；直播间字段（标题/主播/封面/二维码/移动端链接/开播时长/投稿/勋章/余额）。
- `live.live.m3u8_url()` 返回 FLV 自适应流地址；流式 GET 返回 200、`Content-Type: video/x-flv`，前 3 字节为 `FLV`；`m3u8_url(only_url=False)` 返回完整清晰度字典；`gift_list()` 返回 48 个礼物。
- 点赞成功；送礼成功（选择 1 香蕉礼物，余额 23→22）；投蕉成功（1 根，42→41，期间签到/奖励使余额增加）。
- `play()` 默认播放器：本机注册表解析到 PotPlayer 命令（`"C:\Program Files\Daum\PotPlayer\PotPlayerMini64.exe" "<url>"`），`Popen` 调用由离线单测 mock 验证，未实际弹出播放器窗口；`play(不存在路径)` 抛 `FileNotFoundError`；举报码表获取成功，非法 code 抛 `ValueError`（未实际提交举报）。
- WS：`watch(on_event=...)` 进入房间后推送测试弹幕，收到自己的 `CommonActionSignalComment` 事件；`watch().events()` 收到 8 个事件；`watch(filters=...)` 启动正常；`watch(log_path=目录)` 将推送的弹幕写入日志；旧版 `AcLiveDanmaku.enter_room` 落盘成功、`AcLiveScreen.enter_room` 输出到 stdout 成功。

### 5. 账号中心

- 消息：`unread`、`reply`/`like`/`at`/`gift`/`notice`/`system` 全部调用；`notice(obj=True)` 20 条、`system(obj=True)` 1 条。
- 关注：`groups`、`group_add`/`group_rename`/`group_remove`（新建→改名→删除全链路）、`add`/`remove`、特别关注开/关（需先关注，顺序验证通过）、`my_fans`；`AcUp.follow_add`/`follow_remove`。
- 收藏：`video_groups`；收藏夹分组增/改名/删；视频/文章/番剧/合辑 `add` → 列表出现 → `cancel` → 列表消失，四种类型全部往返通过；`video_list`/`article_list`/`bangumi_list`/`album_list` 正常返回。
- 合辑：新建 → 更新 → 添加视频 → 移除内容 → 删除合辑，全链路通过。
- 投稿中心：`my_articles`/`my_videos`（均为空）、`data_center`、`data_center_detail`（video/article/live）、`get_live_config`（账号无直播权限，返回 `129017 没有直播权限`）；`post_article`/`post_video` 为占位返回 `None`。
- 弹幕管理：见第 3 节。
- 香蕉商城：`shop_list`、`my_items`（无道具）、`set_item(无效 ID)` 返回 False；`my_orders` 未实现，按设计抛 `PermissionError`。
- 粉丝团：`medal_list`（空）、`medal_info`（正常返回）；账号无勋章，`medal_wear` 无法有效验证。
- 动态：`MyMoment.set_tab`/`feed`（raw 与 obj 各 5 条）。

### 6. 异步、辅助页面与 IM

- `AsyncAcer`：`get`/`video`/`comment`/`danmaku`/`get_async` 全部通过（异步拉取弹幕 577 条）。
- 辅助页面：搜索、用户搜索、昵称检查、首页、频道、排行榜、番剧列表、文章流、下载、帮助、学院、实验室、放映室、涂鸦、链接/图片/信息全部通过；涂鸦评论接口返回 502，ego 浏览器核查结论见第六节。
- IM：`AcIM` 握手就绪；`get_sessions(refresh=True)` 会话 4 个；`open_session(self)`、`pull_messages(self, 0, maxSeq)`（1 条）、`send_text`、`send_image`（1x1 PNG）、`close_session` 全部成功；返回字段为 `SendMessageResponse`。

## 四、初测 16 项失败的归因

| 归因 | 数量 | 项目 | 处理结果 |
| --- | --- | --- | --- |
| 脚本调用问题（把属性当方法、选错对象） | 6 | `video.mobile_url`、`video.mobile_qrcode`、`video.video_list`、`moment.mobile_url`、`moment.mobile_qrcode`、`channel.blocks_list` | 更正调用方式后复验通过（均为 property 或应使用主频道） |
| 真实 SDK 缺陷 | 5（另含 4 项取消收藏、3 项收藏列表路径） | `get.rank` 无尾斜杠 URL；弹幕发送/管理接口 403；`advance_setup` 403；`forbidden_add/del` 403；收藏取消失败 | 已修复并真实账号复验通过（见第五节） |
| 测试时序/限流 | 3 | 评论回复（连续发表限流）、关注分组（列表延迟）、特别关注（需先关注） | 等待/调整顺序后复验通过，非 SDK 缺陷 |
| 平台限制 | 1 | 签名无法清空为空字符串 | 已在 `setup_signature` 文档注明，可用不可见字符；当前签名保留不可见全角空格（见第六节） |
| 服务端不可用 | 1 | 涂鸦评论接口 502（ego 浏览器确认评论组件仍在但接口失败，部分活动未挂载） | 非 SDK 问题，见第六节 |

## 五、本轮发现并修复的 SDK 问题

| 问题 | 现象 | 修复 | 真实账号复验 |
| --- | --- | --- | --- |
| `MyFavourite.cancel()` 取消收藏失败 | 视频/文章/番剧/合辑取消均返回 False（视频 `result=11 网络错误`），收藏无法移除 | 视频改用 `POST /rest/pc-direct/favorite/resource/remove`（`resourceId` + `delFolderIds`）；番剧/文章/合辑改用 `POST /rest/pc-direct/unFavorite`（`resourceIds` 复数 + `resourceType`） | 四种类型 add→列表出现→cancel→列表消失全部通过，最终收藏列表全 0 |
| `MyFavourite.article_list()` / `bangumi_list()` / `album_list()` 解析失败 | 接口多了一层 `/resource/` 返回 404 HTML，`json()` 抛 `JSONDecodeError` | 去掉 `/resource/`，改为 `/rest/pc-direct/favorite/{articleList,bangumiList,albumList}` | 三个列表接口正常返回 |
| `MyMessage.notice()` 解析报错 | 真实公告中存在无 `<a>` 链接的条目，`item.select_one(...).a.attrs` 抛 `AttributeError` | 无链接时 `content_url` 置为空字符串 | `notice()` 返回 20 条，`notice(obj=True)` 正常 |
| `MyDanmaku` 写接口 403 | `advance_setup`、`forbidden_add/del`、`danmaku_protect`、`danmaku_del` 缺少 `Referer`/`Origin`，`member.acfun.cn` 返回 403 纯文本 | 统一加 `Referer: https://member.acfun.cn/inter-active/danmaku-setting` 与 `Origin: https://member.acfun.cn`；兼容 `{"errMsg": {...}, "isError": true}` 错误响应并抛出带错误码/信息的 `WabbyWabbo` | 高级设置切换并恢复、屏蔽词增删、弹幕发送/删除通过；`danmaku_protect` 仅自有视频可用（账号无投稿，未测；错误响应解析已由离线测试覆盖） |
| `AcFun.get()` 排行榜 URL 识别失败 | 无尾斜杠的 `/rank/list?...` 返回 `AcLink` 而非 `AcRank`；`pcid`/`cid=-1` 未转换为 `None` | 兼容无尾斜杠 URL；修正 `-1` 判断为 `None` | `AcFun.get('https://www.acfun.cn/rank/list?pcid=-1&cid=-1&range=DAY')` 返回 `AcRank`，`contents()` 50 条 |
| `Message.Send` 响应类型（此前修复，本轮再次实测） | 真实响应为 `SendMessageResponse`，旧映射按 `Message` 解析会静默错位 | 已映射为 `SendMessageResponse` 并补测试 | `send_text`/`send_image` 返回字段正确 |

以上修复均配有离线回归测试（`tests/test_api_offline.py`、`tests/test_review_fixes.py` 等）；WebSocket 复审后补充了连接复用、重启竞态、重连终态、背压与事件回调等回归测试，离线测试由 207 项增至 **227 项**。

### 后续改进（用户反馈）

- **播放器**：`LiveItem.play()` / `VideoItem.play()` 不再强制 PotPlayer——`player_path` 可省略，省略时读取系统默认播放器（Windows 注册表默认关联命令 → `Popen`；读不到时 `os.startfile`；macOS `open`；其他 `xdg-open`）；传入路径时仅文件名含 `potplayer` 才附带 `/title`，兼容 VLC/mpv 等。**Breaking**：关键字参数 `potplayer_path=` 改为 `player_path=`（位置参数不变）。
- **签名**：`Acer.setup_signature()` 文档已注明平台不支持清空为空串/纯空白（返回成功但不生效），可传入不可见字符（如 `'\u3000'` 全角空格）。
- **涂鸦评论**：ego 浏览器核查确认评论组件仍在（另一活动页有评论区并请求接口），但 `zt.gifshow.com/rest/zt/comment/list` 接口失败（页面显示“获取评论信息失败”）；测试活动未挂载评论组件。非 SDK 缺陷。
- **弹幕保护**：仅自有视频可调整弹幕级别，测试账号无投稿，不再测试。

## 六、最终校验数据

- 离线测试：`227 passed, 234 deselected`
- `ruff check acfunsdk tests examples`：`All checks passed!`
- `mypy`：`Success: no issues found in 19 source files`
- 真实集成测试：`test_acer_authenticated.py` **5 passed**；`test_acer_visitor.py` + `test_ws_integration.py` + `test_index_dom.py` **15 passed, 2 deselected**
- 修复复验：22 项检查中 21 项通过，唯一失败为涂鸦评论接口服务端 502；补测视频点赞/取消、投蕉、`auto_signin`、帮助中心问题详情等全部通过
- 构建与安装：`uv build` 成功生成 `acfunsdk-0.10.0.tar.gz` 与 `acfunsdk-0.10.0-py3-none-any.whl`；全新 Python 3.10 venv 安装 wheel 后导入 `Acer`/`AsyncAcer`/`AcFun`/`AcIM`/`AcLiveRoom` 及 proto 成功，版本号 `0.10.0`

## 七、测试副作用、清理与限制项

- **账号副作用**：真实测试发送了 1 个 1 香蕉礼物、投了 1 根香蕉（账户香蕉余额 42→41，期间签到/奖励使余额增加）；其余测试数据均已清理并复核：收藏列表全 0、关注分组仅剩“未分组”、合辑已删除、评论/回复/弹幕已删除、关注/取关与特别关注已恢复。
- **签名限制**：账号原签名应为空；AcFun 的 `updateSignature` 对空字符串/纯空白返回 `result=0` 但不生效（平台不支持清空）。已在 `Acer.setup_signature()` 文档中说明，可用不可见字符替代；当前签名保留为一个不可见的全角空格（`\u3000`）。
- **涂鸦评论接口**：`doodle.comment_feed()` 请求的 `zt.gifshow.com/rest/zt/comment/list` 返回 502 Bad Gateway（多次重试、带不同 Referer/Origin 均 502）。用 ego 浏览器核查：涂鸦评论功能并未整体下线——另一个涂鸦活动页（`hd.acfun.cn/doodle/XRMBpDaR.html`，ACFUN声唱）仍有评论区并请求该接口，但页面显示“获取评论信息失败。请点击[这里]重试”；本次测试活动（阴阳师-巧塑万象建模活动）的 `__schema__` 中残留一个未挂载的 `PcAcfunComment` 元素（`objectId` 为空、无父容器引用），页面没有评论入口。结论：评论后端当前不可用，部分活动未启用评论组件；SDK 方法本身无问题。
- **弹幕保护**：`danmaku_protect` 仅 UP 主自有视频可调整弹幕级别；测试账号无投稿，按用户要求不再测试（不计为失败）。
- **未实际提交的写操作**：举报（直播主播/观众、评论/弹幕/内容举报）与意见反馈未提交，避免产生虚假举报/反馈；`liveup.report_host/report_audience` 仅验证码表与非法 code 抛 `ValueError`，`AcReport.submit/feedback` 的参数校验由离线测试覆盖。
- **播放器**：`LiveItem.play()`/`VideoItem.play()` 已改为 `player_path` 可选；省略时使用系统默认播放器（Windows 读取 `.m3u/.m3u8/.mp4` 默认关联命令，读不到时 `os.startfile`；macOS `open`；其他 `xdg-open`），传入路径时仅文件名含 `potplayer` 才附带 `/title`。默认播放器命令解析与 `Popen` 调用已由离线测试验证，未实际弹出播放器窗口。
- **依赖外部条件未实测**：`save_all` 已改为内置 `acfunsdk.saver`（未配置保存目录抛 `RuntimeError`，离线/契约测试已覆盖；真实下载与 ffmpeg 录制仍取决于外部条件）；`medal_wear` 需要已拥有勋章（账号无勋章）；`BananaMall.set_item` 需要已拥有道具（账号无道具，仅验证无效 ID 返回 False）；`BananaMall.my_orders` 未实现（按设计抛 `PermissionError`）；`post_article`/`post_video` 为占位未实现。
- **旧版 `AcWebSocket`**：底层兼容类未单独直连验证；其连接层由 `AcLiveRoom`/`AcIM` 真实链路覆盖，兼容接口由离线测试覆盖。
- **环境提示**：本机 `NO_PROXY` 含 `[::1]` 时 httpx 会报 `Invalid port: ':1]'`，运行登录态集成测试/帮助中心前需清空代理环境变量，这不是 SDK 缺陷。
- **仓库状态**：测试与修复期间未提交任何代码；`develop-ws` 仍指向 `4025cc2`，上述修复与本文档保留为未提交的工作区改动。
