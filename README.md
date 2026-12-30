# acfunsdk - **UNOFFICIAL**

[![PyPI](https://img.shields.io/pypi/v/acfunsdk.svg)](https://pypi.org/project/acfunsdk/)
[![Python](https://img.shields.io/pypi/pyversions/acfunsdk.svg)](https://pypi.org/project/acfunsdk/)
[![License](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![CI](https://github.com/dolaCmeo/acfunsdk/actions/workflows/ci.yml/badge.svg)](https://github.com/dolaCmeo/acfunsdk/actions/workflows/ci.yml)

<br />

<p align="center">
<a href="https://github.com/dolaCmeo/acfunsdk">
<img height="100" src="https://s3.dualstack.us-east-2.amazonaws.com/pythondotorg-assets/media/files/python-logo-only.svg" alt="">
<img height="100" src="https://ali-imgs.acfun.cn/kos/nlav10360/static/common/widget/header/img/acfunlogo.11a9841251f31e1a3316.svg" alt="">
</a>
</p>

<br />

acfunsdk 是 **非官方的 [AcFun弹幕视频网][acfun.cn]** Python 库，用于获取 AcFun 内容、搜索排行、评论弹幕、直播与常用账号接口，提供同步与异步两种调用方式。

> 声明：`acfunsdk`是python的学习工具，并未破解任何acfun相关内容。代码完全公开，仅用于交流学习。
> 如涉及版权等相关问题，请遵守acfun相关协议及法律法规。如有bug或其他疑问，欢迎发布[issues][Issue]。

更完整的指南、API 说明与开发文档见：[docs/guide.md](docs/guide.md)、[docs/api.md](docs/api.md)、[docs/development.md](docs/development.md)。

- - -

## 目录

- [简介](#简介)
- [安装](#安装)
  - [从 PyPI 安装](#从-pypi-安装)
  - [从源码开发（uv）](#从源码开发uv)
- [快速开始](#快速开始)
- [核心概念](#核心概念)
  - [Acer](#acer)
  - [AcFun 对象工厂](#acfun-对象工厂)
  - [内容对象与 data 预填参数](#内容对象与-data-预填参数)
- [内容类型与路由](#内容类型与路由)
  - [acer.get() 路由表](#acerget-路由表)
- [常用示例](#常用示例)
  - [视频](#视频)
  - [文章](#文章)
  - [合辑](#合辑)
  - [番剧](#番剧)
  - [UP 主](#up-主)
  - [动态](#动态)
  - [直播](#直播)
  - [评论](#评论)
  - [弹幕](#弹幕)
  - [搜索、排行、频道与首页](#搜索排行频道与首页)
  - [App 接口（`acer.app`）](#app-接口acerapp)
  - [消息](#消息)
  - [账号中心](#账号中心)
- [登录与 Cookie](#登录与-cookie)
- [配置参数](#配置参数)
- [异步](#异步)
  - [Acer.get_async](#acerget_async)
  - [AsyncAcer](#asyncacer)
- [WebSocket（直播事件与私信）](#websocket直播事件与私信)
- [异常](#异常)
- [测试](#测试)
  - [AcSource 地址探测](#acsource-地址探测)
- [开发](#开发)
- [已知限制](#已知限制)
- [相关组件](#相关组件)
- [依赖库](#依赖库)
- [参考与鸣谢](#参考与鸣谢)
- [About Me](#about-me)

## 简介

- **Python >= 3.11.5**（支持至 3.14，CI 覆盖 3.11–3.14），本体请自行[下载安装][python]。
- **同步为主、异步兼容**：`Acer` 与页面对象为同步实现；`Acer.get_async()` 使用 `asyncio.to_thread()`；另提供基于 `httpx.AsyncClient` 的 `AsyncAcer`。
- **按 URL 自动识别内容**：`acer.get(url)` 支持视频、文章、合辑、番剧、UP 主、动态、直播、分享链接、涂鸦单页，以及首页、频道、排行、番剧列表等页面。
- **内容对象与工厂**：`acer.acfun.AcVideo(...)`、`AcSearch(...)`、`AcComment(...)`、`AcDanmaku(...)`、`AcLiveUp(...)`、`AcIndex()` 等可直接构造。
- **账号能力**：登录/Cookie 管理、每日签到、评论、弹幕、点赞、投蕉、收藏、关注、消息、投稿中心、弹幕管理、香蕉商城等（部分写操作需登录）。
- **内容保存（内置 saver）**：设置 `Acer(saver_path=...)` 后，视频/番剧/文章/动态/直播/成员页面对象可调用 `save_all()` 保存为版本化 JSON + 媒体；配套本地只读浏览服务与 `python -m acfunsdk.saver` CLI。
- **离线测试与 CI**：核心解析与路由有基于 `httpx.MockTransport` 的离线测试，GitHub Actions 运行 ruff、mypy、Python 3.11–3.14 离线测试与构建检查。

## 安装

### 从 PyPI 安装

```shell
python -m pip install acfunsdk
```

### 从源码开发（uv）

```shell
uv sync --all-groups
uv run pytest
uv build
```

根目录 **`.python-version`** 固定为 **3.12** 作为开发基准（最低支持 **3.11.5**，因修复版 `soupsieve` 要求 ≥3.11.5；Python 3.10 已 EOL），`uv` 会按此创建/同步 `.venv`（可用 `uv python install 3.12` 安装解释器）；CI 矩阵覆盖 Python 3.11–3.14。

## 快速开始

```python
from acfunsdk import Acer

# Acer() 会先获取访客 token（会发起网络请求）
with Acer() as acer:
    video = acer.get("https://www.acfun.cn/v/ac4741185")
    print(video)
    print(video.title, video.view_count)
```

## 核心概念

### Acer

`Acer` 是同步入口对象，持有 `httpx.Client`、设备标识 `did`、`tokens`、登录状态 `is_logined` 与登录后的账号模块（`message`、`follow`、`favourite`、`album`、`contribute`、`danmaku`、`bananamall`、`fansclub`、`moment`）。

- 实例化时会自动请求 app 页与 token 接口；未登录时以访客身份初始化，登录后还会拉取个人信息与初始化账号模块。
- 支持上下文管理器：`with Acer() as acer:`，退出时调用 `acer.close()`。
- 常用属性：`uid`、`username`、`is_logined`、`did`、`tokens`、`referer`、`acfun`。
- 常用方法：`get()`、`get_async()`、`login()`、`loading()`、`logout()`、`signin()`、`acoin()`、`setup_signature()`、`throw_banana()`、`like_add()`、`like_delete()`、`history()`、`history_del_all()`。
- 实例化快捷参数：`Acer(loading=...)`、`Acer(username=..., password=...)`；另有 `timeout`、`proxy`、`retries` 等配置（见[配置参数](#配置参数)）。

### AcFun 对象工厂

`acer.acfun` 是 `AcFun` 对象工厂，既负责 `get()` 的 URL 路由，也提供各页面对象的构造方法：

```python
from acfunsdk import Acer

acer = Acer()
video = acer.acfun.AcVideo(4741185)
acer.acfun.AcIndex()                       # 首页
acer.acfun.AcChannel(1)                    # 频道
acer.acfun.AcRank(cid=None, sub_cid=None)  # 排行
acer.acfun.AcSearch("关键词")               # 搜索
acer.acfun.AcWen()                         # 文章流
acer.acfun.AcBangumiList()                 # 番剧列表
acer.acfun.AcVideo(4741185)                # 视频
acer.acfun.AcArticle("ac37416587")              # 文章
acer.acfun.AcAlbum(6001205)                # 合辑
acer.acfun.AcBangumi(6147910)              # 番剧
acer.acfun.AcUp(39088)                     # UP 主
acer.acfun.AcMoment(2797962)               # 动态
acer.acfun.AcLiveUp(378269)                # 直播间（主播）
acer.acfun.AcLive()                        # 直播列表
acer.acfun.AcDoodle("doodle_id")           # 涂鸦单页
acer.acfun.AcComment(2, 4741185)           # 评论（rtype: 1 番剧 / 2 视频 / 3 文章 / 10 动态）
acer.acfun.AcDanmaku(video.video_list[0]['id'], video)  # 弹幕（parent 为所属内容对象）
acer.acfun.resource(rtype, rid)            # 按资源类型构造（1 番剧/2 视频/3 文章/4 合辑/5 用户/10 动态）
```

`AcFun` 还提供 `search_user(keyword, page=1, obj=False)`、`username_check(name)`，以及 `AcInfo`、`AcReport`、`AcAcademy`、`AcHelp`、`AcLab` 等辅助类。

### 内容对象与 data 预填参数

内容对象（`AcVideo`、`AcArticle`、`AcAlbum`、`AcBangumi`、`AcMoment`、`AcUp`、`AcLiveUp` 等）通常会在构造时抓取页面或接口数据，并保存到 `raw_data`、`page_text`、`page_obj`、`pagelets` 等属性。

`AcVideo`、`AcArticle`、`AcAlbum`、`AcBangumi`、`AcMoment`、`AcLiveUp` 的构造器支持 `data` 参数：传入已有数据时可复用列表、搜索、排行等接口已返回的字段，避免重复请求。

```python
# 搜索/排行等场景中复用已有字段，不再请求页面
video = acer.acfun.AcVideo(4741185, data={"title": "标题", "user": {"id": 1, "name": "UP"}})
# AcDetail 子类传入 data 时跳过 loading()；AcLiveUp 传入 data 时跳过自身 loading()（仍会构造 AcUp）
# AcUp 的 up_data 仅作为初始 raw_data，仍会请求 userInfo 接口
up = acer.acfun.AcUp(39088, up_data={"userName": "dolacmeo"})
```

`AcComment(rtype, rid, main=None)` 可传入已构造的主内容对象 `main` 以避免重复加载；`AcDanmaku(video_id, parent, data=None)` 可传入已有弹幕列表 `data` 以避免重新拉取。

## 内容类型与路由

`acer.get(url)`（等价于 `acer.acfun.get(url)`）会先把 `http://` 归一化为 `https://`，再按 URL 路由到对应对象；无法识别时返回 `None`。

### acer.get() 路由表

| 类型 | URL 形式 | 返回类型 | 说明 |
| --- | --- | --- | --- |
| 视频 | `https://www.acfun.cn/v/ac{id}` | `AcVideo` | 支持 `_分P` 后缀（如 `ac4741185_2`），自动截断 |
| 文章 | `https://www.acfun.cn/a/ac{id}` | `AcArticle` | |
| 合辑 | `https://www.acfun.cn/a/aa{id}` | `AcAlbum` | |
| 番剧 | `https://www.acfun.cn/bangumi/aa{id}` | `AcBangumi` | 支持 `_36188_...` 后缀 |
| UP 主 | `https://www.acfun.cn/u/{uid}` | `AcUp` | |
| 动态 | `https://www.acfun.cn/moment/am{id}` | `AcMoment` | |
| 直播 | `https://live.acfun.cn/live/{uid}` | `AcLiveUp` | |
| 分享视频 | `https://m.acfun.cn/v/?ac={ac}` | `AcVideo` | 自动取 `ac` 参数并去掉 `_` 后缀 |
| 分享直播 | `https://m.acfun.cn/live/detail/{uid}` | `AcLiveUp` | |
| 涂鸦单页 | `https://hd.acfun.cn/doodle/{id}` | `AcDoodle` | 支持 `.html` 后缀 |
| 涂鸦短链 | `https://hd.acfun.cn/s/...` | 目标对象 | 跟随短链解析 `wLink` 后再次路由 |
| 首页 | `https://www.acfun.cn` 或 `https://www.acfun.cn/` | `AcIndex` | |
| 直播首页 | `https://live.acfun.cn` 或 `https://live.acfun.cn/` | `AcLive` | |
| 频道页 | `https://www.acfun.cn/v/list{cid}/index.htm` | `AcChannel` | 自动提取 `cid` |
| 排行页 | `https://www.acfun.cn/rank/list/?pcid=...&cid=...&range=...` | `AcRank` | `pcid`→`cid`，`cid`→`sub_cid`，`range`→`date_range` |
| 番剧列表 | `https://www.acfun.cn/bangumilist...` | `AcBangumiList` | |
| 站内图片 | CDN 域名下的 URL | `AcImage` | 域名由 `acer.acfun.cdn_domain` 决定 |
| 其他站内链接 | `*.acfun.cn` | `AcLink` | 可传 `title` 参数 |

说明：

- URL 中的 query 与 fragment 会被忽略；视频/番剧的 `_` 后缀在解析前截断。
- 搜索页 URL（`https://www.acfun.cn/search?...`）当前不会由 `get()` 解析为 `AcSearch`，而是作为普通站内链接返回 `AcLink`；搜索请使用 `acer.acfun.AcSearch(keyword)`。
- 更多 URL 与参数细节可参考 [docs/api.md](docs/api.md)。

```python
# 涂鸦单页示例
doodle = acer.get("https://hd.acfun.cn/doodle/knNWmnco.html")
```

## 常用示例

以下示例默认 `acer = Acer()`（部分账号操作需要已登录，见[登录与 Cookie](#登录与-cookie)）。

### 视频

```python
video = acer.get("https://www.acfun.cn/v/ac4741185")
# 或：video = acer.acfun.AcVideo(4741185)
print(video.title, video.view_count, video.comment_count)

# 分 P（默认第 0 P）-> VideoItem
part = video.video(0)
print(part.sub_title, part.vid)
print(part.quality)                  # 清晰度列表（transcodeInfos）
url, backup_url = part.m3u8_url()    # 默认 quality=0, hevc=True, only_url=True
url_1080p, backup_1080p = part.m3u8_url("1080p")   # 也可传 qualityType 字符串
info = part.m3u8_url(0, hevc=False, only_url=False)  # 返回完整清晰度字典
# part.play()  # 使用系统默认播放器；也可传播放器路径，如 part.play(r"C:\path\to\PotPlayerMini64.exe")
# part.danmaku  -> AcDanmaku 对象
```

### 文章

```python
article = acer.get("https://www.acfun.cn/a/ac37416587")
print(article.title, article.up_name, article.view_count)
print(article.tags)
for part in article.contents:
    print(part)
```

### 合辑

```python
album = acer.get("https://www.acfun.cn/a/aa6001205")
print(album.title, album.up_name)
raw_items = album.list()          # 原始内容列表
objs = album.list(obj=True)       # AcVideo / AcArticle 对象列表
```

### 番剧

```python
bangumi = acer.get("https://www.acfun.cn/bangumi/aa6147910")
print(bangumi.title)
ep = bangumi.video(0)             # 第 0 集 -> VideoItem
print(ep.sub_title, ep.m3u8_url())
print(bangumi.season())           # 关联番剧（obj=True 返回 AcBangumi 列表）
```

### UP 主

```python
up = acer.get("https://www.acfun.cn/u/39088")
# 或：up = acer.acfun.AcUp(39088)
print(up.name, up.avatar)
up.loading()                      # 读取投稿与关注计数（video_count 等）
videos = up.video(page=1, limit=10, orderby='newest')
articles = up.article(page=1, limit=10, orderby='newest')
albums = up.album(page=1, limit=10, orderby='newest')
following = up.following(page=1, limit=10)
followed = up.followed(page=1, limit=10)
# 关注/取关（需要登录）
# up.follow_add(); up.follow_remove()
```

### 动态

```python
moment = acer.get("https://www.acfun.cn/moment/am2797962")
print(moment.title, moment.source_describe)
# 登录后查看关注动态
acer.moment.set_tab('video')      # all / video / article / moment
feeds = acer.moment.feed(limit=10, obj=True)
```

### 直播

```python
live = acer.get("https://live.acfun.cn/live/378269")
# 或：live = acer.acfun.AcLiveUp(378269)
print(live.title, live.username)
if live.live is not None and live.live.is_open:
    print(live.live.title, live.live.start_time)
    print(live.live.m3u8_url())              # 默认清晰度（quality=-1）
    print(live.live.m3u8_url(0, only_url=False))
# 直播列表
# lives = acer.acfun.AcLive().list(obj=True)
```

### 评论

```python
comment = acer.get("https://www.acfun.cn/v/ac4741185").comment()
# 或：comment = acer.acfun.AcComment(2, 4741185)
comment.get_all_comments()       # 拉取热评、主楼与子评论
print(len(comment.root_comments))
for c in comment.hot():
    print(c)
first = comment.list()[0]
print(first.cdata('content'), first.cdata('userName'))
first.like()                     # 需要登录
first.unlike()
first.delete()                   # 需要登录；删除自己的评论
first.report("crime", "proof", "description")
# 发表评论（需要登录）
# comment.add("评论内容")
# comment.delete(floor=1)
```

### 弹幕

```python
video = acer.acfun.AcVideo(4741185)
danmaku = acer.acfun.AcDanmaku(video.video_list[0]['id'], video)
# 或：danmaku = video.video(0).danmaku
for dm in danmaku.list()[:5]:
    print(dm.danmakuId, dm.body, dm.position, dm.userId)
    # dm.like() / dm.like_cancel() / dm.report() / dm.block_words() / dm.block_acer()
# 发送弹幕（需要登录）
# danmaku.add("弹幕内容", ms=1000, color=16777215, mode=1, size=25)
```

### 搜索、排行、频道与首页

```python
# 搜索：s_type 可选 complex / video / user / article / bangumi / album
search = acer.acfun.AcSearch("关键词")
results = search.page(num=1, sortby=1)   # sortby 1~5

# 排行：date_range 可选 DAY / THREE_DAYS / WEEK
rank = acer.acfun.AcRank(cid=None, sub_cid=None, limit=50, date_range='DAY')
print(rank.contents(), rank.ups())

# 频道
channel = acer.acfun.AcChannel(1)
# 或：channel = acer.get("https://www.acfun.cn/v/list1/index.htm")
print(channel.name, channel.ctype)
print(channel.videos(page=1, obj=True))

# 首页：area 可省略 pagelet_ 前缀
index = acer.acfun.AcIndex()
douga = index.get("douga")
```

### App 接口（`acer.app`）

```python
# 匿名只读 P0/P1 + 登录态只读查询（P2）；方法返回 App 接口原始 JSON
print(acer.app.nav_bar())
print(acer.app.selection_feed(count=10))
video = acer.app.video(4741185)   # 复用现有 AcVideo
print(video.title, video.video_list)
print(acer.app.new_danmaku_list(6430725))  # videoId, resourceType=9
danmaku = acer.app.danmaku(6430725)       # 复用现有 AcDanmaku
print(len(danmaku.list()))
print(acer.app.search_video('猫'))
```

`acer.app` 自动附带 `api-new.app.acfun.cn` 的公共 query/headers；完整方法见 [docs/api.md](docs/api.md#app-接口acappacerapp)。登录态只读查询（含钱包查询）已包含；写操作、系统推送、充值/支付等边界见 `docs/plans/20261230-app-feature-catalog.md`。

### 消息

```python
# 需要登录
print(acer.message.unread)
replies = acer.message.reply(page=1, obj=True)
likes = acer.message.like()
ats = acer.message.at()
gifts = acer.message.gift()
notices = acer.message.notice()
systems = acer.message.system()
```

### 账号中心

```python
# 以下账号模块均需登录后使用（未登录时对应属性为 None）
acer.follow.add(39088)                  # attention=True/False 可切换特别关注
acer.follow.remove(39088)
acer.follow.groups()
acer.favourite.add(2, 4741185)         # rtype 2 视频 / 3 文章
acer.favourite.cancel(2, 4741185)
acer.favourite.video_groups()
acer.contribute.my_videos(page=1)
acer.contribute.my_articles(page=1)
acer.contribute.data_center(days=7)
acer.danmaku.danmaku_list(page=1, ac_num=4741185)
acer.danmaku.forbidden_words()
acer.bananamall.shop_list(page=1)
acer.bananamall.my_items()
acer.fansclub.medal_list()
acer.album.list(page=1)
```

各模块常用方法：

- `acer.follow`：`groups()`、`group_add()`、`group_rename()`、`group_remove()`、`add()`、`remove()`、`my_fans()`。
- `acer.favourite`：`add()`、`cancel()`、`video_groups()`、`video_group_add/rename/remove()`、`video_list()`、`article_list()`、`bangumi_list()`、`album_list()`。
- `acer.contribute`：`my_articles()`、`my_videos()`、`data_center()`、`data_center_detail()`、`get_live_config()`；`post_article()` / `post_video()` 目前仅为占位。
- `acer.danmaku`：`advance_config()`、`advance_setup()`、`forbidden_words/add/del()`、`advance_list()`、`danmaku_list()`、`danmaku_protect()`、`danmaku_del()`。
- `acer.bananamall`：`shop_list()`、`my_items()`、`set_item()`；`my_orders()` 当前会抛出 `PermissionError`（接口未知）。
- `acer.fansclub`：`medal_list()`、`medal_info()`、`medal_wear()`。
- `acer.album`：`list()`、`add()`、`remove()`、`update()`、`get_contents()`、`contents_add()`、`contents_del()`。
- `acer.moment`：`set_tab()`、`feed()`。

## 登录与 Cookie

```python
from acfunsdk import Acer

# 1) 账号密码登录：成功后自动保存 '<username>.cookies'
#    默认 mode='web'；传 mode='app' 可改用 App 登录接口（共享 acer.app 会话）
#    注意：Cookie 仅做简单编码，并非加密，请妥善保管
acer = Acer()
acer.login(username='you@email.com', password='balalabalala')
# 或实例化时直接登录
# acer = Acer(username='you@email.com', password='balalabalala')

# 2) 读取已保存的 Cookie（默认在当前工作目录查找 '<username>.cookies'）
acer.loading(username='13800138000')
# 或实例化时载入
# acer = Acer(loading='13800138000')

# 3) 指定 Cookie 目录（保存与读取均使用该目录）
acer = Acer(cookie_dir='./cookies', loading='13800138000')

# 4) 登录后自动执行每日签到
acer = Acer(loading='13800138000', auto_signin=True)

# 5) 退出登录并重置会话状态（不会删除已保存的 Cookie 文件）
acer.logout()
```

- `login(username, password, key=None, captcha=None, *, mode='web') -> bool`：统一登录入口；`mode='web'` 走 Web 登录，`mode='app'` 走 App 登录，两者共享同一个 `Acer` 会话与 `acer.app`；登录成功返回 `True`，并保存到 `cookie_dir`（默认当前工作目录，目录不存在会自动创建）；`key` / `captcha` 用于可选验证码流程。
- `login_mode`：当前会话模式（`web` / `app` / `visitor`）；App 登录使用 v2 Cookie 文件结构（含 `mode`/`did`/`cookies`/`tokens`/`data`），`loading()` 兼容旧版平铺 Cookie 与 v2 结构。
- 登录健壮性：App 登录/令牌/退出请求自动携带 App 公共 query/headers；登录或 `loading()` 中途失败会回滚 `is_logined`/`login_mode`/`did`/`tokens`/`data`/cookies/账号模块，已登录会话重新登录失败时保留原会话；Web 的 `app` 页或 `personalInfo` 返回 403 时回退到 App 个人资料；单个账号模块初始化失败不阻断登录。
- `loading(username)`：从 `<cookie_dir>/<username>.cookies` 读取 Cookie 并恢复登录态；文件不存在抛 `FileNotFoundError`，格式错误抛 `WabbyWabbo`。
- 实例化时若同时提供 `loading` 与 `username`/`password`，优先使用 `loading`。
- 其他账号接口：`signin()`、`acoin()`、`setup_signature(text)`、`throw_banana(rtype, rid, count)`、`like_add(otype, oid)`、`like_delete(otype, oid)`、`history(page=1, limit=10, obj=False)`、`history_del_all(rtype="")`。

## 配置参数

`Acer` 支持以下可选参数（均有默认值，保持向后兼容）：

| 参数 | 默认值 | 说明 |
| --- | --- | --- |
| `timeout` | `10` | 传给 `httpx.Client` 的请求超时时间（秒） |
| `follow_redirects` | `True` | 是否自动跟随 HTTP 重定向 |
| `proxy` | `None` | 代理地址，透传给 `httpx.Client` |
| `trust_env` | `True` | 是否读取系统环境变量中的代理等配置 |
| `retries` | `0` | GET 请求的重试次数（由 `Acer._request` 实现，网络异常/5xx/429 时重试，带退避；429 支持 `Retry-After`；POST 不重试） |
| `interval` | `None` | 翻页/点赞等操作的等待间隔（秒）；`None` 用各接口默认值，`0` 表示不等待 |
| `cookie_dir` | `None` | 登录 Cookie 文件的保存/读取目录，默认当前工作目录 |
| `auto_signin` | `False` | 登录后是否自动执行每日签到 |

```python
acer = Acer(timeout=15, follow_redirects=True, proxy=None, trust_env=True, retries=1, interval=0.5)
```

此外 `**kwargs` 还支持：`loading`（Cookie 用户名）、`username` + `password`（登录）、`header`（自定义请求头，默认 `AcSource.header`）、`saver_path`（保存目录，懒加载；`acsaver_path` 为兼容别名）、`saver_config`（`SaverConfig` 或 dict）。

## 保存与本地浏览

```python
from acfunsdk import Acer

acer = Acer(saver_path=r"D:/acfun-save")
saver = acer.saver                    # 首次访问时创建目录并懒加载
video = acer.get("https://www.acfun.cn/v/ac4741185")
result = video.save_all()             # SaveResult；失败分P抛 SavePartialError
handle = saver.serve(port=666, background=True)
print(handle.url)                     # 需要 <save_root>/web 或 SaverConfig(web_path=...)
handle.shutdown()
acer.close()
```

- 数据契约：`docs/saver-data-contract.md`（`schema: 1`）；资料库位于 `<save_root>/data/`，媒体位于 `<save_root>/<type>/<id>/`。
- 本地只读服务：`/data/*` JSON、`/media/<path>` 媒体（支持 Range）、SPA 回退；只监听 `127.0.0.1`。
- CLI：`python -m acfunsdk.saver download <url> --root <dir>`、`serve <root> --web-path <dist>`、`migrate <old> <new>`、`record-live`、`log-danmaku`、`rebuild-index`、`verify`、`sync-web`、`backfill-avatars`、`backfill-danmaku`（按 `parts[].id` 重拉弹幕并保留 `type`/`advanced`，0 条保留原文件、幂等、支持 `--dry-run/--limit/--json`）。
- 前端：独立项目 `acsaver-ui`（Vite + Vue 3 + TS）；旧 `acsaver` 仓库不再改造。

## 异步

### Acer.get_async

`Acer` 及页面对象本身是**同步对象**：`Acer.get()` 以及各页面对象在构造时都会同步发起 HTTP 请求。`Acer.get_async()` 通过 `asyncio.to_thread()` 在线程池中执行同步的 `Acer.get()`，因此不会阻塞事件循环，适合在异步代码中直接 `await`；但底层仍是同步请求，页面对象的方法也仍是同步调用。`AcFun.get_async()` 同理。

```python
import asyncio
from acfunsdk import Acer

async def main():
    acer = Acer()
    try:
        video = await acer.get_async("https://www.acfun.cn/v/ac4741185")
        print(video)
    finally:
        acer.close()

asyncio.run(main())
```

### AsyncAcer

如需真正的异步 HTTP 请求，可使用 `AsyncAcer`（基于 `httpx.AsyncClient`）。它支持 `async with` 上下文管理；内容页（视频/文章/合辑/番剧/动态）的页面请求由 `AsyncClient` 异步完成，其余页面与接口回退到同步实现（通过 `asyncio.to_thread()` 执行，不阻塞事件循环）：

```python
import asyncio
from acfunsdk import AsyncAcer

async def main():
    async with AsyncAcer() as aa:
        # 通过链接获取内容对象（视频/文章/合辑/番剧/动态为真异步请求）
        video = await aa.get("https://www.acfun.cn/v/ac4741185")
        print(video)
        # 按 ac 号获取视频
        video = await aa.video(4741185)
        print(video)
        # 获取评论对象（主对象已预填，不会重复请求）
        comment = await aa.comment(2, 4741185)
        print(comment)
        # 获取弹幕对象（弹幕列表已预填）
        danmaku = await aa.danmaku(video.video_list[0]['id'], video)
        print(danmaku)

asyncio.run(main())
```

> 说明：`AsyncAcer` 返回的页面对象（`AcVideo`、`AcComment`、`AcDanmaku` 等）仍是同步对象，其后续方法（如 `get_all_comments()`、`video()` 等）会同步发起请求；如需在异步代码中调用，可配合 `asyncio.to_thread()`。`Acer.get_async()` 与 `AsyncAcer.get_async()` 均保留为异步入口，便于旧代码迁移。

`AsyncAcer` 限制：

- 构造参数：`timeout`、`follow_redirects`、`proxy`、`trust_env`、`transport`、`sync_acer` 以及透传的 `**kwargs`（如 `header`）；不支持 `loading` / `username` / `password` / `cookie_dir` / `auto_signin` 等登录与 Cookie 相关参数，目前仅以访客身份初始化。
- 仅覆盖 `get`、`video`、`comment`、`danmaku` 四条热路径；`aa.acfun` 属性返回同步的 `AcFun` 工厂（经同步 facade）。
- 可通过 `async with` 或 `await aa.close()` 释放连接。

## WebSocket（直播事件与私信）

WebSocket 能力已内置在 `acfunsdk` 中，不需要安装或导入 `acfunsdk-ws`。WS 代码集中在独立的 `acfunsdk.ws` 子包中，HTTP 核心不会在顶层导入它；`import acfunsdk` 也不会加载 protobuf / websocket-client。

### 直播事件流

```python
from acfunsdk import Acer

with Acer() as acer:
    live = acer.acfun.AcLiveUp(378269)
    with live.watch() as room:
        for event in room.events():
            if event.signal == "CommonActionSignalComment":
                print(event.payload["content"])
```

- `AcLiveUp.watch(...)` 返回 `AcLiveRoom`，`with` 进入时启动并等待 EnterRoomAck；也可以手动 `room.start()` / `room.close()`。
- `AcLiveRoom.events()` 为普通方法（设置 `on_event` 后调用立即抛 `ValueError`），逐条产出 `LiveEvent`（`kind` / `signal` / `payload` / `raw_data`）；正常关闭/直播结束（`LIVE_CLOSED`/`LIVE_BANNED`/ticket 耗尽/主动 `close()`）迭代器正常结束，不可恢复错误（重连耗尽、登录被拒/禁用等）会先产出 `error`/`status` 事件，再抛出对应 WS 异常（`WSConnectionError`/`WSRemoteError`/`WSProtocolError`）；`on_event=` 模式下错误只通过事件回调呈现。
- `AcLiveUp.watch(..., user_agent=None, cookie=None)` 与 `AcLiveRoom`/`AcIM` 构造参数 `user_agent`/`cookie` 透传 WS 握手 `User-Agent` 与可选 Cookie，`user_agent` 默认取 `AcSource.websocket_user_agent`；`origin` 默认取 `AcSource.websocket_origin`；握手只发送单个 `Origin` 头。`max_reconnect_attempts=0` 表示不限制重连次数（IM 默认 5）。
- `watch(log_path=目录)` 只把评论追加写入 `{uid}_{createTime}.log`；`AcLiveScreen` / `AcLiveDanmaku` 保留旧版打印/落盘入口。
- 直播发送弹幕、点赞、送礼仍走现有 HTTP 方法，不经过 WS。

### 私信

```python
from acfunsdk import Acer

with Acer(loading="username") as acer:
    with acer.acfun.AcIM() as im:
        sessions = im.get_sessions()
        for event in im.events():
            if event.command == "Push.Message":
                print(event.payload)
```

- `acer.acfun.AcIM()` 需要登录态；旧方法名 `im_get_sessions` / `im_session_start` / `im_session_close` / `im_pull_message` / `im_send` / `im_send_image` 保留为兼容别名。
- 新增 `get_sessions` / `open_session` / `close_session` / `pull_messages` / `send_text` / `send_image`；返回解析后的 dict（原始响应字段为 camelCase，int64 为字符串）；`pull_messages` 默认 `count=20`，旧别名 `im_pull_message` 默认 `count=10`。
- `AcIM.events()` 为普通方法（设置 `on_event` 后调用立即抛 `ValueError`），产出 `IMEvent`；未知 contentType 与未处理推送也会作为事件暴露，不静默丢弃；正常关闭/终态正常结束，不可恢复错误（重连耗尽、登录被拒/禁用等）先产出 `error`/`status` 事件再抛出对应 WS 异常，`on_event` 模式下错误只通过事件回调呈现。
- 旧版兼容层保留：`AcWebSocket.run()` 运行期间周期发送 `Basic.KeepAlive`，`reader` 收到旧版业务 dict/list，`tasks`/`commands` 保留旧结构，`protos.client_config` 可用；`AcIM.reader` 回调在独立线程执行且第三参为业务 dict；`AcLiveRoom.reader` 会被调用（旧命令格式），默认把 `LivePush.*` 转发给 `output`；`ProtosMaker` 兼容旧构造与旧 Request 调用方式。

底层能力可从 `acfunsdk.ws` 导入：`AcLiveRoom`、`AcLiveScreen`、`AcLiveDanmaku`、`AcLiveReader`、`AcIM`、`AcWebSocket`、`ProtosMaker`、`LiveEvent`、`IMEvent` 及 WS 异常。

> 说明：`AsyncAcer` 暂未提供 WS 入口；旧 `acfunsdk-ws` 已合并，只保留过渡兼容层（`AcWebSocket`/`ProtosMaker` 等旧入口与旧版 `reader`/`output` 回调保持可用）。

## 异常

异常定义在 `acfunsdk.exceptions`：

| 异常 | 继承 | 含义 |
| --- | --- | --- |
| `AcExploded` | `ConnectionError` | 阿禅爆炸：网络请求失败/超时或 HTTP 状态异常；带 `url`、`status_code` 属性 |
| `NotInCar` | `PermissionError` | 没上车：尚未登录，`@need_login` 装饰的方法会抛出 |
| `ShuiNi` | `FileNotFoundError` | 水逆：内容不存在或已删除（404），`@not_404` 装饰的方法会抛出；带 `resource_id` 属性 |
| `NiShuiA` | `PermissionError` | 你谁啊：非本人无权操作 |
| `LuanJiangHua` | `ConnectionRefusedError` | 乱讲话：401 被服务器拒绝 |
| `WabbyWabbo` | `ValueError` | 歪比巴卜：数据格式已变更或页面/接口解析失败 |

```python
from acfunsdk.exceptions import AcExploded, NotInCar, ShuiNi, NiShuiA, LuanJiangHua, WabbyWabbo
```

## 测试

离线用例不依赖外网；集成用例依赖外网，访客用例中的 URL 与 `examples/acer_demo.py` 对齐，列表仅在 `tests/demo_urls.py` 供 parametrize 使用：

```shell
# 离线单元测试（不访问网络，适合 CI）
uv run pytest -m "not integration"
# 仅访客 / 公开 URL（需外网）
uv run pytest -m "not requires_cookies"
# 全量（需已配置登录 Cookie，见下）
uv run pytest
```

pytest 标记（见 `pyproject.toml`）：`integration`（访问真实 AcFun HTTP 接口）、`requires_cookies`（需要 `ACFUNSDK_TEST_LOADING` 与对应 `.cookies`）、`writes_account_state`（可能执行签到等账号写操作）、`source_urls`（探测 `AcSource` 的 HTTP(S)/WSS 端点）。离线测试主要包括 `tests/test_offline.py` 与 `tests/test_async.py`（基于 `httpx.MockTransport` / monkeypatch）。

### AcSource 地址探测

`tests/test_source_urls.py`（标记 `integration` + `source_urls`）：对 `acfunsdk/source.py` 中 `AcSource` 的 `routes` / `apis` / `app_apis` / `domains`、静态资源 URL 及 `websocket_links` 做可达性检查（HTTP 优先 HEAD、必要时 GET；WSS 做 TLS 握手）。需稳定外网；部分 CDN 在简单探测下会返回 502，用例会记为 **xfail** 而不导致套件失败。

> `AcSource.websocket_links` 现为 3 个 `kuaishouzt` 地址（`ws1`/`ws2`/`ws3`，带尾斜杠），原 `kwaizt` 地址移入 `websocket_fallback_links` 并作为默认回退；`websocket_origin` / `websocket_user_agent` 实际生效且可被构造参数覆盖。

```shell
# 只跑 AcSource 探测（约 200+ 条 HTTP + 若干 WSS）
uv run pytest tests/test_source_urls.py -m integration
# 或按 pytest 标记筛选
uv run pytest -m source_urls

# 查看通过 / xfail 等摘要（含 xfail 原因）
uv run pytest tests/test_source_urls.py -m integration -ra --tb=no -q

# 无网络 CI：跳过本文件全部用例
set ACFUNSDK_SKIP_SOURCE_URLS=1
uv run pytest tests/test_source_urls.py -m integration
# （Linux / macOS）export ACFUNSDK_SKIP_SOURCE_URLS=1

# 单次请求超时（秒，默认 20）
set ACFUNSDK_SOURCE_URL_TIMEOUT=30
uv run pytest tests/test_source_urls.py -m integration
```

登录相关用例需环境变量 **`ACFUNSDK_TEST_LOADING`**（与 `Acer(loading=...)` 一致，且对应文件名 `<该字符串>.cookies`）。默认在 **`tests/`** 目录下查找 Cookie，可通过 **`ACFUNSDK_TEST_COOKIE_DIR`** 指定目录。

**示例脚本**（仓库根目录执行，见 [`examples/acer_demo.py`][acer]）：

```shell
python examples/acer_demo.py
```

## 开发

```shell
uv sync --all-groups
uv run pytest
uv build
# 代码检查（与 CI 一致）
uvx --quiet ruff@latest check acfunsdk tests examples --select F,E9,B --no-cache
```

- **CI**：`.github/workflows/ci.yml` 在 push / pull_request 时运行 `ruff check acfunsdk tests examples` 与 `mypy`，并在 Python 3.11–3.14 下以 `ACFUNSDK_SKIP_SOURCE_URLS=1` 运行离线测试 `pytest tests -m "not integration"`，同时构建 sdist/wheel 并做安装导入检查。
- **变更记录**：见 [CHANGELOG.md](CHANGELOG.md)（遵循 Keep a Changelog 与语义化版本）。
- **详细文档**：[docs/guide.md](docs/guide.md)（使用指南）、[docs/api.md](docs/api.md)（API 参考）、[docs/development.md](docs/development.md)（开发说明）。

目录结构：

```text
acfunsdk/
├── __init__.py        # 导出 Acer / AsyncAcer
├── base.py            # Acer 主类：请求、登录、Cookie、账号接口
├── async_api.py       # AsyncAcer 异步入口
├── exceptions.py      # 异常类型与 need_login / not_404 装饰器
├── constants.py       # 资源类型 / 路由类型映射
├── source.py          # AcSource：域名、路由、接口、频道数据等静态配置
├── page/
│   ├── __init__.py    # AcFun 对象工厂与 URL 路由
│   ├── acer.py        # 关注/收藏/投稿中心/弹幕管理/香蕉商城/粉丝团等账号模块
│   ├── index.py       # 首页 AcIndex
│   ├── channel.py     # 频道 AcChannel
│   ├── rank.py        # 排行 AcRank
│   ├── search.py      # 搜索 AcSearch
│   ├── video.py       # 视频 AcVideo / VideoItem
│   ├── article.py     # 文章 AcArticle / AcWen
│   ├── album.py       # 合辑 AcAlbum
│   ├── bangumi.py     # 番剧 AcBangumi / AcBangumiList
│   ├── member.py      # UP 主 AcUp
│   ├── moment.py      # 动态 AcMoment / MyMoment
│   ├── live.py        # 直播 AcLive / LiveItem / AcLiveUp
│   ├── comment.py     # 评论 AcComment / Comment
│   ├── danmaku.py     # 弹幕 AcDanmaku / Danmaku
│   ├── message.py     # 消息 MyMessage 与消息对象
│   ├── doodle.py      # 涂鸦单页 AcDoodle
│   ├── extra.py       # AcLink / AcImage / AcHelp / AcReport 等辅助
│   └── utils.py       # 页面解析、B64s、工具函数
├── app/               # AcFun App 接口（client.py：匿名只读 P0/P1 + 登录态只读查询，随 wheel 发布）
tests/                 # 离线 / 访客 / 登录 / 异步 / 地址探测测试
examples/              # 示例脚本
docs/                  # 使用、API 与开发文档
```

## 已知限制

- **同步实现**：`Acer` 及页面对象本身是同步对象（构造与方法调用会同步发起 HTTP 请求）；`get_async()` 通过 `asyncio.to_thread()` 执行同步 `get()`，不阻塞事件循环。需要真异步 HTTP 时使用 `AsyncAcer`（`httpx.AsyncClient`，内容页真异步，其余回退线程池；目前仅支持访客初始化，不支持登录/Cookie）。
- **不支持上传/发帖/发视频**：未提供上传视频、投稿、发文章/动态等创作类写操作（`post_article()` / `post_video()` 仅为占位）；仅包含部分账号交互接口（如签到、点赞、投蕉、收藏、关注、评论、弹幕等），请谨慎使用并遵守 AcFun 用户协议。
- **App 接口范围**：`acer.app` 覆盖匿名只读 P0/P1（导航、精选/发现、视频详情、弹幕列表、搜索、排行、番剧/文章信息等）及登录态只读查询（个人资料、消息中心、历史、稍后再看、任务、标签、钱包查询、关注/追番 feed 等）；统一登录支持 `Acer.login(..., mode='app'|'web')`。写操作、系统推送、充值/支付、`comment/list` 等尚未实现；钱包查询与 `comment/list` 当前可能需要 App `sign`（返回 `105001`），规划与凭证分析见 `docs/plans/20261230-app-feature-catalog.md`。
- **依赖页面内嵌 JSON**：内容解析依赖页面内嵌的 JSON（如 `__INITIAL_STATE__`、`__schema__` 等）及接口返回结构，站点改版或接口调整可能导致解析失败（通常抛出 `WabbyWabbo` 或返回 `None`）。
- **登录态测试需要 Cookie**：涉及登录态的测试需设置 `ACFUNSDK_TEST_LOADING` 并提供对应的 `<用户名>.cookies` 文件（可用 `ACFUNSDK_TEST_COOKIE_DIR` 指定目录）；未配置或 Cookie 过期时相关用例会被跳过。
- **账号模块需登录**：`acer.message`、`acer.fansclub`、`acer.moment`、`acer.follow`、`acer.favourite`、`acer.album`、`acer.contribute`、`acer.danmaku`、`acer.bananamall` 仅在登录后初始化，访客状态下为 `None`；`BananaMall.my_orders()` 当前会抛出 `PermissionError`（接口未知）。
- **WebSocket**：WS 为同步/后台线程模型，`AsyncAcer` 暂不提供 WS 入口；直播事件流只读，发送弹幕/点赞/送礼继续走 HTTP；`import acfunsdk` 不加载 WS 依赖；`AcWebSocket`/`AcIM` 的兼容回调在独立线程执行。
- **私信验证状态**：IM 的 6 个方法已用真实登录态验证（2026-12-30）：`Message.Send` 的真实响应为 `SendMessageResponse`（`clientSeqId`/`messageTimestamp`/`seqId`/`content` 等），`send_text`/`send_image` 返回该 dict；`pull_messages` 需传会话的 `maxSeqId`（`maxSeq=0` 时服务端可能返回 `20001` 参数错误）。
- **非官方库**：接口与页面结构可能随时变更，请控制请求频率，避免对站点造成压力。

- - -

## 相关组件

- [x] [`acfunsdk-ws`](https://github.com/dolaCmeo/acfunsdk-ws) 已合并进 `acfunsdk`（0.10.0），旧包仅保留过渡兼容层
- [x] `acfunsdk.saver` 内置内容保存/下载/本地浏览（`Acer(saver_path=...)` + `save_all()`；CLI `python -m acfunsdk.saver`）
- [x] [`acsaver-ui`](https://github.com/dolaCmeo/acsaver-ui) 独立前端项目（新建仓库）；旧 [`acsaver`](https://github.com/dolaCmeo/acsaver) 仓库保留为旧版参考，不再改造
- [ ] [`acfunsdk-cli`](https://github.com/dolaCmeo/acfunsdk-cli) 为 `acfunsdk` 提供命令行支持，TUI

## 依赖库

<details>
<summary>依赖列表</summary>

**依赖: 以 `pyproject.toml` 为准**（`requirements.txt` 为 pip 兼容的简要列表）

+ [`httpx`](https://pypi.org/project/httpx/)`>=0.29.0`
+ [`lxml`](https://pypi.org/project/lxml/)`>=6.2.1`
+ [`beautifulsoup4`](https://pypi.org/project/beautifulsoup4/)`>=4.15.0`
+ [`packaging`](https://pypi.org/project/packaging/)`>=26.4`
+ [`brotli`](https://pypi.org/project/brotli/)`>=1.2.1`
+ [`websocket-client`](https://pypi.org/project/websocket-client/)`>=1.9`
+ [`pycryptodome`](https://pypi.org/project/pycryptodome/)`>=4.0`
+ [`protobuf`](https://pypi.org/project/protobuf/)`>=7.37,<8`
+ [`filetype`](https://pypi.org/project/filetype/)`>=1.2`

</details>

- - -

## 参考与鸣谢

+ [AcFun 助手](https://github.com/niuchaobo/acfun-helper) 是一个适用于 AcFun（ acfun.cn ） 的浏览器插件。
+ [AcFunDanmaku](https://github.com/wpscott/AcFunDanmaku) 是用C# 和 .Net 6编写的AcFun直播弹幕工具。
+ [实现自己的AcFun直播弹幕姬](https://www.acfun.cn/a/ac16695813) [@財布士醬](https://www.acfun.cn/u/311509)
+ QQ频道“AcFun开源⑨课”
+ 使用 [uv](https://docs.astral.sh/uv/) 管理依赖与构建

- - -

## About Me

[![ac彩娘-阿部高和](https://tx-free-imgs2.acfun.cn/kimg/bs2/zt-image-host/ChQwODliOGVhYzRjMTBmOGM0ZWY1ZRCIzNcv.gif)][dolacfun]
[♂ 整点大香蕉🍌][acfunsdk_page]
<img alt="AcFunCard" align="right" src="https://discovery.sunness.dev/39088">

- - -

[dolacfun]: https://www.acfun.cn/u/39088
[acfunsdk_page]: https://www.acfun.cn/a/ac37416587

[acfun.cn]: https://www.acfun.cn/
[Issue]: https://github.com/dolaCmeo/acfunsdk/issues
[python]: https://www.python.org/downloads/

[acer]: https://github.com/dolaCmeo/acfunsdk/blob/main/examples/acer_demo.py
