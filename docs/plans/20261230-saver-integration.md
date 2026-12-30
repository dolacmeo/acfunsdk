# acfunsdk Saver 集成计划（develop-saver）

- 状态：**计划 v7（v6 已实施并通过独立复审修复，待用户决定是否合并 main）**
- 分支：`develop-saver`（基于已本地合并的 `main` @ `bad26c3`；`main` 未打标签、未推送）
- 日期：2026-12-30
- 参考项目（只读，不再改造）：[dolaCmeo/acsaver](https://github.com/dolaCmeo/acsaver)
  - `main` @ `d917311`：旧 Python 包 `acsaver` 0.1.5（旧实现唯一参考版本）
  - `assets` @ `951b6e4`：旧静态资源分支（仅保留历史参考）
- 新前端项目：`dolaCmeo/acsaver-ui`（新建仓库，承载全部前端源码与 Release 产物）
- 版本策略：**暂不发版本**（不升版本号、不打标签、不推送、不发布 PyPI）
- 数据契约：**schema 1 已冻结**（见 §3.2；实施第一步落地为文档 + JSON Schema + fixture）

## 0. 已确认决策

| 项目 | 决定 |
| --- | --- |
| 网页端职责 | **只负责浏览**，不发起下载；下载/保存只通过 Python API 或 CLI |
| 前端形态 | **新建独立 npm 前端项目 `acsaver-ui`**（新仓库），放弃 Jinja2/服务端模板/服务端渲染 |
| 旧 acsaver 仓库 | **不进行任何改造、不发版**；`main`（旧 Python 包 0.1.5）与 `assets` 分支仅作只读参考/迁移输入 |
| 前端技术栈 | **Vite + Vue 3 + TypeScript**；Vue Router history 模式；纯静态 SPA |
| 播放器/弹幕 | HTML5 原生 `<video>` + 自绘弹幕层；不引入 DPlayer |
| 前端分发 | **新仓库 `acsaver-ui`** 的 GitHub Release `ui-v<version>` 为**规范源**（manifest + zip + sha256）；`dist` 分支仅可选镜像；旧 `acsaver` 的 `assets` 分支仅历史参考 |
| 数据契约 | 静态 JSON（`schema: 1`）+ 媒体；六种类型（video/bangumi/article/moment/live/member）全部定义；UBB 由 SDK 消毒后输出安全 HTML |
| 写入模型 | 原子写（临时文件 + `os.replace`）+ 进程/线程锁 + 按类型索引分片 + `rebuild-index`/`verify` |
| 旧保存库 | **不做运行时兼容**；只支持 acsaver 0.1.5 布局；独立 `migrate` 工具；默认复制，`--move` 成功后删除源；不支持就地迁移 |
| `save_all()` 未配置 saver | 抛 **`RuntimeError`**（不保留 `ImportError`） |
| 成员保存 | `AcUp.save_all()` 保存资料/头像/首屏投稿快照；前端不访问 AcFun API |
| 直播录制/弹幕 | 录制 = 管理线程 + ffmpeg 子进程（Windows 无控制台窗口）；弹幕 = 后台线程（`AcLiveDanmaku`）；返回 `LiveJob` 句柄 |
| 本地服务 | 只监听 `127.0.0.1`；只读 GET/HEAD；媒体走 `/media/` 独立命名空间；SPA fallback 仅 HTML 导航 |
| 依赖 | 不依赖 `jinja2`/`rich`/`click`；`Pillow` 为可选 extra `saver`；`filetype` 保持核心依赖；`ffmpeg`/`ffprobe` 为外部可选依赖 |
| 版本/发布 | 暂不发版本；不升版本号、不打标签、不推送 |

## 1. 意图与范围

1. **下载/保存逻辑迁入 acfunsdk**：`AcSaver`、各类型 Saver、m3u8+ffmpeg 下载、弹幕转换、评论/成员数据、资料库 JSON 索引、本地 HTTP 服务、CLI 等由 SDK 原生提供，不再依赖独立 `acsaver` Python 包。
2. **新建独立前端项目 `acsaver-ui`**：只包含 npm 前端工程与静态资源；由 SDK 同步/托管构建产物；不包含 Python 代码，不再使用 Jinja2 模板。旧 `dolaCmeo/acsaver` 仓库不修改、不发布。
3. **网页端只浏览**：不实现网页端下载/任务 API/进度接口；下载保存由 Python API/CLI 完成。
4. **数据与展示解耦**：SDK 负责抓取/下载/保存媒体与原始数据，并生成前端可直接读取的版本化 JSON；页面路由、播放器、弹幕、评论等展示全部由独立前端完成。
5. **旧库迁移**：旧 `acsaver` 保存库不要求新 SDK/新前端直接读取；提供独立转换工具把旧目录迁移为新布局/新 JSON。
6. **暂不发版本**：先在 `develop-saver` 完成开发与验证；发布/推送/打标签需用户另行确认。

## 2. 旧实现调查（acsaver 0.1.5，只读参考）

### 2.1 旧 Python 包能力清单

| 模块 | 现有能力 | 迁移处理 |
| --- | --- | --- |
| `saver.py`：`AcSaver`、`SaverLocal` | `get(url)` / `resource(rtype, rid)` / `get_saver(obj)`；创建保存目录；同步静态资源；生成入口页与 `CivetWeb.bat` | 保留 `AcSaver` 入口；删除入口页/Jinja/CivetWeb 逻辑；静态资源同步改为前端 `dist` 同步 |
| `utils/__init__.py`：`SaverBase` | 保存 raw JSON、封面/二维码、视频（m3u8+ffmpeg）、弹幕（json/DPlayer/ASS）、评论、成员、`update_js_data()` | 保留保存逻辑；删除 `_gen_html`/模板渲染；修复类级可变状态（`tasks = list()` 等）；补齐 `MemberSaver`（旧 `ac_saver_map` 有 `AcUp -> MemberSaver` 但无实现） |
| `video.py` / `bangumi.py` | 视频/番剧：raw、图片、逐 P/逐集视频、弹幕、评论、JS 索引 | 保留；视频/番剧下载依赖 ffmpeg/ffprobe |
| `article.py` / `moment.py` | 文章/动态：raw、图片、正文/UBB 转 HTML、评论、JS 索引 | 保留保存逻辑；UBB→HTML 改为 SDK 白名单消毒后输出安全 HTML（§3.2.6） |
| `live.py`：`LiveSaver` | 直播：raw/二维码、成员数据、直播场次 raw/封面、ffmpeg 录制、弹幕记录、`gen_datas()` 弹幕日志转 json/DPlayer/ASS | 保留能力；去掉 Windows `start cmd`；改用 `acfunsdk.ws.AcLiveDanmaku`；录制/记录改为管理线程 + 子进程/后台线程（§3.3、§3.4） |
| `utils/utils.py` | 下载器（httpx、m3u8+ffmpeg）、JSON/JS 写入、缩略图/雪碧图、`danmaku2ass`/`danmaku2dplayer`、UBB→HTML、成员数据/头像、`saver_template`、`live_recorder`、`live_danmaku_logger`、`live_danmaku_log_to_json`、`update_js_data`、`create_http_server_bat` | 迁移所需工具；删除 Jinja/模板与 CivetWeb；`rich`/`click` 改用标准库（logging/argparse）；`Pillow` 预留缩略图扩展（当前非必需）；`filetype` 已是核心依赖（`ws/_adapters.py` 在用），服务端 MIME 用 `mimetypes` + `filetype` 兜底，不删除 |
| `templates/` | 旧网页端入口页与详情页（Jinja2） | **废弃**，由独立 Vue 前端替代 |
| `__main__.py` | Click CLI：`download`、`live_recorder`、`live_danmaku` | 改为 `python -m acfunsdk.saver ...`，标准库 argparse |
| `assets` 分支 | 旧 CSS/JS/图片/表情、`assets.map`、`assets.zip` | 仅保留历史参考；旧仓库不再改造；新前端 `acsaver-ui` 自建静态资源（表情/图片按需迁移，另开任务） |

### 2.2 acfunsdk 当前接入点（实现时必须处理）

- `acfunsdk/base.py:23-28`：导入时用 `importlib.metadata` 检测 `acsaver>=0.1.3`；`Acer.__init__`（`base.py:98-101`）仅在 `acsaver_path` 是已存在目录时创建 `self.acsaver = AcSaver(...)`。
- `acfunsdk/base.py:103-136`：`Acer._from_parts()` 不经过 `__init__`，当前不创建 `acsaver`；`AsyncAcer`（`async_api.py:90-101`）通过它构造同步 Acer。
- `acfunsdk/page/utils.py:295-311`：`AcDetail.__init__` 中 `if hasattr(self.acer, 'acsaver'): self._saver = acer.acsaver.get_saver(self)`；`save_all()`（`444-448`）在 `_saver is None` 时抛 `ImportError`。
- `acfunsdk/page/live.py:161-163,256-260`：`AcLiveUp` 同上。
- `acfunsdk/page/member.py:20-39`：`AcUp` 当前没有 `_saver` 和 `save_all()`。
- 文档（README / docs/api.md / docs/guide.md / docs/development.md / docs/test-report.md）把 `acsaver` 描述为可选伴随包，并写 `save_all()` 抛 `ImportError`。
- WS 已集成（`acfunsdk.ws`），直播弹幕落盘直接使用 `acfunsdk.ws.AcLiveDanmaku`；其 `enter_room()` 当前阻塞在 `join()`（`ws/live.py:1153-1173`）。
- `pyproject.toml`：`filetype>=1.2` 已是核心依赖（`ws/_adapters.py` 使用）；`requires-python >=3.10`；CI 已有 3.10–3.14 矩阵；mypy `files` 未包含 `base.py`、`page/utils.py`、`page/live.py`、`page/member.py` 及未来 `acfunsdk/saver`。
- 本机环境：`.venv` 无 `acsaver`/`jinja2`/`Pillow`/`rich`/`click`，有 `filetype`/`packaging`；Python 3.10.11；ffmpeg 9.0.2 可用。
- **旧实现验证**：本机未安装旧 `acsaver` 包，当前环境无法访问 GitHub；旧实现细节以 `d917311` 为准。实施前把真实旧库样本固化到 `tests/fixtures/saver_legacy/`，迁移解析只按该 fixture 与 0.1.5 输出格式实现，不依赖网络。
- **旧仓库冻结**：`dolaCmeo/acsaver` 仓库的 `main` 与 `assets` 分支保持原状，不提交、不改造、不发版；新前端代码只进新仓库 `acsaver-ui`。

## 3. 目标架构

### 3.1 总体分层

```text
acfunsdk（Python 包，含 saver 子包）
├── 核心 HTTP / WS
└── acfunsdk.saver（懒加载）
    ├── AcSaver / SaverBase / 各类型 Saver
    ├── download：图片、m3u8+ffmpeg、弹幕转换、缩略图、评论、成员
    ├── library：原子写/锁/索引分片/详情 JSON/rebuild/verify
    ├── migrate：旧 acsaver 0.1.5 保存库 → 新布局/新 JSON
    ├── server：本地只读 HTTP 服务（前端静态文件 + 数据 + 媒体，Range 支持）
    └── cli：python -m acfunsdk.saver download/serve/migrate/record-live/log-danmaku/rebuild-index/verify/sync-web

<save_root>/
├── .saver.lock                     # 写锁；不通过 HTTP 提供
├── web/                            # 前端构建产物（index.html + assets/* + .version）
├── data/
│   ├── index.json                  # 根索引：schema/counts/shards
│   ├── index/<type>.json           # 分类型条目摘要
│   ├── <type>/<id>.json            # 详情
│   ├── <type>/<id>.comments.json   # 可选评论
│   └── <type>/<id>.<part>.danmaku.json  # 可选弹幕
├── video/<id>/...                  # 媒体、封面、raw、场景图
├── article/ moment/ bangumi/ live/ member/

acsaver-ui 仓库（新建，独立 npm 前端项目，纯静态构建）
├── main：package.json / vite.config / src/ ...（前端源码）
├── Release ui-v<version>：manifest.json + zip + sha256（规范源）
└── dist 分支：可选镜像（非 SDK 默认源）

旧 dolaCmeo/acsaver 仓库（保持原状，不再改造/发布）
├── main @ d917311：旧 Python 包 0.1.5（只读参考）
└── assets @ 951b6e4：旧静态资源分支（只读参考）

浏览器 → http://127.0.0.1:<port>/ → web/ 前端 → fetch /data/*.json + /media/<path>
```

### 3.2 数据契约（schema 1，冻结）

> 实现第一步：把本节落成 `docs/saver-data-contract.md` + `docs/saver-contract/schemas/*.schema.json` + `tests/fixtures/saver_contract/` 下的六类型 fixture；`jsonschema` 仅加入 dev 依赖。acsaver 前端仓库 `contract/` 下 vendor 同一份 fixture，CI 跑契约校验。本节字段名/语义变化必须先改本节并升 `schema`。

**通用规则**

- JSON 为 UTF-8、`ensure_ascii=False`；时间戳为 Unix 秒（整数），时长为毫秒（整数）；ID 一律字符串。
- 所有路径相对 `<save_root>`，使用 POSIX `/`，无前导 `/`、无 `..`、无盘符/UNC；前端按路径段做 URL 编码。
- 所有媒体文件必须带真实扩展名；旧库 `cover._`、`member/39088_avatar` 等在迁移/保存时按内容探测重命名（`cover.jpg`、`avatar.jpg` 等）。
- JSON 通过 `/data/<path>` 访问；媒体通过 `/media/<path>` 访问（`<path>` 即契约中的相对路径）。
- 可空字段写 `null`；数组不省略（空数组）；未知字段前端必须忽略（schema 1 内只允许新增可选字段）。
- `schema` 不匹配时前端必须显示明确错误（要求升级前端或 SDK），不得猜测渲染。
- 状态字段 `status`: `"ok" | "partial"`；失败原因写 `error: string | null`。
- `html` 字段是 SDK 按白名单消毒后的 HTML（见 §3.2.6），前端可直接渲染；`text` 为纯文本兜底。

#### 3.2.1 索引

`<save_root>/data/index.json`：
```json
{
  "schema": 1,
  "updated_at": 1790000000,
  "counts": { "video": 1, "bangumi": 0, "article": 0, "moment": 0, "live": 0, "member": 0 },
  "shards": {
    "video": "data/index/video.json",
    "bangumi": "data/index/bangumi.json",
    "article": "data/index/article.json",
    "moment": "data/index/moment.json",
    "live": "data/index/live.json",
    "member": "data/index/member.json"
  }
}
```

`<save_root>/data/index/<type>.json`：
```json
{
  "schema": 1,
  "type": "video",
  "updated_at": 1790000000,
  "items": [
    {
      "type": "video",
      "id": "4741185",
      "title": "...",
      "up": { "uid": 39088, "name": "..." },
      "cover": "video/4741185/cover.jpg",
      "saved_at": 1790000000,
      "status": "ok",
      "detail": "data/video/4741185.json",
      "summary": { "parts": 1, "comments": 46, "danmaku": 1200 }
    }
  ]
}
```
- `items` 按 `saved_at` 降序；`counts` 与各分片 `items` 长度一致；六个分片文件始终存在（空类型 `items: []`）。
- `summary` 的键按类型可选；未知/不适用的键不写或写 0。

#### 3.2.2 详情 JSON（公共字段 + 分类型）

公共字段（所有类型都有）：
```json
{
  "schema": 1,
  "type": "video",
  "id": "4741185",
  "saved_at": 1790000000,
  "title": "...",
  "url": "https://www.acfun.cn/v/ac4741185",
  "status": "ok",
  "raw": "video/4741185/data/raw.json",
  "comments": "data/video/4741185.comments.json"
}
```
- `raw` 原始接口/页面 JSON 的相对路径，可为 `null`；`comments` 评论文件路径，可为 `null`。

video（bangumi 结构相同，仅 `type` 与 `parts[].id` 语义不同）：
```json
{
  "schema": 1, "type": "video", "id": "4741185",
  "saved_at": 1790000000, "title": "...", "url": "...",
  "status": "ok",
  "raw": "video/4741185/data/raw.json",
  "comments": "data/video/4741185.comments.json",
  "up": { "uid": 39088, "name": "..." },
  "cover": "video/4741185/cover.jpg",
  "members": { "39088": { "name": "...", "avatar": "member/39088/avatar.jpg" } },
  "meta": {
    "description": "...", "tags": ["..."], "publish_time": 1780000000,
    "duration_ms": 123000, "view_count": 1, "like_count": 2, "comment_count": 46
  },
  "parts": [
    {
      "index": 0, "id": "4741185", "title": "P1", "duration_ms": 123000,
      "status": "ok", "error": null,
      "video": {
        "path": "video/4741185/4741185_1080p.mp4",
        "mime": "video/mp4", "size": 123456,
        "quality": "1080P", "width": 1920, "height": 1080
      },
      "danmaku": "data/video/4741185.0.danmaku.json",
      "scenes": {
        "sprite": "video/4741185/4741185.scenes.jpg",
        "vtt": "video/4741185/4741185.scenes.vtt",
        "interval_ms": 10000
      }
    }
  ]
}
```
- `parts[].video`、`danmaku`、`scenes` 均可为 `null`；`parts[].status="failed"` 时 `error` 必填。
- `bangumi` 的 `parts[].id` 为剧集 id，`meta` 可包含 `bangumi_id`、`episode_title` 等可选字段；其余结构一致。

article / moment：
```json
{
  "schema": 1, "type": "article", "id": "37416587",
  "saved_at": 1790000000, "title": "...", "url": "...",
  "status": "ok",
  "raw": "article/37416587/data/raw.json",
  "comments": "data/article/37416587.comments.json",
  "up": { "uid": 39088, "name": "..." },
  "meta": { "publish_time": 1780000000, "tags": ["..."], "view_count": 1 },
  "content": { "format": "html", "html": "<p>...</p>", "text": "..." },
  "images": ["article/37416587/img_0.jpg"]
}
```

live：
```json
{
  "schema": 1, "type": "live", "id": "12345",
  "saved_at": 1790000000, "title": "...", "url": "...",
  "status": "ok",
  "raw": "live/12345/data/raw.json",
  "comments": null,
  "live": {
    "uid": 12345, "name": "...", "avatar": "member/12345/avatar.jpg",
    "sessions": [
      {
        "id": "12345_1790000000", "title": "...",
        "start_time": 1790000000, "end_time": 1790003600,
        "status": "ok", "error": null,
        "recording": { "path": "live/12345/12345_1790000000.mp4", "mime": "video/mp4", "size": 123456 },
        "danmaku": "data/live/12345.12345_1790000000.danmaku.json"
      }
    ]
  }
}
```
- `id` 为直播间/主播 uid（沿用旧 `AcLiveUp` 保存键）；`recording`、`danmaku` 可为 `null`；录制失败时 `status="failed"` 且写 `error`。

member：
```json
{
  "schema": 1, "type": "member", "id": "39088",
  "saved_at": 1790000000, "title": "...", "url": "...",
  "status": "ok",
  "raw": "member/39088/data/raw.json",
  "comments": null,
  "member": {
    "uid": 39088, "name": "...", "avatar": "member/39088/avatar.jpg",
    "signature": "...", "profile": { "video_count": 1, "article_count": 0 }
  },
  "contributions": {
    "video": [ { "id": "4741185", "title": "...", "cover": "video/4741185/cover.jpg", "url": "..." } ],
    "article": [], "album": [], "complete": false
  }
}
```
- `contributions` 是保存时的首屏快照（`complete=false` 表示未翻页）；前端不访问 AcFun API。

#### 3.2.3 评论文件

```json
{
  "schema": 1, "type": "video", "id": "4741185", "total": 46,
  "hot": [ { "id": "1", "parent_id": null, "user": { "uid": 1, "name": "...", "avatar": "member/1/avatar.jpg" }, "content": "原文", "html": "<p>安全 HTML</p>", "time": 1790000000, "like_count": 0, "reply_count": 3 } ],
  "root": [],
  "sub": { "1": [] }
}
```
- `sub` 的键是父评论 id；`total` 为接口返回总数，`hot`/`root`/`sub` 是已保存内容。

#### 3.2.4 弹幕文件

```json
{
  "schema": 1, "type": "video", "id": "4741185", "part": 0,
  "items": [
    { "time_ms": 1234, "mode": 1, "color": 16777215, "size": 25, "text": "..." }
  ]
}
```
- `mode` 沿用 AcFun 弹幕数值（1 滚动、4 底部、5 顶部、6 逆向、7 高级）；`color` 为 24 位 RGB 整数；`part` 为分 P/剧集序号（从 0 开始）；live 弹幕用 `session_id` 字符串放在 `part` 字段。
- 旧 DPlayer/ASS 转换在 SDK 内完成，前端只读本格式。

#### 3.2.5 场景图

```json
{ "sprite": "video/4741185/4741185.scenes.jpg", "vtt": "video/4741185/4741185.scenes.vtt", "interval_ms": 10000 }
```
- 无场景图或下载失败时为 `null`；场景雪碧图直接下载保存，不依赖 Pillow。

#### 3.2.6 HTML 消毒

- SDK 用白名单把 UBB/HTML 转为安全 HTML：允许 `p, br, a[href], img[src,alt], strong, em, b, i, u, s, blockquote, code, pre, ul, ol, li, h1-h6, span, table, thead, tbody, tr, td, th, hr`；禁止 `script, style, iframe, object, embed, form, input` 与所有 `on*` 属性、`javascript:`/`data:` URL。
- 图片必须先下载到本地媒体目录，`img src` 改写为 `/media/<相对路径>`；远程 URL 移除。`a[href]` 仅允许 `http/https`。
- 前端使用 `v-html` 只渲染 `html` 字段，并设置 CSP（见 §3.6）；不得渲染未消毒的 `content` 原文。
- 消毒器单测覆盖 `<script>`、`onerror`、`javascript:`、`data:`、远程图片、样式表达式。

#### 3.2.7 契约资产

- `docs/saver-data-contract.md`：本节落地版（字段表 + 示例 + 兼容策略）。
- `docs/saver-contract/schemas/*.schema.json`：index/shard/detail/comments/danmaku/scenes 的 JSON Schema。
- `tests/fixtures/saver_contract/`：六类型完整 fixture（含 `partial`/失败/空字段）与合法/非法样例。
- 新前端仓库 `acsaver-ui` 的 `contract/` vendor 同一份 fixture；前端 CI 与 SDK CI 都跑 `jsonschema` 校验；schema 变更需两边同步。

### 3.3 acfunsdk.saver 模块

```text
acfunsdk/saver/
  __init__.py      # AcSaver、SaverConfig、SaveResult、错误类等公开导出
  __main__.py      # python -m acfunsdk.saver → cli.main()
  core.py          # AcSaver、SaverLocal、SaverConfig、ServeHandle、LiveJob
  errors.py        # SaverError / SaverConfigError / FfmpegNotFoundError / DownloadError / SavePartialError / WebAssetsError
  base.py          # SaverBase（raw/图片/视频/弹幕/评论/成员/数据索引）
  video.py / bangumi.py / article.py / moment.py / live.py / member.py
  download.py      # downloader、m3u8+ffmpeg、ffmpeg 检测、缩略图/雪碧图、danmaku 转换
  sanitize.py      # UBB→HTML 与白名单消毒
  library.py       # 原子写、锁、index/shard/详情、rebuild-index/verify
  migrate.py       # 旧 acsaver 0.1.5 保存库转换
  server.py        # 本地只读 HTTP 服务（SPA fallback + Range + 安全）
  webdist.py       # sync_web、manifest/zip 校验、web_path 解析
  live_jobs.py     # LiveJob：ffmpeg 子进程 + 弹幕线程的启停/清理
  cli.py           # argparse 子命令
```

- **懒加载**：`import acfunsdk` 不导入 `acfunsdk.saver`、`acfunsdk.ws`；`Acer(saver_path=...)` 构造也不导入 saver；首次访问 `acer.saver`（或 `save_all()`）时才导入并实例化 `AcSaver`。`Acer.acsaver` 返回同一对象或 `None`。
- **依赖**：不依赖 `jinja2`/`rich`/`click`；`Pillow` 通过 `[project.optional-dependencies] saver = ["Pillow>=10"]` 提供（预留缩略图扩展，当前非必需）；`filetype` 保持核心依赖（MIME 兜底，`ws/_adapters.py` 已在用）；`ffmpeg`/`ffprobe` 为外部可选依赖，缺失时视频/录制抛出 `FfmpegNotFoundError`。`jsonschema` 仅加入 dev 依赖。
- 不再有 `_gen_html`/`saver_template`/入口页生成；`SaverBase` 只负责数据与媒体。
- `acfunsdk/saver` 内的 `live.py` 需要 WS 时在方法内懒导入 `acfunsdk.ws`（与现有 `watch()` 模式一致），避免 `import acfunsdk.saver` 就加载 protobuf/websocket-client。

### 3.4 公开 API 与接入改造

```python
acer = Acer(saver_path=r'D:/acfun-save')      # 新参数；acsaver_path 保留兼容别名
saver = acer.saver                            # 首次访问：建目录、校验旧布局、懒加载并实例化
job = saver.get('https://www.acfun.cn/a/ac37416587')
result = job.save_all()                       # SaveResult
handle = saver.serve(port=666, background=True)  # ServeHandle；只绑定 127.0.0.1
print(handle.url)                             # 例如 http://127.0.0.1:666/
handle.shutdown()
acer.close()                                  # 关闭 httpx + saver（serve/live jobs）
```

- **路径配置**：`Acer(..., saver_path=...)`；`acsaver_path` 兼容别名。两者都传且解析后不同 → `ValueError`；接受 `str | os.PathLike`；在首次访问 `acer.saver` 时 `os.makedirs(root, exist_ok=True)`，并检测旧布局（存在 `data.js` / `data/*.js` / 旧 HTML 且无 `data/index.json` → 抛 `RuntimeError`，提示先 `migrate`，不写任何文件）。`Acer.__init__` 本身不做文件 I/O、不导入 saver。
- **`Acer._from_parts()`**：`saver` 是读取 `self.config` 的懒属性，`_from_parts` 自然生效；`AsyncAcer` 传入的 `config` 含 `saver_path`/`acsaver_path`，因此 `AsyncAcer(saver_path=...)` 的页面对象同样可 `save_all()`。加测试覆盖。
- **`Acer.close()`**：若已实例化 saver，调用 `saver.close()`（停止由本 saver 启动的 serve 线程与 LiveJob），再关闭 httpx。
- **`AcSaver`**：保留 `get(url)`、`resource(rtype, rid)`、`get_saver(obj)`、各类型 Saver 工厂；补齐 `MemberSaver`；新增 `serve(port=666, *, background=False)`、`shutdown()`、`close()`、`sync_web()`、`rebuild_index()`、`verify()`。`close()` 停止由本 saver 启动的 serve 线程与 LiveJob；`get()`/`resource()` 返回带 `save_all()` 的 Saver 对象；不支持的类型抛 `SaverError`。
- **`get_saver(obj)` 映射**：`AcVideo/AcBangumi/AcArticle/AcMoment` → 对应 Saver；`AcLiveUp` → `LiveSaver`；`AcUp` → `MemberSaver`；`AcAlbum`/`AcDoodle` 等未支持类型返回 `None`（不抛错）。
- **接入点修复**：
  - `AcDetail.__init__` 不再解析 saver（删除 `_saver` 字段与 `hasattr` 检查）；`save_all()` 内按 `self.acer.saver` 实时解析；`is_404` 时抛 `SaverError`。
  - `AcLiveUp.save_all()` 同样改为调用时解析。
  - `AcUp` 新增 `save_all(include_contributions=True)`。
  - `acer.acsaver` 是始终存在的只读属性（未配置返回 `None`）；所有内部 `hasattr(acer, 'acsaver')` 必须改为 `acer.saver is not None`。
- **`SaverConfig`**（dataclass，可传 `Acer(..., saver_config=...)` 为 `SaverConfig` 或 dict）：`quality: str | None = None`（默认最高可用；指定清晰度不可用时降级并记录 warning）、`ffmpeg: str | None = None`（默认 PATH 探测）、`web_path: str | None = None`、`web_manifest_url: str | None = None`（None 用 `webdist.DEFAULT_WEB_MANIFEST_URL`）、`web_manifest_sha256: str | None = None`（None 且用默认 URL 时用内置 pin；自定义 URL 未给 sha256 时记录 warning）、`include_video=True`、`include_comments=True`、`include_comment_avatars=False`（默认不保存评论用户头像；传 True 或 `download --comment-avatars` 才把评论用户头像下载为 80×80 缩略图到 `member/<uid>/avatar.*` 并写入 `user.avatar`）、`include_danmaku=True`、`include_scenes=True`、`timeout=30`、`retries=2`。
- **`SaveResult`**（dataclass）：`type`、`id`、`detail`（相对路径）、`ok: bool`、`status: "ok" | "partial"`、`parts: list[{"index", "status", "error"}]`、`warnings: list[str]`。`save_all(force=False)` 默认跳过详情中已 `status="ok"` 且文件存在的分 P，`force=True` 重下；存在失败分 P 时写入 `partial` 详情与索引并抛 `SavePartialError`（携带 `.result`）。
- **异常层级**：`SaverError(Exception)`；`SaverConfigError`、`FfmpegNotFoundError`、`DownloadError`、`SavePartialError`、`WebAssetsError` 均继承 `SaverError`；未配置 saver 按已确认决定抛 `RuntimeError("未配置保存目录：请在 Acer(saver_path=...) 中设置 saver_path 后重试")`。
- **`ServeHandle`**：`url`、`host`（固定 `127.0.0.1`）、`port`、`shutdown()`、`wait()`；`serve(background=False)` 阻塞到 Ctrl+C，`background=True` 用 daemon 线程并立即返回；重复 `serve()` 返回现有句柄；`shutdown()` 可重入。
- **CLI**（`python -m acfunsdk.saver ...`，argparse；`--json` 输出机器可读结果到 stdout，日志到 stderr；退出码 0 成功 / 1 运行错误或部分失败 / 2 用法或冲突）：
  - `download <url> --root <dir> [--quality Q] [--cookie-dir DIR] [--loading USER] [--proxy URL] [--timeout S] [--no-video] [--no-comments] [--no-danmaku] [--no-scenes] [--force] [--json]`
  - `serve <root> [--port 666] [--web-path DIR] [--sync-web]`
  - `migrate <old_root> <new_root> [--move] [--dry-run] [--report FILE] [--force] [--json]`
  - `record-live <uid> --root <dir> [--quality Q] [--no-danmaku] [--duration S] [--cookie-dir DIR] [--loading USER] [--proxy URL] [--json]`
  - `log-danmaku <log> --root <dir> --type live --id <uid> [--session-id ID] [--json]`
  - `rebuild-index <root>`、`verify <root> [--json]`、`sync-web <root> [--manifest-url URL] [--manifest-sha256 HEX]`
  - `serve` 不实例化 Acer、不联网；只有 `--sync-web` 才调用 `sync_web()`。

### 3.5 acsaver-ui：独立 npm 前端项目（新建仓库）

- **仓库**：新建 `dolaCmeo/acsaver-ui`（待创建）；旧 `dolaCmeo/acsaver` 仓库**不修改、不发布**，只作旧实现/迁移参考。
- **技术栈**：Vite + Vue 3 + TypeScript；Vue Router history 模式；纯静态 SPA，无服务端渲染。
- **仓库布局**：`main` = 前端源码（npm 工程）；Release `ui-v<version>` = 规范产物（`manifest.json` + `ui-v<version>.zip` + 可选单文件）；`dist` 分支仅可选镜像；旧 `acsaver` 的 `assets` 分支只历史参考。
- **路由**：`/` 资料库首页（读 `data/index.json` 与按需加载 `data/index/<type>.json`，支持类型筛选、标题/UP 搜索、最近保存排序）；`/video/:id`、`/bangumi/:id`、`/article/:id`、`/moment/:id`、`/live/:id`、`/member/:id`。
- **功能**：
  - 视频/番剧详情：分 P/分集、原生 `<video>` 播放、自绘弹幕层（读 danmaku JSON，支持开关/列表/透明度）、评论树、UP 信息、场景图（有则显示）。
  - 文章/动态：渲染 SDK 消毒后的 `content.html`、本地图片、评论。
  - 直播：场次列表、录制回放（mp4）、弹幕日志（danmaku JSON）。
  - 成员页：资料/头像/首屏投稿快照（只读保存的数据，不访问 AcFun API）。
- **数据访问**：只读 `data/*.json` 与 `/media/*`；不发起下载、不写文件、不需要 token；遇到 `schema` 不匹配显示明确错误页。
- **安全**：只用 `v-html` 渲染契约中的 `html` 字段；禁止远程图片/脚本；前端代码不拼接未消毒 HTML。
- **分发 manifest**（`ui-v<version>/manifest.json`）：
```json
{
  "name": "acsaver-ui",
  "version": "1.0.0",
  "schema": 1,
  "entry": "index.html",
  "created_at": 1790000000,
  "files": [ { "path": "index.html", "sha256": "...", "size": 1234 } ],
  "archive": { "url": "https://github.com/dolaCmeo/acsaver-ui/releases/download/ui-v1.0.0/ui-v1.0.0.zip", "sha256": "...", "size": 1234567 }
}
```
- **构建**：在新仓库 `acsaver-ui` 中 `npm run build` → `dist/`（`index.html` + 带 hash 的 `assets/*`）；CI 生成 manifest + zip；发布 `ui-v<version>` Release。`dist` 分支若保留，只由 CI 镜像同一产物，不作为 SDK 默认源。
- **契约测试**：前端仓库 `contract/` vendor `tests/fixtures/saver_contract/` 的 fixture 与 schema；构建/单测校验示例数据，确保只依赖契约字段。
- **联调**：本地服务 + `web_path` 指向 `dist/`；旧静态资源（表情/图片）按需迁移到前端资源或由 SDK 下载到媒体目录。

### 3.6 本地 HTTP 服务（只读浏览）

- 标准库 `ThreadingHTTPServer` + 自定义 Handler，替代 CivetWeb。
- **绑定与端口**：固定绑定 `127.0.0.1`（不提供 `host` 参数；需要局域网访问不在本计划范围）。`port=666` 默认；被占用时自动选临时端口并在 `ServeHandle.url` 返回实际地址（CLI 打印）。`port=0` 测试用。
- **路由**：

  | 请求 | 映射 |
  | --- | --- |
  | `GET /`、`GET /assets/*` | `<web>/index.html`、`<web>/assets/*`（`web_path` 或 `<root>/web`） |
  | `GET /data/*` | `<root>/data/*`（只允许 `index.json`、`index/<type>.json`、`<type>/<id>.json`、`*.comments.json`、`*.danmaku.json`） |
  | `GET /media/<relpath>` | `<root>/<relpath>`，仅允许 `video/ article/ moment/ bangumi/ live/ member/` 下的普通文件 |
  | 其他 HTML 导航请求 | 回退 `<web>/index.html`（SPA fallback） |

- **SPA fallback 规则**：仅 `GET` 且 `Accept` 含 `text/html`、路径不以 `/data/`、`/media/`、`/assets/` 开头、且不是已存在的静态文件时回退；缺失的 `/data/*`、`/assets/*` 必须 404（不能返回 HTML）；`/media/` 目录、缺失文件、目录穿越一律 404/403；禁止目录列表和目录重定向。
- **安全**：
  - 只允许 `GET`/`HEAD`，其他方法 405；不提供任何写/下载/任务 API。
  - 路径先 `unquote` 一次，再 `Path.resolve()`；拒绝 `..`、`%2e%2e`、`%2f`、`%5c`、反斜杠、盘符、UNC、NUL、隐藏文件（`.` 开头）、`.part`/`.tmp`；解析后必须仍位于允许根内（防符号链接逃逸）。
  - 校验 `Host` 头为 `127.0.0.1[:port]` 或 `localhost[:port]`，否则 403（防 DNS rebinding）；不发送 CORS 头。
  - 响应头：`X-Content-Type-Options: nosniff`、`Referrer-Policy: no-referrer`；HTML 加 CSP：`default-src 'self'; img-src 'self' data: https://imgs.aixifan.com https://tx-free-imgs.acfun.cn https://tx-free-imgs2.acfun.cn https://ali-imgs.acfun.cn https://thirdqq.qlogo.cn; media-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self'; connect-src 'self'; object-src 'none'; base-uri 'self'`（头像 CDN 域名用于评论头像本地缺失时的在线兜底，离线自动回退默认头像）。
- **Range**：支持单段 `bytes=start-end`、`bytes=start-`、`bytes=-suffix`；`200`/`206`/`416`、`Content-Range`、`Content-Length`、`Accept-Ranges: bytes`、`HEAD`、`If-Range`（ETag/Last-Modified 不匹配则回 200 全量）；多段 Range 忽略并回 200 全量（文档注明）；按 64 KiB 分块流式输出，连接断开即停。
- **MIME 与缓存**：`mimetypes.guess_type` 优先，扩展名缺失/未知时用 `filetype.guess_mime` 兜底；JSON 为 `application/json; charset=utf-8`；`index.html`/`index*.json`/详情 JSON `Cache-Control: no-cache` + ETag（mtime+size，支持 `If-None-Match` 304）；带 hash 的 `assets/*` `public, max-age=31536000, immutable`；媒体 `private, max-age=3600` + ETag/Last-Modified。
- **生命周期**：`serve()` 只要求 web 目录存在（`web_path` 优先于 `<root>/web`）；缺失时抛 `WebAssetsError`，提示先 `sync_web()` 或配置 `web_path`；不自动联网。`shutdown()` 关闭 server 与线程；`Acer.close()` 级联关闭。服务读取与保存并发安全依赖 §3.9 的原子写，不需要读锁。

### 3.7 旧保存库转换工具（不做运行时兼容）

- 只支持 **acsaver 0.1.5（d917311）布局**；其他版本/未知标记在报告中列出并跳过，不猜测。
- 命令：`python -m acfunsdk.saver migrate <old_root> <new_root> [--move] [--dry-run] [--report FILE] [--force] [--json]`。
- **解析**：不 `eval`/`exec`；按 0.1.5 的 `data.js`/`data/*.js`（`AcSaver`/`LOADED.*`）格式提取对象字面量（平衡括号扫描 + 严格 JSON 解析，容忍已知的尾逗号/注释形式）；解析失败或索引缺失时回退扫描六类目录 + 各内容 `data/*.json` 原始数据，并在报告中标注 `index_fallback`。旧 HTML 忽略。
- **转换**：为每项生成 `data/<type>/<id>.json` 及索引分片；复制媒体/图片/弹幕/评论/成员文件；按内容探测把 `cover._` 等无扩展名文件重命名为带真实扩展名的文件（`filetype`）；生成 `comments.json`/`danmaku.json` 契约文件；生成 `data/index.json` + `data/index/<type>.json`。
- **冲突/幂等**：目标文件已存在且 sha256 相同 → 跳过；sha256 不同 → 不覆盖，记入冲突报告（`--force` 才覆盖）；重复执行幂等。`--move` 仅在整次迁移成功后删除源文件；中途失败保留源（已复制的目标文件按上述规则可重跑跳过）。
- **`--dry-run`**：只读扫描并输出报告，不创建目录、不写锁/临时文件、不修改任何文件。
- **路径约束**：`new_root` 不能等于或位于 `old_root` 内（禁止就地迁移）；`new_root` 不存在时创建；已存在非空目录按文件级冲突处理，不删除无关文件。
- **报告**：人类可读摘要 + `--json`/`--report` 机器可读（`migrated`/`skipped`/`missing`/`conflicts`/`unknown`/`warnings`）；退出码 0 无错误、1 有缺失/解析错误、2 有冲突。迁移完成后在 `new_root/.saver-migrated` 写版本/时间（不通过 HTTP 提供）。
- 迁移工具不参与日常保存流程；迁移完成后新前端即可浏览。

### 3.8 `save_all()` 未配置 saver 时的异常（已确认）

- 旧实现抛 `ImportError("Depend on acsaver>=0.1.3...")`。
- **新实现抛 `RuntimeError`**：

```python
raise RuntimeError("未配置保存目录：请在 Acer(saver_path=...) 中设置 saver_path 后重试")
```

- 原因：集成后不存在缺包导入；`ImportError` 会误导安装已不存在的 `acsaver` 包；这是配置/状态错误，`acer.saver is None` 可直接判断。
- 不自动写当前目录；`acsaver_path` 旧配置写法仍兼容，仅异常类型变化；文档/迁移说明标注。`AcDetail`、`AcLiveUp`、`AcUp` 三个入口都要测试该行为。

### 3.9 写入模型、原子性与并发

- **锁**：每个 `<save_root>` 一个写锁（`<root>/.saver.lock`，`threading.RLock` + 跨进程 advisory lock：Windows `msvcrt.locking` / POSIX `fcntl.flock`；获取超时 30s 抛 `SaverError`）。所有写操作（save、migrate 目标、rebuild-index、sync_web 对 `web/` 的替换）都在锁内。锁文件不通过 HTTP 提供，不随数据迁移。
- **原子写**：JSON 与索引写同目录临时文件（`*.tmp.<pid>.<rand>`）→ `flush` + `fsync` → `os.replace`；媒体下载写 `*.part`，完成后 `os.replace` 为正式文件；失败清理 `.part`（v1 不做断点续传，重跑重新下载）。读取方（服务）永远看不到半写 JSON。
- **索引更新顺序**：锁内写详情 → 更新 `data/index/<type>.json`（读-改-写）→ 更新 `data/index.json`（counts/updated_at）→ 释放。任一步崩溃，`rebuild-index` 可从 `data/<type>/*.json` 重建索引；`verify` 检查 JSON 可解析、schema、counts 与分片一致、引用文件存在与大小。
- **部分失败**：单个分 P 失败不丢整个条目：详情/索引保留 `status="partial"` 与 `parts[].error`，`save_all()` 最后抛 `SavePartialError`（含 `result`）；无 ffmpeg 且需要下载视频时在写任何文件前抛 `FfmpegNotFoundError`（文章/动态不受影响）。
- **规模目标**：v1 面向 5,000 条内容、100,000 条评论；索引按类型分片，评论/弹幕独立文件按需加载；`index.json` 只含 counts/shards。测试至少用 1,000 条合成条目验证索引构建/加载与分片更新。
- **幂等/覆盖**：默认跳过详情中 `status="ok"` 且文件存在的分 P；`force=True` 覆盖重下；重新保存同一条目保留既有成功分 P（除非 `force`）。同一进程/跨进程并发保存同一或不同条目由锁串行化，索引不丢更新。

## 4. 分阶段实施计划

### Phase 0：计划确认（已完成）

- 本计划 v6 已确认；技术栈/新前端仓库（`acsaver-ui`）/数据契约/写入模型/旧库迁移/异常/直播后台化/本地服务/分发/暂不发版本均已定。

### Phase 1：契约落地 + 保存核心迁入 acfunsdk

1. **契约门槛（先做，阻塞后续编码）**：落地 `docs/saver-data-contract.md`、`docs/saver-contract/schemas/*.schema.json`、`tests/fixtures/saver_contract/` 六类型 fixture；加入 dev 依赖 `jsonschema` 与契约测试。
2. 新建 `acfunsdk/saver/`：`errors.py`、`core.py`、`base.py`、各类型 Saver、`download.py`、`sanitize.py`、`library.py`、`live_jobs.py`、`__main__.py`；迁移旧逻辑，补齐 `MemberSaver`；修复类级可变状态；去掉 Windows `start cmd`；弹幕日志改用 `acfunsdk.ws.AcLiveDanmaku`。
3. 写入模型：锁、原子写、索引分片、`rebuild-index`/`verify`、部分失败语义、`SaveResult`。
4. 改造 `base.py`：移除 `acsaver` 包检测；`saver_path`/`acsaver_path`、`acer.saver`/`acer.acsaver` 懒属性；`Acer._from_parts`/`AsyncAcer` 支持；`Acer.close()` 级联；旧布局检测；`RuntimeError` 语义；`import acfunsdk` 不加载 saver。
5. 改造 `page/utils.py`、`page/live.py`、`page/member.py` 的 `save_all()` 解析与 `AcUp.save_all()`；`get_saver` 不支持类型返回 `None`。
6. 实现 `migrate`（0.1.5 fixture、`--dry-run`/`--move`/冲突/报告）与 CLI `download`/`record-live`/`log-danmaku`/`migrate`/`rebuild-index`/`verify`。
7. 测试：契约校验、离线 fake acer/obj + tmp_path、保存布局、raw/图片/视频/弹幕/评论/成员、部分失败、并发写/崩溃恢复、迁移、懒加载、无 saver 异常、`hasattr` 陷阱、XSS fixture。
8. 验收：真实账号轻量保存（文章/动态）生成符合契约的 JSON；旧库样本可迁移；无 ffmpeg 时文章/动态可用、视频在写入前报 `FfmpegNotFoundError`；`import acfunsdk` 不加载 saver/ws。

### Phase 2：本地只读浏览服务 + 前端产物同步

- 实现 `server.py`（路由表、SPA fallback、Range、MIME、缓存、Host/路径安全、CSP、`ServeHandle`、端口回退）与 `webdist.py`（`sync_web`、manifest/zip 校验、`web_path`）。
- CLI `serve`/`sync-web`；`serve` 不联网，`--sync-web` 显式同步。
- 测试：本地 `web_path` fixture（最小 dist）+ 本地 mock HTTP manifest/zip；Range/404/SPA/穿越/Host/缓存/并发；zip-slip/哈希不匹配/大小超限/离线行为。
- 验收：浏览器通过 `http://127.0.0.1:<port>/` 打开 fixture 前端并读取 JSON/媒体；视频 Range 可播放/拖动；无路径穿越；只监听 `127.0.0.1`。真实 `acsaver-ui` Release 联调放到 Phase 3（Phase 2 不依赖它）。

### Phase 3：acsaver-ui 新前端项目（新建仓库）

- **可并行起点**：Phase 1 契约 fixture 落地后即可在新建的 `acsaver-ui` 仓库开工，不必等 SDK 全部完成。
- 新建仓库 `dolaCmeo/acsaver-ui` 并初始化 Vite + Vue 3 + TypeScript 工程：路由、资料库首页（分片加载/筛选/搜索）、视频/番剧播放与自绘弹幕、文章/动态、评论、直播回放、成员页；读取契约并 vendor fixture 做契约测试。
- 实现构建/版本/Release（`ui-v1.0.0` + manifest + zip + sha256）；`dist` 分支仅可选镜像；旧 `dolaCmeo/acsaver` 仓库保持不动。
- 发布后把 SDK 默认 `web_manifest_url`/`web_manifest_sha256` 固定到新仓库该 Release；更新 `sync_web` 测试与 SDK 集成冒烟（ego）：首页/详情/播放器/弹幕/评论/图片加载、404/路径/契约兼容。
- 验收：新前端完全脱离 Jinja/服务端渲染，能浏览 SDK 新数据与迁移后的旧库；`sync_web()` 能从新仓库 Release 校验并安装产物。

### Phase 4：文档、CI 与验证（暂不发布）

- 更新 README（第 77/449/682 行附近）、`docs/api.md`（79-81/107/276/568/580 行附近）、`docs/guide.md`（51/125/986/1046 行附近）、`docs/development.md`（469-474 行附近）、`docs/test-report.md`（140 行附近）、`CHANGELOG.md`：新 API、数据契约、新前端仓库 `acsaver-ui`、旧 acsaver 包/CLI 迁移、`save_all()` 异常变化、依赖说明；注明旧 `dolaCmeo/acsaver` 仓库不再改造。
- CI：扩展现有 Python 3.10–3.14 矩阵；ruff；mypy `files` 增加 `acfunsdk/base.py`、`acfunsdk/page/utils.py`、`acfunsdk/page/live.py`、`acfunsdk/page/member.py`、`acfunsdk/saver`；offline tests；wheel 安装 smoke（`import acfunsdk` 不加载 `acfunsdk.saver`/`acfunsdk.ws`，再显式导入 `acfunsdk.saver` 成功）；无 Pillow/无 ffmpeg 环境跳过相关用例。
- 验证记录：离线测试、真实账号轻量保存、旧库迁移、ego 浏览器冒烟、真实 Release 同步。
- **暂不发版本**：不升版本号、不打标签、不推送、不发布；等用户另行决定。

## 5. 测试与验收矩阵

| 范围 | 测试方式 | 验收标准 |
| --- | --- | --- |
| 数据契约 | JSON Schema + 六类型 fixture（合法/非法/partial/空值） | 全部 fixture 通过；非法样例被拒；index/shard/detail/comments/danmaku 均覆盖 |
| 保存目录/索引 | 离线 fake acer/obj、tmp_path | 布局符合 §3.1；索引 counts/shards/items 一致；详情字段符合契约 |
| 并发/崩溃恢复 | 多线程 + 多进程（如可）并发保存、截断临时文件/模拟替换前中断 | 无 JSON 损坏/索引丢条目；`rebuild-index` 可恢复；`verify` 报告准确 |
| 各类型 Saver | 离线单测 + 本地 mock HTTP | 视频/番剧/文章/动态/直播/成员保存正确；部分失败写 partial 并抛 `SavePartialError`；无 ffmpeg 写前报错 |
| HTML 消毒/XSS | 恶意 HTML/UBB fixture（script/onerror/javascript:/data:/远程图片） | 输出白名单 HTML；危险标签/属性/URL/远程资源被移除；前端 CSP 生效 |
| 直播后台化 | fake ffmpeg 进程 + fake WS；Windows 标志检查 | 无控制台窗口；`LiveJob.stop()/wait()` 清理进程/线程；`.part` 完成后改名；重复录制被拒 |
| 旧库迁移 | 真实旧库样本 fixture（0.1.5） | 六类型转换正确；`--dry-run` 零写入；复制/移动/冲突/重复执行幂等；报告与退出码正确；旧布局目录被 `acer.saver` 拒绝并提示迁移 |
| 本地 HTTP 服务 | 单测（Range 边界/SPA/404/编码穿越/符号链接/Host/缓存/并发）+ ego 浏览器 | 仅 127.0.0.1；`/data`、`/assets` 缺失 404；HTML 导航回退；Range 206/416/HEAD/If-Range 正确；穿越 403/404；无目录列表/CORS |
| 前端产物同步 | 本地 mock manifest/zip + 本地 HTTP | 哈希/大小/schema 校验；zip-slip/超大/哈希不符被拒；原子替换；离线缺 web 报 `WebAssetsError`；不自动联网 |
| 独立前端（acsaver-ui） | npm build + 契约测试 + 本地服务 + ego 浏览器 | 页面/路由/播放器/自绘弹幕/评论/图片正常；只依赖契约；schema 不匹配显示错误；旧 acsaver 仓库无改动 |
| 接入与懒加载 | 单测：`import acfunsdk`、`Acer(saver_path)`、`acer.saver`/`acsaver`、`_from_parts`/`AsyncAcer`、页面对象 `save_all` | 构造不导入 saver；首次访问才导入；`hasattr` 陷阱回归测试；三入口无 saver 抛 `RuntimeError`；`AcUp.save_all()` 可用 |
| 包与 CI | wheel 安装 smoke、Python 3.10–3.14、无 Pillow/无 ffmpeg | `import acfunsdk` 不加载 saver/ws；显式导入成功；核心安装无 jinja2/rich/click；CI 全绿 |

## 6. 非阻塞待定项（只影响外观/资源清单）

- 前端视觉风格/主题（沿用旧 A 站风格或全新设计）。
- 旧表情/图片等静态资源的迁移清单与归属（前端静态资源或保存媒体）。
- 其余影响接口、存储、安全、CLI、分发的决策已在 §0–§3 定稿，不再留到实施时决定。

## 7. 交付物

- `acfunsdk/saver/` 完整实现（含 `__main__.py`）、数据契约文档/Schema/fixture、迁移工具与离线测试；`Acer` 集成与兼容别名；`AcUp.save_all()`。
- 本地只读 HTTP 服务 + 前端产物同步 + CLI（download/serve/migrate/record-live/log-danmaku/rebuild-index/verify/sync-web）。
- 新仓库 `acsaver-ui` 的独立 npm 前端工程（Vite + Vue 3 + TS、Release/manifest/zip）及与 SDK 的联调验证；旧 `dolaCmeo/acsaver` 仓库不修改。
- 文档更新与迁移说明；**暂不发版本、不打标签、不推送**。

## 8. 给新会话的起点

- 仓库：`C:\Projects\acfunsdk`，分支 `develop-saver`，本计划：`docs/plans/20261230-saver-integration.md`。
- `main` 已在本地合并 `develop-ws`（`bad26c3`，未推送/未打标签）；`develop-ws` 保留在 `fa85fe4`。
- 旧仓库 `dolaCmeo/acsaver` 保持原状（不修改、不发布）；新前端仓库 `dolaCmeo/acsaver-ui` 待创建（Phase 3）。
- 先做 Phase 1 第 1 步：把 §3.2 落成契约文档/Schema/fixture 并让契约测试通过；再写 `acfunsdk/saver/`、改造 `Acer`/`save_all()`、实现 `migrate` 与测试；之后 Phase 2/3。
- 全程遵守：暂不发版本、不推送、不打标签；除非用户明确指示。

## 9. 实施与复审记录（2026-12-30）

- **后端**：`acfunsdk/saver/` 全部模块、数据契约/Schema/fixture、Acer/页面接入、迁移、本地只读服务、webdist、CLI、文档与 CI 已落地；`import acfunsdk` 不加载 saver/ws。
- **验证**：离线测试 294 项通过（含 18 项契约测试、saver 核心/集成/服务/迁移/直播/CLI/XSS 测试）；ruff、mypy 通过；wheel 构建与干净 venv 导入冒烟通过。
- **真实访客冒烟**（无登录 Cookie，临时目录已清理）：文章、视频（元数据+弹幕）、动态、成员、直播（元数据）、番剧（元数据）均保存成功并通过 `verify`；真实文章评论 total 与接口 `commentCount` 一致。
- **前端**：新仓库本地目录 `C:\Projects\acsaver-ui`（git main `0f2ba59`），Vite+Vue3+TS 完成；按用户反馈恢复旧 acsaver 的 A 站风格（旧模板 DOM/class、旧 CSS/图片/字体/UBB 表情、旧评论树与按楼层分页、旧版番剧右栏/最新保存列表、DPlayer、旧视频文章番剧动态布局）；`npm test`（自有 contract + vendor 的官方 SDK contract 15 fixtures/11 schemas）、`npm run build`、`npm run manifest:zip` 通过；ego 浏览器对 fixture 与真实保存数据（文章 ac37416587、视频 ac4741185、成员 39088）完成首页/文章/视频/评论分页/表情/番剧/404 冒烟；真实视频页因 ffmpeg 下载 HLS 失败在预览中用本地短视频占位。
- **acsaver-ui 1:1 复刻重做（2026-12-30 后续）**：按用户要求将前端重做为原版 acsaver 0.1.5 页面与交互 1:1 复刻（原版 DOM/CSS/JS 行为 + schema 1 适配层）；配套修改 `server.py` CSP（`img-src 'self' data:`）与 SPA fallback（允许旧 `.html` 入口回退，非 HTML 资源仍 404）、fixture 预览服务同步；修复 Saver `up` 计数优先使用 `*Value` 整数回退、前端容忍迁移空 member profile 与 danmaku part 字符串/数字；`npm test` 新增 legacy 模型单测；已用真实样例与 fixture 浏览器逐页验证。详见 `C:\Projects\acsaver-ui\README.md`。
- **线上原型对照、离线表情与评论头像（2026-12-30 后续）**：前端按线上 AcFun 原型逐页对齐（会员空间 `#ac-space` 重做、评论默认/盖楼双模式、简介折叠、分享/手机看/鼓励等，详见 `acsaver-ui/docs/online-prototype-diff.md`）；离线表情由 `acsaver-ui/scripts/sync-emotions.mjs` 同步 23 个线上表情包（871 个）到本地；头像按 uid 共用 `member/<uid>/avatar.<ext>`：保存视频/文章/番剧/动态时自动保存作者头像并写入 `members[uid].avatar`（会员/直播已有）；评论头像默认不保存，仅在 `include_comment_avatars=True`（CLI `--comment-avatars`）时并发下载 80×80 缩略图并写回 `user.avatar`（另提供 `backfill-avatars` 显式回填旧库：真实库 5805 个用户、0 失败、63.1MB）；前端默认只用本地头像、无头像回退默认头像，顶部导航“关联在线资源”按钮开启后才临时在线加载缺失头像（sessionStorage，不落盘）；评论 `user` 额外保存 `avatar_frame`（头像框 id）与 `avatar_frame_url`（远程框 URL，供在线加载），头像框由前端 `scripts/sync-avatar-frames.mjs` 采集的共用资源包（`public/assets/avatar-frame/`，320 个）提供，缺失且未开启在线资源时不显示；静态资源仅 Vite 哈希产物 `immutable`，其余 `/assets/*` 改 `no-cache`+ETag；`Acer._build_client` 对无法解析的 `NO_PROXY` 条目回退 `trust_env=False`。SDK 离线测试 299 项通过。
- **独立复审**：18 项问题已修复（全流程写锁、分P 幂等跳过、评论 total、直播失败 .part 不提升、迁移直播弹幕/`--move`、CLI `--no-video`/退出码、`/assets` 404/Host/If-Range、webdist 校验与旧目录恢复、verify 引用校验、预填视频分P、直播弹幕相对时间、sanitizer 收紧、retries、文档与 partial/empty fixture）。
- **未完成/限制**：`dolaCmeo/acsaver-ui` 的 GitHub 仓库与 `ui-v1.0.0` Release 尚未创建（按计划不推送）；因此默认 `sync_web` 的 GitHub URL 与 manifest sha pin 未对真实 Release 联调。真实账号登录态保存、真实 ffmpeg 视频下载/直播录制未执行（无账号 Cookie/避免大流量）。

## 10. 修订记录

- v7（2026-12-30）：按计划完成实施并记录验证/复审结果；独立审查 18 项问题已修复；状态更新为待用户决定是否合并 main。
- v6（2026-12-30）：按用户建议，新前端仓库由暂定名 `acsaver-web` 定名为 **`acsaver-ui`**；Release tag/产物由 `web-v*` 改为 `ui-v*`；manifest `name` 与仓库 URL 同步更新。
- v5（2026-12-30）：按用户决定，旧 `dolaCmeo/acsaver` 仓库冻结、不再改造；前端改由新建独立仓库承载（当时暂定名 `acsaver-web`，v6 定名 `acsaver-ui`）；同步更新 §0/§1/§2/§3.1/§3.2.7/§3.5/§4 Phase 3/§5/§7/§8。
- v4（2026-12-30）：按评审补全并冻结实现决策——新增 §3.2 完整数据契约（六类型/索引分片/comments/danmaku/scenes/HTML 消毒/schema 兼容）；新增 §3.9 写入模型（锁/原子写/部分失败/规模/重建）；明确接入点修复（懒属性、`_from_parts`、`hasattr`、`AcUp.save_all`、旧布局检测）；明确服务路由 `/media/`、SPA/404、Range、Host/CSP/缓存与生命周期；明确 Release 为分发规范源、manifest 校验与阶段顺序；定稿直播线程/子进程方案、迁移语义、依赖（filetype/Pillow extra）与 CLI/异常/SaveResult；补充测试矩阵与文档清单。
- v3（2026-12-30）：独立 npm 前端、数据/展示解耦、旧库迁移、`save_all()` RuntimeError、直播后台化、暂不发版本。
- v2/v1：计划初稿与修订。
