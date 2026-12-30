# acfunsdk 使用指南

> 适用版本：`0.10.0` · 要求 Python >= 3.11.5（支持至 3.14） · **非官方库**，接口与页面结构可能随 AcFun 改版而变化。

本指南面向第一次使用 acfunsdk 的开发者，按「安装 → 快速开始 → 初始化与登录 → URL 路由 → 内容对象 → 异步 → 异常 → 常见问题」的顺序介绍常用功能。更完整的签名与返回值说明见 [api.md](api.md)，开发与测试说明见 [development.md](development.md)。

## 目录

- [1. 安装](#1-安装)
- [2. 快速开始](#2-快速开始)
- [3. Acer 初始化与登录](#3-acer-初始化与登录)
- [4. acer.get() URL 路由表](#4-acerget-url-路由表)
- [5. 内容对象常用用法](#5-内容对象常用用法)
- [6. 异步调用](#6-异步调用)
- [7. 异常处理](#7-异常处理)
- [8. 常见问题与注意事项](#8-常见问题与注意事项)

---

## 1. 安装

### 从 PyPI 安装

```shell
python -m pip install acfunsdk
```

### 从源码安装（uv）

```shell
git clone https://github.com/dolaCmeo/acfunsdk.git
cd acfunsdk
uv sync --all-groups
uv run python examples/acer_demo.py
```

根目录 `.python-version` 固定为 `3.12` 作为开发基准（最低支持 3.11.5），`uv` 会按此创建 `.venv`（可先执行 `uv python install 3.12`）；CI 矩阵覆盖 Python 3.11–3.14。

### 依赖

运行依赖（以 `pyproject.toml` 为准）：

| 依赖 | 版本要求 |
| --- | --- |
| `httpx` | `>=0.29.0` |
| `lxml` | `>=6.2.1` |
| `beautifulsoup4` | `>=4.15.0` |
| `packaging` | `>=26.4` |
| `brotli` | `>=1.2.1` |

内置保存：在 `Acer` 中传入 `saver_path`（或兼容别名 `acsaver_path`），页面对象即可调用 `save_all()` 保存为版本化 JSON + 媒体；视频下载/直播录制需要系统 `ffmpeg`；`Pillow` 为可选 extra（`acfunsdk[saver]`，当前非必需）。

> **Windows 控制台提示**：系统控制台默认 GBK 时，直接 `print` 含 emoji 的标题可能抛 `UnicodeEncodeError`。可在脚本开头执行 `import sys; sys.stdout.reconfigure(encoding='utf-8', errors='replace')`。

---

## 2. 快速开始

```python
from acfunsdk import Acer

# 访客模式：实例化时会请求 app 页与访客 token（会发起网络请求）
with Acer() as acer:
    video = acer.get('https://www.acfun.cn/v/ac4741185')
    print(video)                       # AcVideo([ac4741185]...)
    print(video.title)
    print(video.up_name, video.view_count, video.comment_count)
```

不使用 `with` 时，请在结束时调用 `acer.close()` 释放底层 `httpx.Client`：

```python
from acfunsdk import Acer

acer = Acer()
try:
    article = acer.get('https://www.acfun.cn/a/ac37416587')
    print(article.title, article.tags)
finally:
    acer.close()
```

- `Acer()` 默认以**访客身份**初始化，不登录即可获取公开内容。
- `Acer` 及返回的内容对象本身是**同步对象**，构造或调用方法时会同步发起 HTTP 请求；异步用法见[第 6 节](#6-异步调用)。
- 无法识别的 URL 会返回 `None`，请先判断返回值再访问属性。

---

## 3. Acer 初始化与登录

### 3.1 构造参数

```python
Acer(
    *, 
    timeout=10,
    follow_redirects=True,
    proxy=None,
    trust_env=True,
    retries=0,
    cookie_dir=None,
    auto_signin=False,
    **kwargs,
)
```

| 参数 | 默认值 | 说明 |
| --- | --- | --- |
| `timeout` | `10` | 传给 `httpx.Client` 的请求超时（秒） |
| `follow_redirects` | `True` | 是否自动跟随重定向 |
| `proxy` | `None` | 代理地址，透传给 `httpx.Client` |
| `trust_env` | `True` | 是否读取系统环境变量中的代理等配置 |
| `retries` | `0` | **GET** 请求的重试次数（网络异常或 5xx/429 时重试并退避，429 支持 `Retry-After`；POST 不重试） |
| `interval` | `None` | 翻页/点赞等操作的等待间隔（秒）；`None` 用接口默认值，`0` 不等待 |
| `cookie_dir` | `None` | Cookie 文件保存/读取目录，默认当前工作目录 |
| `auto_signin` | `False` | 登录后是否自动执行每日签到 |

`**kwargs` 还支持：

| 关键字 | 说明 |
| --- | --- |
| `loading` | Cookie 用户名，实例化时等价于调用 `loading(...)` |
| `username` + `password` | 实例化时直接登录，等价于调用 `login(...)` |
| `header` | 自定义请求头，默认 `AcSource.header` |
| `saver_path` | 保存目录（首次访问 `acer.saver` 时创建；懒加载）；`acsaver_path` 为兼容别名 |
| `saver_config` | `SaverConfig` 或 dict（quality/ffmpeg/web_path/web_manifest_url/…） |

### 3.2 访客初始化

```python
from acfunsdk import Acer

acer = Acer(timeout=15, retries=1)
print(acer.is_logined)   # False
print(acer.uid)          # 访客 userId
print(acer.did)          # 设备标识，形如 web_...
print(acer.tokens)       # 包含 userId / ssecurity / visitor_st
acer.close()
```

### 3.3 账号密码登录

```python
from acfunsdk import Acer

acer = Acer(cookie_dir='./cookies')
ok = acer.login('your_username', 'your_password')
print(ok, acer.is_logined, acer.uid, acer.username)
```

- 签名：`login(username, password, key=None, captcha=None) -> bool`。
- 登录成功返回 `True`，随后自动拉取个人信息并初始化账号模块；Cookie 保存为 `<cookie_dir>/<username>.cookies`（目录不存在会自动创建）。
- 需要验证码时，可传入 `key` 与 `captcha`。
- 也可在实例化时直接登录：`Acer(username='your_username', password='your_password', cookie_dir='./cookies')`。
- Cookie 文件仅做简单编码（`B64s`），**不是加密**；请勿提交到版本库或分享给他人（仓库 `.gitignore` 已忽略 `*.cookies`）。

### 3.4 读取已保存的 Cookie（loading）

```python
from acfunsdk import Acer

# 等价于 acer = Acer(cookie_dir='./cookies'); acer.loading('your_username')
acer = Acer(cookie_dir='./cookies', loading='your_username')
print(acer.is_logined, acer.username)
```

- 签名：`loading(username)`；从 `<cookie_dir>/<username>.cookies` 读取 Cookie 并恢复登录态。
- `cookie_dir=None` 时使用**当前工作目录**；注意 Cookie 文件名就是 `<username>.cookies`。
- 文件不存在抛 `FileNotFoundError`；内容无法解析抛 `WabbyWabbo`。
- 实例化时若同时传入 `loading` 与 `username`/`password`，优先使用 `loading`。

### 3.5 自动签到（auto_signin）

```python
from acfunsdk import Acer

# 登录成功后自动调用 signin()（账号写操作，按需开启）
acer = Acer(cookie_dir='./cookies', loading='your_username', auto_signin=True)
```

`auto_signin=True` 仅在已登录（`loading` 或 `username` + `password`）时生效；访客模式下不会签到。

### 3.6 退出登录与关闭

```python
from acfunsdk import Acer

acer = Acer(cookie_dir='./cookies', loading='your_username')
acer.logout()   # 请求退出接口，重建 client，清空登录状态与账号模块，返回 True
acer.close()    # 关闭底层 httpx.Client（logout 之后仍可继续以访客身份使用）
```

### 3.7 常用账号接口（均需登录）

未登录调用会抛 `NotInCar`。

```python
from acfunsdk import Acer

with Acer(cookie_dir='./cookies', loading='your_username') as acer:
    print(acer.acoin())                    # 蕉币余额等，失败返回 None
    hist = acer.history(page=1, limit=10, obj=True)
    for item in hist.get('histories', []):
        print(item)
    # 以下为账号写操作，确认后再取消注释
    # acer.signin()                        # 每日签到，已签到或成功返回 True
    # acer.setup_signature('新签名')       # 修改签名（平台不支持清空为空串/纯空白；如需“清空”可传 '\u3000' 等不可见字符）
    # acer.like_add(2, 4741185)            # 点赞；like_delete 取消点赞
    # acer.throw_banana(2, 4741185, 1)     # 投蕉，count 限制在 1~5
    # acer.history_del_all()               # 清空全部历史；'1,2' 仅视频，'3' 仅文章
```

| 方法 | 返回值 | 说明 |
| --- | --- | --- |
| `signin()` | `bool` | 每日签到；`data['signIn'] is True` 时直接返回 `True` |
| `acoin()` | `dict \| None` | 蕉币账户信息（如 `aCoinAmount`） |
| `setup_signature(text)` | `bool` | 修改个人签名；平台不支持清空为空串/纯空白（返回成功但不生效），可传不可见字符（如 `'\u3000'`） |
| `throw_banana(rtype, rid, count)` | `bool` | 投蕉，`count` 会被限制在 1~5 |
| `like_add(otype, oid)` / `like_delete(otype, oid)` | `bool` | 点赞/取消点赞；`otype` 为资源类型（`'1'` 番剧映射为 18） |
| `history(page=1, limit=10, obj=False)` | `dict` | 浏览历史；`obj=True` 时 `histories` 中类型 1~3 的条目转为对象 |
| `history_del_all(rtype='')` | `bool` | 清空历史：`''` 全部、`'1,2'` 视频、`'3'` 文章 |
| `update_token(data)` | `dict` | 内部辅助：向表单附加 `acfun.midground.api_st` 或 `acfun.api.visitor_st` |

---

## 4. acer.get() URL 路由表

`acer.get(url, title=None)` 等价于 `acer.acfun.get(url, title=None)`：先把 `http://` 归一化为 `https://`，再按 URL 路由到对应对象。

| 类型 | URL 形式 | 返回类型 | 说明 |
| --- | --- | --- | --- |
| 首页 | `https://www.acfun.cn` 或 `https://www.acfun.cn/` | `AcIndex` | |
| 直播首页 | `https://live.acfun.cn` 或 `https://live.acfun.cn/` | `AcLive` | |
| 频道页 | `https://www.acfun.cn/v/list{cid}/index.htm` | `AcChannel` | 从 URL 提取 `cid` |
| 排行页 | `https://www.acfun.cn/rank/list/?pcid=...&cid=...&range=...` | `AcRank` | `pcid`→`cid`，`cid`→`sub_cid`，`range`→`date_range` |
| 番剧列表 | `https://www.acfun.cn/bangumilist...` | `AcBangumiList` | |
| 搜索页 | `https://www.acfun.cn/search?keyword=...&type=...` | `AcSearch` | `keyword` 必填；`type` 可选 complex/video/user/article/bangumi/album |
| 视频 | `https://www.acfun.cn/v/ac{id}` | `AcVideo` | 支持 `_分P` 后缀（如 `ac4741185_2`），自动截断 |
| 文章 | `https://www.acfun.cn/a/ac{id}` | `AcArticle` | |
| 合辑 | `https://www.acfun.cn/a/aa{id}` | `AcAlbum` | |
| 番剧 | `https://www.acfun.cn/bangumi/aa{id}` | `AcBangumi` | 支持 `_36188_...` 后缀 |
| UP 主 | `https://www.acfun.cn/u/{uid}` | `AcUp` | |
| 动态 | `https://www.acfun.cn/moment/am{id}` | `AcMoment` | |
| 直播 | `https://live.acfun.cn/live/{uid}` | `AcLiveUp` | |
| 分享视频 | `https://m.acfun.cn/v/?ac={id}` | `AcVideo` | 取 `ac` 参数并去掉 `_` 后缀 |
| 分享直播 | `https://m.acfun.cn/live/detail/{uid}` | `AcLiveUp` | |
| 涂鸦单页 | `https://hd.acfun.cn/doodle/{id}` | `AcDoodle` | 支持 `.html` 后缀 |
| 涂鸦短链 | `https://hd.acfun.cn/s/...` | 目标对象 | 解析跳转中的 `wLink` 后再次路由 |
| 站内图片 | CDN 域名下的 URL | `AcImage` | 域名列表来自 `acer.acfun.cdn_domain` |
| 其他站内链接 | `*.acfun.cn` | `AcLink` | 可传 `title` 参数 |
| 未知链接 | 其他 | `None` | |

说明：

- 视频/番剧的 `_` 后缀只在这两类路由中截断；URL 的 query 与 fragment 在内容页路由中会被忽略。
- 带 `keyword` 参数的搜索页 URL 会被 `get()` 解析为 `AcSearch`；缺少 `keyword` 时仍按普通站内链接返回 `AcLink`。也可以直接用 `acer.acfun.AcSearch(...)`。
- 涂鸦短链请求使用 `follow_redirects=False` 读取 `Location`，再递归路由。

```python
from acfunsdk import Acer

with Acer() as acer:
    video = acer.get('https://www.acfun.cn/v/ac4741185')
    video2 = acer.get('https://www.acfun.cn/v/ac4741185_2')      # 多 P 链接 -> 同一个 ac 号
    share = acer.get('https://m.acfun.cn/v/?ac=37086357')        # 移动端分享 -> AcVideo
    article = acer.get('https://www.acfun.cn/a/ac37416587')
    album = acer.get('https://www.acfun.cn/a/aa6001205')
    bangumi = acer.get('https://www.acfun.cn/bangumi/aa6147910')
    up = acer.get('https://www.acfun.cn/u/39088')
    moment = acer.get('https://www.acfun.cn/moment/am2797962')
    live = acer.get('https://live.acfun.cn/live/378269')
    channel = acer.get('https://www.acfun.cn/v/list1/index.htm')
    rank = acer.get('https://www.acfun.cn/rank/list/?pcid=1&cid=2&range=WEEK')
    index = acer.get('https://www.acfun.cn/')
    link = acer.get('https://www.acfun.cn/info', title='关于AcFun')  # AcLink
    print(type(video).__name__, type(channel).__name__, type(link).__name__)
    print(acer.get('https://example.com/'))                          # None
```

### 直接构造与 resource()

不经过 URL 时，可用 `acer.acfun` 的工厂方法：

```python
from acfunsdk import Acer

with Acer() as acer:
    video = acer.acfun.AcVideo(4741185)          # 也可传字符串 'ac4741185'
    article = acer.acfun.AcArticle(37416587)
    album = acer.acfun.AcAlbum(6001205)
    bangumi = acer.acfun.AcBangumi(6147910)
    up = acer.acfun.AcUp(39088)
    moment = acer.acfun.AcMoment(2797962)
    live = acer.acfun.AcLiveUp(378269)
    # 按资源类型构造
    print(acer.acfun.resource(2, 4741185))       # AcVideo
```

`acer.acfun.resource(rtype, rid)` 支持的 `rtype`：

| rtype | 类型 | 返回对象 |
| --- | --- | --- |
| `1` | 番剧 | `AcBangumi` |
| `2` | 视频 | `AcVideo` |
| `3` | 文章 | `AcArticle` |
| `4` | 合辑 | `AcAlbum` |
| `5` | 用户 | `AcUp` |
| `10` | 动态 | `AcMoment` |

> 映射表里还登记了 `6`（评论），但 `AcComment` 需要 `(rtype, rid)` 两个参数，`resource(6, rid)` 会抛 `ValueError`（提示改用 `AcComment(rtype, rid)`）；评论请直接使用 `acer.acfun.AcComment(rtype, rid)`。未知类型也会抛 `ValueError`。

---

## 5. 内容对象常用用法

以下示例默认已创建 `acer`（`with Acer() as acer:` 或登录后的 `Acer`）。写操作（评论、弹幕、点赞、投蕉、关注等）已在示例中注释，需要登录后按需取消注释；请遵守 AcFun 用户协议并控制请求频率。

### 5.1 视频（AcVideo / VideoItem）

```python
from acfunsdk import Acer

with Acer() as acer:
    video = acer.get('https://www.acfun.cn/v/ac4741185')
    # 或：video = acer.acfun.AcVideo(4741185)
    print(video.title, video.cover)
    print(video.up_uid, video.up_name, video.up())      # up() 返回 AcUp
    print(video.view_count, video.like_count, video.stow_count,
          video.banana_count, video.share_count, video.comment_count)
    print(video.create_time)                            # datetime
    print(video.qrcode, video.mobile_url, video.mobile_qrcode)

    # 分 P：默认第 0 P，返回 VideoItem
    part = video.video(0)
    print(part.vid, part.sub_title, part.quality)       # quality 为清晰度列表
    url, backups = part.m3u8_url()                      # 默认 quality=0, hevc=True
    print(url, len(backups))                            # only_url=True 返回 (url, backupUrl列表)
    url_1080p, _ = part.m3u8_url('1080p')               # 也可传 qualityType 字符串
    info = part.m3u8_url(0, hevc=False, only_url=False)  # 返回完整清晰度字典
    print(info['qualityType'])
    # part.play()  # 使用系统默认播放器；也可传播放器路径：part.play(r'C:\path\to\PotPlayerMini64.exe', quality='1080p')
    # part.scenes / part.hotspot / part.danmaku

    # 相关推荐：obj=True 返回 AcVideo 列表
    print(len(video.recommends()), len(video.recommends(obj=True)))
    print(video.AcChannel())                            # 所在频道 AcChannel
    # 交互（需登录）
    # video.like(True); video.like(False)
    # video.favorite(True); video.favorite(False)
    # video.banana(1)                                   # 投蕉 1~5
    # video.comment(); video.report(crime, proof, description)
```

要点：

- `AcVideo(rid)` 会去掉字符串开头的 `ac` 与 `_` 后缀；`video.video(index)` 越界会抛 `IndexError`。
- `VideoItem.m3u8_url(quality=0, hevc=True, only_url=True)`：`only_url=True` 时返回 `(url, backup_url_list)` 元组；`only_url=False` 时返回包含 `qualityType`、`url`、`backupUrl` 等的字典。清晰度越界或缺少播放数据会抛 `ValueError` / `WabbyWabbo`。
- `VideoItem.play(player_path=None, quality='1080p', hevc=True)`：`player_path` 省略时使用系统默认播放器（Windows 读取 `.m3u/.m3u8/.mp4` 默认关联命令，读不到时 `os.startfile`；macOS `open`；其他 `xdg-open`）；传入路径时调用该播放器（文件名含 `potplayer` 时附带 `/title`）。若该清晰度不存在会抛 `ValueError`，建议先查看 `part.quality` 或显式传 `quality=0`。
- `video.like(True/False)`、`video.favorite(True/False)`、`video.banana(count)` 需登录；`video.report(...)` 参数为 `(crime, proof, description)`。

### 5.2 文章（AcArticle / AcWen）

```python
from acfunsdk import Acer

with Acer() as acer:
    article = acer.get('https://www.acfun.cn/a/ac37416587')
    print(article.title, article.up_name, article.view_count)
    print(article.tags)                                 # 标签列表
    for part in article.contents:                       # 正文分段（parts）
        print(part)
    print(article.cover)
    recs = article.recommends(obj=True)                 # 相关文章 AcArticle 列表
    print(len(recs))
    wen = article.AcWen()                               # 同分区文章流，可能为 None
    if wen is not None:
        for a in wen.feed(obj=True):
            print(a.title)
    # 交互（需登录）：article.like(True) / article.favorite(True) / article.banana(1) / article.comment()
```

`AcWen` 也可直接构造，按游标翻页：

```python
with Acer() as acer:
    wen = acer.acfun.AcWen(realm_ids=None, sort_type='createTime',
                           time_range='all', only_original=False, limit=10)
    batch = wen.feed(obj=True)        # obj=True 返回 AcArticle 列表，False 返回原始 dict 列表
    if batch:
        print(batch[0].title)
    wen.clean_cache()                 # 清空已累计的 article_data
```

- `sort_type` 可选 `createTime` / `lastCommentTime` / `hotScore`；`time_range` 可选 `all` / `oneDay` / `threeDay` / `oneWeek` / `oneMonth`，非法值抛 `ValueError`。
- `feed()` 会更新 `cursor` 并累计 `article_data`；`cursor == 'no_more'` 或接口返回非 0 时返回 `None`。

### 5.3 合辑（AcAlbum）

```python
from acfunsdk import Acer

with Acer() as acer:
    album = acer.get('https://www.acfun.cn/a/aa6001205')
    # 或：album = acer.acfun.AcAlbum(6001205)
    print(album.title, album.up_name, album.cover)
    print(album.info)                     # albumInfo 原始字典
    raw_items = album.list()              # 原始内容列表
    objs = album.list(obj=True)           # AcVideo / AcArticle 列表
    print(len(raw_items), len(objs))
    print(album.up())                     # 作者 AcUp
    # 交互（需登录）：album.favorite(True) / album.favorite(False)
```

构造 `AcAlbum` 时会自动拉取全部合辑内容（`loading_more()`）；`album.up_uid` / `album.up_name` 来自 `albumInfo`。

### 5.4 番剧（AcBangumi / AcBangumiList）

```python
from acfunsdk import Acer

with Acer() as acer:
    bangumi = acer.get('https://www.acfun.cn/bangumi/aa6147910')
    # 或：bangumi = acer.acfun.AcBangumi(6147910)
    print(bangumi.title, bangumi.cover_image('h'), bangumi.cover_image('v'))
    print(len(bangumi.episode_data))      # 分集列表
    ep = bangumi.video(0)                 # 第 0 集 -> VideoItem
    print(ep.sub_title, ep.vid)
    url, backups = ep.m3u8_url()
    print(bangumi.season())               # 关联番剧原始列表；obj=True 返回 AcBangumi 列表
    print(bangumi.get_part_list())        # 当前番剧分集 items
    # 交互（需登录）：bangumi.like(True) / bangumi.favorite(True) / bangumi.banana(1) / bangumi.comment()

    # 番剧列表
    bl = acer.acfun.AcBangumiList()
    print(bl.menu_filter, bl.default_filter)
    page = bl.page(page=1)                # dict: items / page_now / page_total / page_size / total_count
    if page:
        print(page['total_count'], page['items'][0]['title'])
```

- `bangumi.video(index)` 越界会抛 `IndexError`；`bangumi.title` 在 404 时返回提示文案。
- `AcBangumiList.page(filters=None, page=1, obj=False)` 的 `filters` 可由 `tans_filters()` 把筛选项名称转换为 id 串；`page_from_url(full_url, obj=False)` 可直接解析带 `filters`、`pageNum` 参数的番剧列表 URL。

### 5.5 UP 主（AcUp）

```python
from acfunsdk import Acer

with Acer() as acer:
    up = acer.get('https://www.acfun.cn/u/39088')
    # 或：up = acer.acfun.AcUp(39088)
    print(up.uid, up.name, up.avatar, up.is_404)
    up.loading()                          # 解析空间页，读取投稿与关注计数
    print(up.video_count, up.article_count, up.album_count,
          up.following_count, up.followed_count)
    for v in up.video(page=1, limit=5, orderby='newest'):
        print(v.title)
    print(len(up.article(page=1, limit=5)))
    print(len(up.album(page=1, limit=5)))
    print(len(up.following(page=1, limit=5)))   # AcUp 列表
    print(len(up.followed(page=1, limit=5)))
    print(up.AcLive())                    # 对应直播间 AcLiveUp
    # 关注/取关（需登录）：up.follow_add(attention=None) / up.follow_remove()
```

- `orderby` 可选 `'newest'` / `'hotest'`，其他值抛 `ValueError`。
- `AcUp` 构造时只请求 `userInfo` 接口；投稿与关注计数需要显式调用 `up.loading()`。
- `AcUp(uid, up_data=...)` 传入 `up_data` 时只使用该数据、不再请求 `userInfo`；不传时构造即请求 `userInfo`。

### 5.6 动态（AcMoment / MyMoment）

```python
from acfunsdk import Acer

with Acer() as acer:
    moment = acer.get('https://www.acfun.cn/moment/am2797962')
    # 或：moment = acer.acfun.AcMoment(2797962)
    print(moment.title, moment.source_describe)
    print(moment.moment_data, moment.source_data, moment.source_obj)
    print(moment.mobile_url, moment.mobile_qrcode)
    # 交互（需登录）：moment.like(True) / moment.banana(1) / moment.comment()

# 关注动态流（需登录）
with Acer(cookie_dir='./cookies', loading='your_username') as acer:
    acer.moment.set_tab('all')            # all / video / article / moment
    feeds = acer.moment.feed(limit=10, obj=True)   # obj=False 返回原始 dict 列表
    for item in feeds:
        print(item)
    more = acer.moment.feed(limit=10, refresh=False)  # 继续翻页；refresh=True 重置游标
```

`set_tab(tab)` 切换类型时会清空 `cursor` 与 `moment_data`；`feed()` 会更新 `cursor` 并累计 `moment_data`。

### 5.7 直播（AcLive / AcLiveUp / LiveItem）

```python
from acfunsdk import Acer

with Acer() as acer:
    live = acer.get('https://live.acfun.cn/live/378269')
    # 或：live = acer.acfun.AcLiveUp(378269)
    print(live.title, live.username, live.cover, live.uid)
    if live.live is not None and live.live.is_open:
        print(live.live.title, live.live.start_time, live.live.liveId)
        print(live.live.m3u8_url())                    # 默认清晰度（quality=-1），返回 URL
        print(live.live.m3u8_url(0, only_url=False))   # 某档清晰度完整字典
        # live.live.play()  # 使用系统默认播放器；也可传播放器路径：live.live.play(r'C:\path\to\PotPlayerMini64.exe')
    else:
        print('当前未开播')
    print(live.contents(obj=True))        # 主播投稿视频 AcVideo 列表
    print(live.up(), live.qrcode, live.mobile_url, live.mobile_qrcode)
    # 登录后可用：live.my_balance() / live.medal_info() / live.push_danmaku(text)
    #             live.like(times) / live.gift_list() / live.send_gift(gift_id, size, times=1)
    #             live.report_host(code, reason=None) / live.report_audience(code, reason=None)

    # 直播列表：AcLive 构造时拉取列表，60 秒内复用缓存
    live_page = acer.acfun.AcLive()       # 或 acer.get('https://live.acfun.cn')
    for item in live_page.list(obj=True):
        print(item)
    print(live_page.get(378269))          # AcLiveUp
```

- 未开播时 `live.live` 为 `None`，`live.title` 返回 `'未开播'`；`push_danmaku()`、`like()`、`gift_list()`、`send_gift()` 在未开播时返回 `False`。
- 用 `AcLive().list(obj=True)` 得到的 `AcLiveUp`（`data` 预填、未加载直播状态）会直接返回预填的 `title`；`AcUp` 为惰性属性，未访问前不会请求 `userInfo`。
- `live.my_balance()` 返回 `{'acb': ..., 'banana': ...}`；`live.send_gift()` 会校验礼物 id、批量数量与余额。
- 直播播放地址 `LiveItem.m3u8_url(quality=-1, only_url=True)`：`quality=-1` 取 `defaultSelect` 档；`only_url=False` 返回该档字典。

### 5.8 评论（AcComment / Comment）

```python
from acfunsdk import Acer

with Acer() as acer:
    comment = acer.get('https://www.acfun.cn/v/ac4741185').comment()
    # 或：comment = acer.acfun.AcComment(2, 4741185)
    comment.get_all_comments()             # 拉取热评、主楼与子评论；可传 max_pages（或 limit，旧参数）限制主楼页数
    print(len(comment.hot_comments), len(comment.root_comments), len(comment.sub_comments))
    for c in comment.hot():
        print(c)
    first = comment.list()[0]
    print(first.cdata('content'), first.cdata('userName'), first.cdata('floor'))
    print(first.up())                      # 评论者 AcUp
    print(comment.get(1))                  # 按楼层取 Comment；不存在返回 None
    print(comment.find(first.cdata('commentId')))   # 按 commentId 取（主楼与子评论均可）
    # 楼层模式（可选）：comment.get_all_floors(max_pages=2) 填充 comment.commentIds / comment.commentsMap
    # 写操作（需登录）
    # comment.add('评论内容')              # 可传 reply_id
    # comment.delete(floor=1)
    # first.like(); first.unlike(); first.delete()
    # first.report(crime, proof, description)
```

- `AcComment(rtype, rid)` 的 `rtype`：`1` 番剧、`2` 视频、`3` 文章、`10` 动态；其他值抛 `ValueError`。
- 内容对象上的 `comment()`（视频/文章/番剧/动态/涂鸦）已自动带上对应 `rtype` 与 `rid`。
- `Comment` 没有 `.content` 属性，正文请用 `c.cdata('content')`；`ReplyMsg.content` 才是消息对象上的字符串属性。
- 构造 `AcComment` 时不会自动拉取评论，需要显式调用 `get_all_comments()` 或 `get_all_floors()`。

### 5.9 弹幕（AcDanmaku / Danmaku）

```python
from acfunsdk import Acer

with Acer() as acer:
    video = acer.acfun.AcVideo(4741185)
    part = video.video(0)                  # VideoItem
    danmaku = part.danmaku                 # 或 acer.acfun.AcDanmaku(part.vid, video)
    print(len(danmaku.danmaku_data))       # 构造时自动拉取全部弹幕
    for dm in danmaku.list()[:5]:
        print(dm.danmakuId, dm.body, dm.position, dm.userId)
    # 写操作（需登录）
    # danmaku.add('弹幕内容', ms=1000, color=16777215, mode=1, size=25)
    # dm.like(); dm.like_cancel()
    # dm.block_words(); dm.block_acer()
    # dm.block_words_delete(); dm.block_acer_delete(); dm.report()
```

- `AcDanmaku(video_id, parent, data=None)` 的 `video_id` 是视频的 `vid`（即 `video.video_list[i]['id']` 或 `VideoItem.vid`），**不是 ac 号**；`parent` 传所属的 `AcVideo` 或 `AcBangumi`。
- `danmaku.add(words, ms, color=16777215, mode=1, size=25)` 的 `ms` 为弹幕出现时间（毫秒），`size` 常用 25（中）/16（小）。
- `AcDanmaku` 也可传 `data=[...]` 复用已有弹幕列表（`AsyncAcer.danmaku()` 即如此）。

### 5.10 搜索（AcSearch / search_user / username_check）

```python
from acfunsdk import Acer

with Acer() as acer:
    search = acer.acfun.AcSearch('关键词', s_type='video')
    print(search.keyword, search.search_type, search.sort_type)
    results = search.page(num=1, sortby=1, channel_id=0)   # sortby 1~5
    for item in results:
        print(item)
    # s_type 可选：complex / video / user / article / bangumi / album
    # 用户搜索：obj=False 返回原始 dict；obj=True 时 userList 为 AcUp 列表
    data = acer.acfun.search_user('dolacmeo', page=1, obj=False)
    users = acer.acfun.search_user('dolacmeo', obj=True)['userList']
    print(users[:1])
    print(acer.acfun.username_check('some_name'))   # True 表示名称可用
```

- `AcSearch(keyword=None, s_type=None)`：未传 `keyword` 时尝试使用接口返回的第一个热词，仍为空则抛 `ValueError`；`s_type` 非法时回退为 `complex`。
- `sort_type` 列表为 `['相关', '最多观看', '最多评论', '最多收藏', '最新发布']`，对应 `sortby=1~5`；超出范围会回退为 1。
- `page()` 返回对象列表（`AcVideo` / `AcArticle` / `AcAlbum` / `AcBangumi` / `AcUp`），解析失败时抛 `WabbyWabbo`。

### 5.11 排行（AcRank）

```python
from acfunsdk import Acer

with Acer() as acer:
    rank = acer.acfun.AcRank(cid=1, sub_cid=None, limit=10, date_range='DAY')
    print(rank.referer)
    print(rank.contents())      # AcVideo / AcArticle 列表；无数据时返回 None
    print(rank.ups())           # AcUp 列表；无数据时返回 None
    print(rank.channel())       # 对应 AcChannel
    # 也可从排行页 URL 进入：acer.get('https://www.acfun.cn/rank/list/?pcid=1&cid=2&range=WEEK')
```

`date_range` 可选 `'DAY'` / `'THREE_DAYS'` / `'WEEK'`（其他值回退为 `DAY`）；`limit` 为 `rankLimit`。

### 5.12 频道（AcChannel / ChannelBlock / BlockContent）

```python
from acfunsdk import Acer

with Acer() as acer:
    channel = acer.acfun.AcChannel(1)      # 主频道；或 acer.get('https://www.acfun.cn/v/list1/index.htm')
    print(channel.cid, channel.name, channel.ctype, channel.is_main, channel.is_404)
    print(channel.hot_words())
    for block in channel.blocks():
        print(block.name, block.blockType)
        for content in block.list():       # BlockContent 列表
            print(content.name, content.contentCount)
    print(channel.ranks(limit=10, date_range='WEEK'))

    # 子频道：videos() 可用（主频道 ctype 为 'main'/'wen'，videos() 返回 None）
    sub = acer.acfun.AcChannel(106)        # 动画综合
    print(sub.ctype, len(sub.videos(page=1, sortby='viewCount', duration='all', datein='default', obj=True)))
    # 文章频道
    wen_channel = acer.acfun.AcChannel(63)
    print(wen_channel.ctype, wen_channel.articles())
```

- `ctype` 取值：主站视频频道 `'main'`、文章频道 `'wen'`（cid 63 及其子频道）、子频道 `'videos'`。
- `videos()` 的 `sortby` 可选 `rankScore` / `createTime` / `viewCount` / `commentCount` / `bananaCount` / `danmakuCount`；`duration` 可选 `all` / `0,5` / `5,30` / `30,60` / `60,`；`datein` 可选 `default` 或 `20100101,20150101` 这类区间。非法值抛 `ValueError`。
- 主频道（`is_main=True`）会加载页面并提供 `blocks()` / `hot_words()`，但其 `ctype` 为 `main` 或 `wen`，`videos()` 返回 `None`；子频道（`is_main=False`）不加载页面，`blocks()` / `hot_words()` 返回 `None`，当 `ctype == 'videos'` 时 `videos()` 可用。
- `BlockContent.list(obj=True)` 按 `mediaType` 返回 `AcVideo` / `AcArticle` / `AcBangumi` / `AcUp` / `AcImage`。

### 5.13 首页（AcIndex / AcPagelet）

```python
from acfunsdk import Acer

with Acer() as acer:
    index = acer.acfun.AcIndex()           # 或 acer.get('https://www.acfun.cn/')
    print(index.index_pagelets)
    banner = index.get('banner')           # 可省略 pagelet_ 前缀
    douga = index.get('douga')             # 动画分区
    footer = index.get('footer')
    print(banner['title'], len(douga['items']), list(footer['links'])[:2])
    print(index.get('banner', obj=True))   # 图片/视频/链接等转为对象
    for ch in index.nav_list():            # 导航频道 AcChannel 列表
        print(ch.name)
```

- 支持的 `area`：页面内 pagelet（`banner`、`navigation`、`top_area`、`monkey_recommend`、`live`、`spring_festival`、`list_banana`、`footer`）与接口 pagelet（`header`、`douga`、`game`、`amusement`、`bangumi_list`、`life`、`tech`、`dance`、`music`、`film`、`fishpond`、`sport`）。未知区域抛 `ValueError('area not support')`。
- `AcPagelet.to_dict(obj=False)` 解析失败时返回 `None`（记录 warning），不会让整个首页失败。

### 5.14 消息（MyMessage 及消息对象）

```python
from acfunsdk import Acer

# 需要登录；未登录时 acer.message 为 None
with Acer(cookie_dir='./cookies', loading='your_username') as acer:
    print(acer.message.unread)                  # 未读计数 dict；失败返回 None
    replies = acer.message.reply(page=1, obj=True)   # ReplyMsg 列表
    for msg in replies[:3]:
        print(msg, msg.create_at, msg.content)
        print(msg.user())                       # 发送者 AcUp
        print(msg.content_obj(), msg.replay())  # 内容对象 / 被回复的 Comment
    likes = acer.message.like(obj=True)         # LikeMsg
    ats = acer.message.at(obj=True)             # AtMsg
    gifts = acer.message.gift(obj=True)         # GiftMsg（含 banana 数量）
    notices = acer.message.notice(obj=True)     # NoticeMsg
    systems = acer.message.system(obj=True)     # SystemMsg
```

`reply` / `like` / `at` / `gift` / `notice` / `system` 的 `obj=False` 返回原始 dict 列表，`obj=True` 返回对应消息对象；`page` 从 1 开始。

### 5.15 关注（MyFollow）

```python
from acfunsdk import Acer

# 需要登录；未登录时 acer.follow 为 None
with Acer(cookie_dir='./cookies', loading='your_username') as acer:
    print(acer.follow.groups())                 # 关注分组列表
    fans = acer.follow.my_fans(page=1, limit=10, obj=True)   # 粉丝 AcUp 列表
    # 以下为账号写操作，确认后再取消注释
    # acer.follow.add(39088)                  # attention=True 特别关注 / False 取消特别关注
    # acer.follow.remove(39088)               # 取消关注
    # acer.follow.group_add('新分组')
    # acer.follow.group_rename(gid, '新名称')
    # acer.follow.group_remove(gid)
```

### 5.16 收藏（MyFavourite / MyAlbum）

```python
from acfunsdk import Acer

# 需要登录；未登录时 acer.favourite / acer.album 为 None
with Acer(cookie_dir='./cookies', loading='your_username') as acer:
    fav = acer.favourite
    print(fav.folders, fav.default_fid)         # 构造时已加载视频收藏夹
    fav.video_groups()
    print(fav.video_list(fid=fav.default_fid, page=1, limit=10))
    print(fav.article_list(page=1, limit=10))
    print(fav.bangumi_list(page=1, limit=10))
    print(fav.album_list(page=1, limit=10))
    # 以下为账号写操作，确认后再取消注释
    # fav.add(2, 4741185)                       # rtype 2 视频（内部映射为 9）/ 3 文章 等
    # fav.cancel(2, 4741185)
    # fav.video_group_add('新收藏夹')
    # fav.video_group_rename(fid, '改名'); fav.video_group_remove(fid)

    # 我的收藏合集（acer.album）
    print(acer.album.list(page=1, size=10))
    # album_id = acer.album.add(title='标题', rtype=2, cover='https://...', intro='简介', status=1)
    # acer.album.update(album_id, title='标题', rtype=2, cover='https://...', intro='简介', status=1)
    # acer.album.contents_add(album_id, rtype=2, rids=[4741185])
    # acer.album.contents_del(album_id, rids=['内容id'])
    # acer.album.remove(album_id)
```

`MyAlbum.add()` 的 `rtype` 为 `2`（视频）或 `3`（文章），`status` 为 `1` 或 `2`；`contents_add` 的 `rids` 可传逗号分隔字符串或列表。

### 5.17 投稿中心（MyContribute）

```python
from acfunsdk import Acer

# 需要登录；未登录时 acer.contribute 为 None
with Acer(cookie_dir='./cookies', loading='your_username') as acer:
    c = acer.contribute
    print(c.my_articles(page=1, status='all', sortby='recently'))
    print(c.my_videos(page=1, status='passed', sortby='viwed'))
    print(c.data_center(days=7))
    print(c.data_center_detail('video', days=7, sortby='viewCount'))
    print(c.get_live_config())
```

- `status` 可选 `all` / `passed` / `posting` / `returned`；`sortby` 可选 `viwed`（最多阅读，源码拼写如此）/ `banana` / `recently`。
- `data_center_detail(rtype, days=1, sortby='viewCount')`：`rtype` 可选 `video` / `article` / `live`；`sortby` 可选 `viewCount` / `commentCount` / `stowCount` / `shareCount` / `bananaCount`；非法值抛 `ValueError`。
- `post_article()` 与 `post_video()` 目前仅为占位，不执行任何操作。

### 5.18 弹幕管理（MyDanmaku）

```python
from acfunsdk import Acer

# 需要登录；未登录时 acer.danmaku 为 None
with Acer(cookie_dir='./cookies', loading='your_username') as acer:
    dm = acer.danmaku
    print(dm.advance_config())
    print(dm.forbidden_words())
    print(dm.advance_list(page=1, ac_num=4741185))
    print(dm.danmaku_list(page=1, ac_num=4741185, search='弹幕'))
    # 以下为账号写操作，确认后再取消注释
    # dm.advance_setup(1)                 # 1 任何人 / 2 仅限粉丝 / 3 仅限互相关注 / 4 关闭高级弹幕
    # dm.forbidden_add('屏蔽词')
    # dm.forbidden_del('屏蔽词')
    # print(dm.danmaku_protect(ac_num=4741185, danmaku_id=123, on_off=True))
    # print(dm.danmaku_del('123,456'))
```

`advance_list` / `danmaku_list` 支持 `ac_num`（稿件号）、`vid`（videoId）、`search`（弹幕文本）筛选；`danmaku_del` 接收单个 id 或逗号分隔的 id 串。

### 5.19 香蕉商城（BananaMall）

```python
from acfunsdk import Acer

# 需要登录；未登录时 acer.bananamall 为 None
with Acer(cookie_dir='./cookies', loading='your_username') as acer:
    mall = acer.bananamall
    print(mall.shop_list(page=1, size=30, stype=1, asc=False))
    print(mall.my_items(page=1, size=30))
    # mall.set_item(pid=12345, on_off=True)   # 写操作：上架/下架自己的商品
    # mall.my_orders()   # 当前抛出 PermissionError：缺少足够样本获取翻页接口
```

### 5.20 守护团与其他辅助对象

```python
from acfunsdk import Acer
from acfunsdk.page.extra import AcHelp, AcReport, AcAcademy, AcLab, AcScreeningRoom

with Acer(cookie_dir='./cookies', loading='your_username') as acer:
    print(acer.fansclub.medal_list())          # 我的守护团勋章
    print(acer.fansclub.medal_info(378269))    # 某主播勋章信息
    # acer.fansclub.medal_wear(378269, True)   # 写操作：佩戴/卸下（True/False）

with Acer() as acer:
    download = acer.acfun.AcDownload()         # 下载相关
    print(download.Android_apk(), download.iOS_link())
    print(download.emots()[:1])
    lab = AcLab(acer)                          # 注意：AcLab 是类，需要传入 acer
    print(lab.subjects.keys())
    room = acer.acfun.AcScreeningRoom()        # 或 AcScreeningRoom(acer)
    print(list(room.raw_data.keys())[:5])
    print(AcAcademy.acer_teacher()[:1])        # 静态方法，不依赖 Acer 实例
```

其他辅助类：

| 类 / 入口 | 常用成员 | 说明 |
| --- | --- | --- |
| `AcHelp()` | `category`、`hots`、`tab(parent_id)`、`get(question_id)` | 帮助中心；构造与查询直接使用 `httpx`（不继承 `Acer` 的代理/超时配置） |
| `AcInfo` | 类属性 `about`、`contact`、`agreement`、`privacy` 等 | 关于 AcFun 的静态说明文案，无网络请求 |
| `AcReport` | `submit(url, rtype, rid, uid, crime, proof, description)`、`feedback(title, content, tel)` | 静态方法；`crime` 为 1~13 的编号，`url`/`proof`/`description` 至少 5 个字符 |
| `AcAcademy` | `acer_class`、`acer_teacher()` | 阿普学院课程与教师列表 |
| `AcDownload` | `emots()`、`emot_zips()`、`Android_apk()`、`iOS_link()`、`LiveMate_win()`、`VirtualView_win()`、`FaceCatcher_win()` | 客户端/表情包下载地址 |
| `AcLab` | `subjects`、`history`、`screen_room` | 实验室页面；构造时自动加载 |
| `AcScreeningRoom` | `raw_data`、`get_video(key, num)` | 放映厅片单；`get_video()` 返回 `VideoItem` |
| `AcLink` / `AcImage` | `url`、`title` / `src`、`name`、`url`、`container()` | `get()` 对普通站内链接与图片的封装；`container()` 再次路由到内容对象 |

### 5.21 WebSocket：直播事件与私信

WS 能力已内置，默认安装即可使用；WS 代码在独立的 `acfunsdk.ws` 子包中，`import acfunsdk` 不会加载它。

```python
from acfunsdk import Acer

# 直播事件流（访客即可）
with Acer() as acer:
    live = acer.acfun.AcLiveUp(378269)
    with live.watch() as room:
        for event in room.events():
            if event.signal == "CommonActionSignalComment":
                print(event.payload["content"])
```

`AcLiveUp.watch()` 返回 `AcLiveRoom`；`with` 进入时启动并等待 EnterRoomAck，退出时自动关闭。也可以手动 `room.start()` / `room.close()`；`room.connected` / `room.is_open` 表示连接/进房状态。`room.events()` 是普通方法（设置 `on_event` 后调用立即抛 `ValueError`），否则返回迭代器并逐条产出 `LiveEvent`（`kind`、`signal`、`payload`、`raw_data`、`received_at`）。正常关闭/直播结束（`LIVE_CLOSED`/`LIVE_BANNED`/ticket 耗尽/主动 `close()`）迭代器正常结束；不可恢复错误（重连耗尽、登录被拒/禁用等）会先产出 `error`/`status` 事件，再抛出对应 WS 异常（`WSConnectionError`/`WSRemoteError`/`WSProtocolError`）；`on_event` 模式下错误只通过 `error`/`status` 事件回调呈现。

`AcLiveUp.watch(..., user_agent=None, cookie=None)` 与 `AcLiveRoom`/`AcIM` 构造参数 `user_agent`/`cookie` 透传 WS 握手 `User-Agent` 与可选 Cookie，`user_agent` 默认取 `AcSource.websocket_user_agent`；`origin` 默认取 `AcSource.websocket_origin`；握手只发送单个 `Origin` 头。`max_reconnect_attempts=0` 在直播与 IM 中统一表示不限制重连次数（IM 默认 5）。`AcSource.websocket_links` 现为 3 个 `kuaishouzt` 地址（`ws1`/`ws2`/`ws3`，带尾斜杠），原 `kwaizt` 地址移入 `websocket_fallback_links` 并作为默认回退。

```python
from acfunsdk import Acer

# 私信（需要登录；未登录抛 NotInCar）
uid = 39088
with Acer(loading="your_username") as acer:
    with acer.acfun.AcIM() as im:
        sessions = im.get_sessions()
        history = im.pull_messages(uid, 0, 0)  # 默认 count=20
        sent = im.send_text(uid, "你好")
        for event in im.events():
            if event.command == "Push.Message":
                print(event.payload.get("text"))
```

`AcIM` 的旧方法名 `im_get_sessions` / `im_session_start` / `im_session_close` / `im_pull_message` / `im_send` / `im_send_image` 仍然可用；新代码推荐使用 `get_sessions` / `open_session` / `close_session` / `pull_messages` / `send_text` / `send_image`。`pull_messages` 默认 `count=20`，旧别名 `im_pull_message` 保持默认 `count=10`。

`AcIM.events()` 同样为普通方法：设置 `on_event` 后调用立即抛 `ValueError`；正常关闭/终态正常结束；不可恢复错误先产出 `error`/`status` 事件再抛出对应 WS 异常；`on_event` 模式下错误只通过事件回调呈现。

可选参数与旧版入口：`watch(on_event=...)` 与 `events()` 二选一；`watch(log_path=目录)` 只把评论写入 `{uid}_{createTime}.log`；`acfunsdk.ws.AcLiveScreen` / `AcLiveDanmaku` 保留旧版打印/落盘入口；`acfunsdk.ws.AcLiveReader` 负责旧版文本格式化。

旧版兼容层：`AcWebSocket.run()` 运行期间周期发送 `Basic.KeepAlive` 保活，`reader` 收到旧版业务 dict/list（`Basic.Register`、`LiveCmd.*`、`LivePush.*` 等），`tasks`/`commands` 保留旧结构，`protos.client_config` 可用；`AcWebSocket`/`AcIM` 的兼容回调在独立线程执行（`AcIM.reader` 第三参为业务 dict）；`AcLiveRoom.reader` 会被调用（旧命令格式），默认把 `LivePush.*` 转发给 `output`；`ProtosMaker` 兼容旧构造 `ProtosMaker(acer, task_callback)` 与旧 Request 调用方式（`MessagePullOld_Request(..., minSeq=, maxSeq=)`、无参 `ZtLiveCsHeartbeat_Request()`、两参 `ZtLiveInteractive_CsCmd(cmd, payload)`、`MessageImage_Request(uid, image_data)`、`ZtLiveCsEnterRoom_Request(room)` 默认取 `room.tickets[0]`）。

> 说明：IM 的 6 个方法已用真实登录态验证（2026-12-30）。`Message.Send` 的真实响应为 `SendMessageResponse`（`clientSeqId`/`messageTimestamp`/`seqId`/`content` 等），`send_text`/`send_image` 返回该 dict；`pull_messages` 请使用会话的 `maxSeqId` 作为 `max_seq`。

底层能力可从 `acfunsdk.ws` 直接导入：`AcLiveRoom`、`AcLiveScreen`、`AcLiveDanmaku`、`AcLiveReader`、`AcIM`、`AcWebSocket`、`ProtosMaker`、`LiveEvent`、`IMEvent` 及 WS 异常。

---

### 5.22 保存与本地浏览

```python
acer = Acer(saver_path=r"D:/acfun-save")
video = acer.get("https://www.acfun.cn/v/ac4741185")
result = video.save_all()
acer.saver.serve(port=666, background=True)
```

- 未配置保存目录时 `save_all()` 抛 `RuntimeError`；部分分 P 失败抛 `SavePartialError`（`result.status == "partial"`）。
- 前端构建产物缺失时 `serve()` 抛 `WebAssetsError`；可先 `acer.saver.sync_web()`，或用 `SaverConfig(web_path=本地dist目录)`。
- 旧 `acsaver` 保存库用 `python -m acfunsdk.saver migrate <old_root> <new_root> [--dry-run]` 迁移；旧仓库本身不再改造。
- 数据契约见 `docs/saver-data-contract.md`。

## 6. 异步调用

### 6.1 Acer.get_async / AcFun.get_async

`Acer` 及页面对象本身是同步对象。`Acer.get_async()`（以及 `acer.acfun.get_async()`）通过 `asyncio.to_thread()` 在线程池中执行同步的 `get()`，不会阻塞事件循环，但底层仍是同步请求；返回的页面对象方法仍需同步调用。

```python
import asyncio
from acfunsdk import Acer

async def main():
    acer = Acer()
    try:
        video = await acer.get_async('https://www.acfun.cn/v/ac4741185')
        print(video.title)
        # 页面对象方法仍为同步调用；如需在异步代码中调用，可配合 asyncio.to_thread
        comments = await asyncio.to_thread(video.comment)
        print(comments)
    finally:
        acer.close()

asyncio.run(main())
```

### 6.2 AsyncAcer

`AsyncAcer` 基于 `httpx.AsyncClient`，适合真正的异步程序；支持 `async with`。

```python
import asyncio
from acfunsdk import AsyncAcer

async def main():
    async with AsyncAcer(timeout=15) as aa:
        # 内容页（视频/文章/合辑/番剧/动态）：由 AsyncClient 异步请求页面
        video = await aa.get('https://www.acfun.cn/v/ac4741185')
        print(video, video.title)
        # 按 ac 号获取视频
        video2 = await aa.video(4741185)
        # 获取评论对象（主对象已预填，不会重复请求页面）
        comment = await aa.comment(2, 4741185)      # rtype: 1/2/3/10
        print(comment, type(comment.main).__name__)
        # 获取弹幕对象（弹幕列表已分页取全量并预填）
        danmaku = await aa.danmaku(video2.video(0).vid, video2)
        print(len(danmaku.danmaku_data))
        # 其他页面与接口回退到同步实现（在线程池中执行，不阻塞事件循环）
        up = await aa.get('https://www.acfun.cn/u/39088')
        print(up)
        # 同步的 AcFun 工厂（与异步客户端共享 Cookie/did/tokens）
        print(aa.acfun.AcRank(cid=1, limit=5))
        # 也可显式关闭：await aa.close()

asyncio.run(main())
```

`AsyncAcer` 要点：

- 构造参数：`timeout=10`、`follow_redirects=True`、`proxy=None`、`trust_env=True`、`transport=None`、`sync_acer=None`，以及透传的 `**kwargs`（如 `header`）。
- **仅支持访客身份**：不接受 `loading` / `username` / `password` / `cookie_dir` / `auto_signin`；`is_logined` 始终为 `False`。首次调用 `get` / `video` / `comment` / `danmaku` 时惰性初始化（请求 app 页获取 `_did`，再取访客 token）。
- 真异步覆盖 `get`（仅视频/文章/合辑/番剧/动态内容页；这些页面若响应非 2xx 也会回退同步 `AcFun.get()`）、`video`、`comment`、`danmaku`；其余 URL 或页面回退到同步 `AcFun.get()`（`asyncio.to_thread`）。
- 返回的页面对象（`AcVideo`、`AcComment`、`AcDanmaku` 等）仍是同步对象；其后续方法如 `get_all_comments()`、`video()` 会同步发起请求，在异步代码中可配合 `asyncio.to_thread()`。
- `aa.acfun` 属性返回同步的 `AcFun` 工厂（内部用 `Acer._from_parts()` 复用当前 Cookie/did/tokens，不会重复初始化请求）。
- `get_async(url_str, title=None)` 是 `get()` 的别名，保留用于迁移；`close()` / `async with` 会同时关闭同步 facade 与异步 client。

---

## 7. 异常处理

异常定义在 `acfunsdk.exceptions`：

| 异常 | 继承自 | 含义 | 典型触发场景 |
| --- | --- | --- | --- |
| `AcExploded` | `ConnectionError` | 阿禅爆炸：网络请求失败/超时或 HTTP 状态异常 | `Acer._request()` 重试耗尽后抛出；带 `url`、`status_code` 属性；接口返回非 200 也会抛 |
| `NotInCar` | `PermissionError` | 没上车：尚未登录 | 未登录调用 `@need_login` 装饰的方法（如 `signin()`、`acoin()`、`throw_banana()`、`like_add()`、`history()`） |
| `ShuiNi` | `FileNotFoundError` | 水逆：内容不存在或已删除（404） | `@not_404` 装饰的方法在对象 `is_404=True` 时抛出；带 `resource_id` 属性 |
| `NiShuiA` | `PermissionError` | 你谁啊：非本人无权操作 | 已定义，当前 SDK 代码中未直接抛出 |
| `LuanJiangHua` | `ConnectionRefusedError` | 乱讲话：401 被服务器拒绝 | 已定义，当前 SDK 代码中未直接抛出 |
| `WabbyWabbo` | `ValueError` | 歪比巴卜：数据格式已变更或解析失败 | 页面内嵌 JSON 解析失败、接口 `result` 非预期、`tokens` 缺少字段、Cookie 格式错误等 |

```python
from acfunsdk import Acer
from acfunsdk.exceptions import AcExploded, NotInCar, ShuiNi, WabbyWabbo

try:
    with Acer(timeout=10, retries=1) as acer:
        video = acer.get('https://www.acfun.cn/v/ac4741185')
        if video is None:
            print('无法识别的链接')
        elif video.is_404:
            print('内容不存在或已删除')
        else:
            print(video.title)
            try:
                acer.acoin()                 # 需要登录（只读接口）
            except NotInCar as e:
                print('未登录:', e)
            try:
                print(video.video_list)      # 404 时会被 @not_404 拦截
            except ShuiNi as e:
                print('内容不可用:', e)
except AcExploded as e:
    print('网络或接口错误:', e, 'url=', e.url, 'status=', e.status_code)
except WabbyWabbo as e:
    print('解析失败，站点可能已改版:', e)
```

补充说明：

- 内容页（视频/文章/合辑/番剧/动态等）加载时若 HTTP 状态码非 2xx，不会抛异常，而是把 `is_404` 置为 `True` 并提前返回；此时 `title` 等属性返回 404 提示文案，`comment()`、`video()` 等动态绑定的方法尚未绑定（直接访问会 `AttributeError`）。
- `@not_404` 装饰的成员（如 `video_list`、`up_uid`、`up_name`、`up()`、`video()`、`recommends()`、`album.list()`、`bangumi.season()`、`AcDetail.comment()` 等）在 `is_404=True` 时抛 `ShuiNi`。
- 其他常见异常：参数非法抛 `ValueError`、索引越界抛 `IndexError`、`AcDownload`/`AcLiveUp` 等解析页面失败时可能抛 `AttributeError`/`KeyError`、`save_all()` 未配置保存目录抛 `RuntimeError`、`BananaMall.my_orders()` 抛 `PermissionError`。
- 未登录时访问账号模块属性（`acer.message` 等）得到的是 `None`，继续调用其方法会抛 `AttributeError`；请先判断 `acer.is_logined` 或属性是否为 `None`。

---

## 8. 常见问题与注意事项

### 8.1 常见问题

**Q：`Acer()` 一创建就发起网络请求，可以离线构造吗？**

`Acer()` 构造时会请求 app 页与 token 接口，因此必须联网。离线单元测试使用 `httpx.MockTransport` 与 `Acer._from_parts()`（内部接口）构造不发起请求的对象。

**Q：报 `httpx.InvalidURL: Invalid port: ':1]'` 怎么办？**

当系统环境变量 `NO_PROXY` 中包含带方括号的 IPv6 写法（如 `[::1]`）时，部分 httpx 版本（已验证 0.28.1）解析会失败。可显式传 `Acer(trust_env=False)`，或修正 `NO_PROXY` 环境变量。

**Q：为什么 `acer.message` / `acer.follow` / `acer.favourite` 等是 `None`？**

这些账号模块只在登录成功后初始化；访客模式下均为 `None`。请先 `login()` 或 `loading()`。

**Q：`login()` 返回 `False`？**

账号或密码错误，或站点要求验证码（可通过 `key`、`captcha` 传入）。登录失败不会写入 Cookie 文件。

**Q：`loading()` 报 `FileNotFoundError` 或 `WabbyWabbo`？**

确认 `cookie_dir`（默认当前工作目录）下存在 `<username>.cookies`，且文件内容未被破坏。Cookie 过期后需重新 `login()` 生成。

**Q：`part.m3u8_url()` 返回的是元组，不是字符串？**

`only_url=True`（默认）时返回 `(url, backup_url_list)`；需要完整信息时传 `only_url=False` 取字典，或 `url, _ = part.m3u8_url()`。

**Q：评论对象为什么没有 `.content`？**

评论正文请用 `comment.cdata('content')`；`ReplyMsg.content` 是消息对象上的字符串属性，两者不是同一个类。

**Q：为什么抛出 `WabbyWabbo`？**

页面内嵌 JSON（如 `videoInfo`、`__INITIAL_STATE__`、`__schema__`）或接口结构发生变化、缺少预期字段时会抛出；部分方法会返回 `None` 或记录 warning 而不抛异常。请先升级到最新版本，仍失败时携带 URL 与报错信息提交 issue。

**Q：为什么 `AcHelp` / `AcReport` / `AcAcademy` 不受 `Acer(proxy=...)` 影响？**

这些静态辅助类内部直接调用 `httpx.post(..., timeout=10)`，不经过 `Acer._request()`，因此不会继承 `Acer` 的代理、重试与请求头配置。

**Q：Windows 下打印含 emoji 的标题报 `UnicodeEncodeError`？**

在脚本开头加入 `import sys; sys.stdout.reconfigure(encoding='utf-8', errors='replace')`，或使用支持 UTF-8 的终端。

**Q：`acer.acfun.AcLab` 怎么调用？**

`AcFun` 上的 `AcLab` 是类属性而不是工厂方法，需要传入 acer：`AcLab(acer)`（`from acfunsdk.page.extra import AcLab`）。`AcHelp()`、`AcReport`、`AcAcademy` 同理按各自构造签名使用。

### 8.2 注意事项

- **非官方库**：接口与页面结构可能随时变化，请控制请求频率，避免对站点造成压力。
- **Cookie 安全**：`<username>.cookies` 仅做简单编码，并非加密；请勿提交到版本库或分享。仓库 `.gitignore` 已忽略 `*.cookies`。
- **写操作需谨慎**：签到、点赞、投蕉、收藏、关注、评论、发弹幕、删除、举报等都会改变账号状态；示例默认注释掉写操作，请确认后再使用，并遵守 AcFun 用户协议与法律法规。
- **重试只针对 GET**：`retries` 仅对 GET 生效；POST 不重试，避免重复提交写操作。
- **不支持创作类写操作**：未提供上传视频、发文章、发动态等接口，`post_article()` / `post_video()` 仅为占位。
- **保存依赖**：`acfunsdk.saver` 已内置，不再需要旧 `acsaver` 包；配置 `Acer(saver_path=...)` 后使用，未配置时页面对象的 `save_all()` 抛 `RuntimeError`。视频/直播需要外部 `ffmpeg`；`Pillow` 为可选 extra（当前非必需）。
- **`AsyncAcer` 仅访客**：需要登录态请使用同步 `Acer`。
- **`resource(6, rid)` 不可用**：评论请用 `AcComment(rtype, rid)`（`resource(6, rid)` 会抛 `ValueError` 并提示）。
