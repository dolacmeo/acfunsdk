# acfunsdk Saver 集成计划（develop-saver）

- 状态：计划稿 v2（已按用户反馈修订，待确认后实施）
- 分支：`develop-saver`（基于已本地合并的 `main` @ `bad26c3`；`main` 未打标签、未推送）
- 日期：2026-12-30
- 参考项目：[dolaCmeo/acsaver](https://github.com/dolaCmeo/acsaver)（`main` @ `d917311` 为旧 Python 包 0.1.5；`assets` @ `951b6e4` 为旧静态资源分支）
- 版本策略：**暂不发版本**（不升版本号、不打标签、不发布 PyPI；分支工作完成前不推送）

## 1. 已确认的意图（v2 修订）

1. **下载/保存逻辑迁入 acfunsdk**：`AcSaver`、各类型 Saver、m3u8+ffmpeg 下载、弹幕转换、评论/成员数据、资料库索引、本地 HTTP 服务、CLI 等由 SDK 原生提供，不再依赖独立 `acsaver` Python 包。
2. **acsaver 重新设计为独立前端项目**：不再作为 Python 包，也不再使用 Jinja2 服务端模板；改为独立的 npm 前端工程（构建产物为纯静态 `dist/`），由 SDK 同步/托管，负责浏览已保存内容。
3. **网页端只负责浏览**：不做网页端发起下载/任务 API/进度接口；下载保存只通过 Python API 或 CLI。
4. **数据与资源解耦**：SDK 只负责抓取/下载/保存媒体与原始数据，并生成前端可直接读取的静态数据（JSON）；页面渲染、路由、播放器、弹幕/评论展示全部由独立前端完成。
5. **暂不发版本**：不更新版本号、不打标签、不推送、不发布；先完成分支开发与验证。

## 2. 现状调查（acsaver 旧实现）

### 2.1 旧 Python 包能力清单

| 模块 | 现有能力 | 迁移时需要处理的问题 |
| --- | --- | --- |
| `saver.py`：`AcSaver`、`SaverLocal` | `get(url)` / `resource(rtype, rid)` / `get_saver(obj)`；创建保存目录；同步静态资源；生成入口页与 `CivetWeb.bat` | `SaverLocal.__assets_check_times` 为类级可变状态；硬编码 GitHub raw；依赖外部 CivetWeb；生成入口页/Jinja 逻辑将删除 |
| `utils/__init__.py`：`SaverBase` | 保存 raw JSON、封面/二维码、视频（m3u8+ffmpeg）、弹幕（json/DPlayer/ASS）、评论、成员、`update_js_data()` | `tasks = list()` 为类级可变状态；缺 `MemberSaver`（`ac_saver_map` 有 `AcUp -> MemberSaver`，无实现）；无合辑 Saver；`_gen_html`/模板渲染将删除 |
| `video.py` / `bangumi.py` | 视频/番剧：raw、图片、逐 P/逐集视频、弹幕、评论、JS 索引 | 视频下载依赖 ffmpeg/ffprobe；番剧使用 `episode_data` |
| `article.py` / `moment.py` | 文章/动态：raw、图片、正文/UBB 转 HTML、评论、JS 索引 | 图片下载、UBB 转换；动态评论等 |
| `live.py`：`LiveSaver` | 直播：raw/二维码、成员数据、直播场次 raw/封面、ffmpeg 录制、弹幕记录、`gen_datas()` 弹幕日志转 json/DPlayer/ASS | 目前用 Windows `start cmd` 启动子进程；依赖旧 `acfunsdk-ws`；需改为跨平台后台任务/CLI，并使用 `acfunsdk.ws.AcLiveDanmaku` |
| `utils/utils.py` | 下载器（httpx、m3u8+ffmpeg）、JSON/JS 写入、缩略图/雪碧图、`danmaku2ass`/`danmaku2dplayer`、UBB→HTML、成员数据/头像、`saver_template`、`live_recorder`、`live_danmaku_logger`、`live_danmaku_log_to_json`、`update_js_data`、`create_http_server_bat` | 依赖 `jinja2`、`Pillow`、`rich`、`click`、`filetype`；`rich` 仅进度/TUI；`saver_template` 用 `PackageLoader('acsaver','templates')`；新方案不再使用模板/Jinja |
| `templates/` | 旧网页端入口页与详情页（Jinja2） | **废弃**，由独立 npm 前端替代；旧保存库的 HTML 不再依赖 |
| `__main__.py` | Click CLI：`download`、`live_recorder`、`live_danmaku` | 改为 `python -m acfunsdk.saver ...`，用标准库 argparse 实现，不再依赖 click |
| `assets` 分支 | `assets/css`、`assets/js`（`acsaver.js`、DPlayer、viewer 等）、`assets/img`、`assets/emot`、`assets.map`、`assets.zip` | 旧前端 JS 读取 `data.js`/`data/*.js`；新前端将重新设计，不复用旧模板；表情/图片等静态资源可按需保留 |

### 2.2 acfunsdk 当前接入点

- `acfunsdk/base.py`：导入时检测 `acsaver` 包版本；`Acer(acsaver_path=已存在目录)` 时创建 `self.acsaver = AcSaver(...)`。
- `acfunsdk/page/utils.py`：`AcDetail.save_all()`；`acfunsdk/page/live.py`：`AcLiveUp.save_all()`。
- 文档把 `acsaver` 描述为可选伴随包；`pyproject.toml` 当前不含 saver 需要的依赖。
- WS 已集成（`acfunsdk.ws`），直播弹幕落盘可直接使用 `acfunsdk.ws.AcLiveDanmaku`。

## 3. 目标架构（v2）

### 3.1 总体分层

```text
acfunsdk（Python 包，含 saver 子包）
├── 核心 HTTP / WS
└── acfunsdk.saver（懒加载）
    ├── AcSaver / SaverBase / 各类型 Saver
    ├── download：图片、m3u8+ffmpeg、弹幕转换、缩略图、评论、成员
    ├── library：生成/更新静态 JSON 数据（资料库索引 + 详情）
    ├── server：本地 HTTP 服务（静态前端 + 数据 + 媒体，Range 支持）
    └── cli：python -m acfunsdk.saver download/serve/record-live/log-danmaku

保存目录 <save_root>/
├── web/           # 独立前端构建产物（index.html + assets/*），由 SDK 同步/指定
├── data/          # SDK 生成的静态 JSON（index.json + 各内容详情）
├── video/ article/ moment/ bangumi/ live/ member/   # 媒体与原始数据
└── ...

acsaver 仓库（独立 npm 前端项目，纯静态构建）
├── package.json / vite.config.* / src/ ...
└── dist/（构建产物，发布到静态分发分支/Release）

浏览器 → http://127.0.0.1:<port>/ → 加载 web/ 前端 → fetch data/*.json + 媒体
```

### 3.2 数据契约（SDK → 前端）

新前端不依赖 Jinja/服务端渲染，SDK 只写静态数据。建议数据契约版本化：

```jsonc
// <save_root>/data/index.json
{
  "schema": 1,
  "updated_at": 1790000000,
  "items": [
    {
      "type": "video",          // video / bangumi / article / moment / live / member
      "id": "4741185",
      "title": "...",
      "up": { "uid": 39088, "name": "..." },
      "cover": "video/4741185/cover._",
      "saved_at": 1790000000,
      "summary": { "parts": 1, "comments": 46, "danmaku": 1200 }
    }
  ]
}

// <save_root>/data/<type>/<id>.json
{
  "schema": 1,
  "type": "video",
  "id": "4741185",
  "raw": "video/4741185/data/4741185.json",  // 原始接口数据保留位置
  "meta": { /* 前端展示所需字段 */ },
  "parts": [ { "index": 0, "title": "P1", "file": "video/4741185/4741185.mp4", "danmaku": "video/4741185/data/4741185.danmaku.json", "scenes": "..." } ],
  "comments": { "hot": [], "root": [], "sub": {} },
  "members": { "39088": { "name": "...", "avatar": "member/39088_avatar" } }
}
```

- 具体字段在 Phase 1 定稿并写 `docs/saver-data-contract.md`；前端只依赖该契约。
- 媒体文件路径相对 `<save_root>`；前端通过本地 HTTP 服务同源访问。
- **旧库兼容**：提供 `saver.reindex()`（或 CLI `reindex`），扫描旧 `acsaver` 目录（`video/<rid>/data/<rid>.json` 等）生成新 `data/index.json` 与 `data/<type>/<id>.json`；媒体文件直接复用，无需重新下载。旧 `data.js`/`data/*.js`/旧 HTML 不再生成（可作为迁移输入读取）。

### 3.3 acfunsdk.saver 模块（建议）

```text
acfunsdk/saver/
  __init__.py      # AcSaver 等公开导出（按需懒加载）
  core.py          # AcSaver、SaverLocal、SaverConfig
  base.py          # SaverBase（raw/图片/视频/弹幕/评论/成员/数据索引）
  video.py / bangumi.py / article.py / moment.py / live.py / member.py
  download.py      # downloader、m3u8_downloader、ffmpeg 检测、缩略图、danmaku 转换
  library.py       # index.json / 详情 JSON / reindex 迁移
  server.py        # 本地静态 HTTP 服务（SPA fallback + Range）
  cli.py           # python -m acfunsdk.saver ...
```

- **懒加载**：`import acfunsdk` 不导入 saver 子包；只有配置/访问 saver 时导入。
- **依赖精简**：去掉 `jinja2`（前端渲染）、`rich`（进度/TUI 改为 `logging` + 可选进度回调）、`click`（改用标准库 `argparse`）；`Pillow` 仅用于雪碧图/场景缩略图（可做成可选依赖，缺失时跳过缩略图）；`filetype` 可用 `mimetypes`/响应头替代；`ffmpeg`/`ffprobe` 仍是视频下载/直播录制的外部可选依赖。
- 不再有 `_gen_html`/`saver_template`/入口页生成；`SaverBase` 只负责数据与媒体。
- 直播弹幕日志改用 `acfunsdk.ws.AcLiveDanmaku`；`LiveSaver` 去掉 Windows `start cmd`，改为进程内后台线程/子进程（`sys.executable -m acfunsdk.saver ...`）或提供 CLI 命令。

### 3.4 公开 API（草案）

```python
acer = Acer(saver_path=r'D:/acfun-save')      # 新参数；acsaver_path 保留为兼容别名
saver = acer.saver                            # 新属性；acer.acsaver 兼容别名
job = saver.get('https://www.acfun.cn/a/ac37416587')
job.save_all()
acer.saver.serve(host='127.0.0.1', port=666)  # 本地浏览（可选 background=True）

# 旧写法继续可用
acer = Acer(acsaver_path=r'D:/acfun-save')
video.save_all()
```

- `Acer(saver_path=...)`：目录不存在时建议自动创建；`acsaver_path` 兼容旧语义（已存在目录/或同样自动创建，待定）。
- `Acer.saver`：仅配置保存目录时实例化；`Acer.acsaver` 只读兼容别名。
- `AcSaver`：保留 `get(url)`、`resource(rtype, rid)`、`get_saver(obj)`、各类型 Saver 工厂；补齐 `MemberSaver`；新增 `serve()`/`shutdown()`、`sync_web()`、`reindex()`。
- CLI：`python -m acfunsdk.saver download <url> --root <dir> [--quality ...]`、`serve <root> [--port ...]`、`reindex <root>`、`record-live`、`log-danmaku`。
- 可选配置：`web_path`（本地前端 dist 目录，开发/离线）、`web_manifest_url`（默认从 acsaver 分发获取）、`ffmpeg` 路径、`quality` 等。

### 3.5 acsaver：独立 npm 前端项目（重新设计）

- **仓库定位**：纯前端项目，无 Python 代码；包含 `package.json`、构建配置、源码、静态资源（表情/图标/字体等）与构建产物分发。
- **建议技术栈**：Vite + Vue 3 + TypeScript（或 React，Phase 0 定）；客户端路由（vue-router/react-router）；视频用 HTML5 `<video>` 或 DPlayer/hls.js（按需）；弹幕用现有 JSON 自行渲染或 DPlayer；不依赖服务端渲染。
- **页面/功能**：
  - 资料库首页：按类型（视频/番剧/文章/动态/直播/成员）筛选、搜索、最近保存；
  - 视频/番剧详情：分 P/分集、播放器、弹幕列表/开关、评论树、UP 主信息；
  - 文章/动态详情：正文/UBB 渲染、图片、评论；
  - 直播：录制场次列表、回放、弹幕日志；
  - 成员页：资料/头像/投稿（按需）。
- **构建与分发**：`npm run build` 产出 `dist/`（index.html + 带 hash 的 assets）；通过 `manifest.json`（版本/文件/哈希）发布到静态分发分支/Release；SDK 同步到 `<save_root>/web/`，或开发时通过 `web_path` 指向本地 `dist/`。
- **旧资源**：旧 `assets` 分支中的 CSS/JS/表情等可按需迁移/复用；旧 Jinja 模板废弃。
- **与 SDK 的边界**：前端只读 `data/*.json` + 媒体文件；不发起下载、不写文件、不需要 token。

### 3.6 本地 HTTP 服务（只读浏览）

- 用标准库 `ThreadingHTTPServer` + 自定义 Handler 替代 `CivetWeb.bat`/CivetWeb 外部 exe。
- 默认只监听 `127.0.0.1`；端口可配置（默认建议 666 以延续旧地址，或自动选择）；支持 SPA fallback（非静态路径回退到 `web/index.html`）。
- 路由：`/` → `web/index.html`；`/assets/*` → `web/assets/*`；`/data/*` → `data/*`；内容媒体/图片按保存目录路径访问。
- 必须支持 HTTP Range（mp4 拖动/播放）、正确 MIME、缓存控制；禁止路径穿越；不开启目录列表；不提供任何下载/写入 API。

### 3.7 `save_all()` 未配置 saver 时的异常语义（分析）

旧实现：未安装/未配置 `acsaver` 时抛 `ImportError("Depend on acsaver>=0.1.3...")`。集成后不再有 `acsaver` 包的导入行为，继续抛 `ImportError` 会误导用户去安装一个已经不存在的 Python 包，也会掩盖真实的导入错误。

**建议：改为 `RuntimeError`，消息明确提示配置方式**：

```python
raise RuntimeError("未配置保存目录：请在 Acer(saver_path=...) 中设置 saver_path 后重试")
```

- 语义正确：这是配置/状态错误，不是缺包；`acer.saver is None` 可直接判断是否已配置。
- 不自动创建/默认写当前目录：避免用户未显式配置时把文件写到意外位置。
- 兼容性：旧代码 `except ImportError` 将不再捕获；由于目前暂不发版本、`0.10.0` 也未发布，趁现在修正语义成本最低；文档和迁移说明会标注。
- 如果希望过渡期同时兼容旧 `except ImportError`，可定义一个同时继承 `RuntimeError` 和 `ImportError` 的专用异常；但这属于过渡技巧，默认不采用（建议直接用 `RuntimeError`）。

## 4. 分阶段实施计划（v2）

### Phase 0：计划确认（当前）

- 产出：本计划 v2；确认前端技术栈（Vite + Vue 3/TS 或 React）、acsaver 仓库分支/分发方式、`save_all()` 异常语义、是否保留旧保存库兼容。
- 验收：用户确认后开始 Phase 1。

### Phase 1：保存核心迁入 acfunsdk + 新数据契约

- 新建 `acfunsdk/saver/`，迁移 `AcSaver`、`SaverBase`、Video/Bangumi/Article/Moment/Live Saver、下载/弹幕/UBB/成员/索引工具；补齐 `MemberSaver`；修复类级可变状态、`acfunsdk-ws` 依赖、Windows `start cmd` 直播逻辑。
- **删除 Jinja/HTML 生成路径**：Saver 不再生成页面，只保存媒体/原始数据并输出 `data/index.json` + `data/<type>/<id>.json`；定义并文档化数据契约。
- 改造 `base.py`：移除 `acsaver` 包检测；新增 `saver_path`/`acer.saver`，保留 `acsaver_path`/`acer.acsaver`；`save_all()` 改走新 saver；懒加载；`RuntimeError` 语义；移除 `jinja2`/`rich`/`click` 依赖（Pillow 可选）。
- 实现 `library.reindex()`，从旧 acsaver 保存目录重建新 JSON 数据。
- 测试：离线 fake acer/obj + tmp_path，覆盖保存布局、raw/图片/视频/弹幕/评论/成员、数据 JSON、reindex 旧库、无 saver 异常、`import acfunsdk` 懒加载。
- 验收：真实账号轻量保存（文章/动态）生成新数据；旧保存库 reindex 后可生成新数据；无 ffmpeg 时文章/动态可用、视频给出明确错误。

### Phase 2：本地浏览服务

- 实现 `server.py`：静态前端（`web/`）+ 数据（`data/`）+ 媒体，SPA fallback、Range、MIME、路径安全；替换 CivetWeb。
- 实现前端构建产物同步：`web_manifest_url`（默认 acsaver 静态分发）或 `web_path` 本地目录；manifest 版本/哈希校验、缺失补齐/zip 回退；支持离线。
- CLI `serve` / `acer.saver.serve()`；可选 `background=True` + `shutdown()`。
- 验收：本地服务在浏览器可打开前端并读取 JSON/媒体；视频 Range 可播放/拖动；无路径穿越；不监听非本机地址。

### Phase 3：acsaver 独立前端项目（另一个仓库）

- 在 acsaver 仓库新建 npm 前端工程（Vite + Vue 3/TS 或 React）：资料库、视频/番剧播放与弹幕、文章/动态、评论、直播回放、成员页；读取 `data/*.json` 契约。
- 实现构建/版本/分发（manifest + dist）；与 SDK 联调；旧静态资源（表情/图片）按需迁移。
- 用本地服务 + 浏览器（ego）做冒烟：首页/详情/播放器/弹幕/评论/图片加载；检查 404/路径/数据契约兼容。
- 验收：新前端完全脱离 Jinja/服务端渲染，能浏览 SDK 生成的新数据；旧库经 reindex 后可浏览。

### Phase 4：文档、迁移与验证（暂不发布）

- 更新 README / docs/api.md / docs/guide.md / docs/development.md / CHANGELOG：新 API、数据契约、前端仓库、旧 acsaver 包/CLI 迁移、`save_all()` 异常变化。
- CI：Python 3.10–3.14；无 ffmpeg/无 Pillow 环境跳过相关用例；ruff/mypy/offline tests/build+install smoke。
- 验证记录：离线测试、真实账号轻量保存、旧库 reindex、ego 浏览器冒烟。
- **暂不发版本**：不升版本号、不打标签、不推送、不发布；等用户另行决定。

## 5. 测试与验收矩阵

| 范围 | 测试方式 | 验收标准 |
| --- | --- | --- |
| 保存目录/数据契约 | 离线单测（fake acer/obj、tmp_path） | `data/index.json`、`data/<type>/<id>.json` 符合 schema；媒体/raw 文件位置正确 |
| 各类型 Saver | 离线单测 + 本地 mock HTTP | 视频/番剧/文章/动态/直播/成员保存正确；缺 ffmpeg/图片失败有明确错误 |
| 旧库迁移 | 旧 acsaver 目录 fixture + `reindex()` | 旧目录可生成新数据并被新前端读取 |
| 本地 HTTP 服务 | 单测（Range/SPA fallback/路径穿越/404/并发）+ ego 浏览器 | 前端/数据/媒体可访问；只监听 127.0.0.1；安全用例通过 |
| 独立前端 | npm build + 本地服务 + ego 浏览器 | 页面/路由/播放器/弹幕/评论/图片正常；只依赖 JSON 契约 |
| 包与导入 | `import acfunsdk` 不加载 saver 依赖；wheel 安装 | 核心安装轻量；saver 依赖按需；CI 3.10–3.14 |

## 6. 风险与待确认事项

1. **前端技术栈**：建议 Vite + Vue 3 + TypeScript（或 React）；是否接受？是否需要移动端适配？
2. **acsaver 仓库分支/分发**：建议 `main` 放前端源码（npm），静态构建产物发布到 `dist`/Release（manifest + zip）；旧 `assets` 分支保留作历史参考。是否采用？
3. **前端资源同步方式**：默认从 acsaver 分发 URL 下载（可配置镜像/本地 `web_path`）；首次使用需要网络或本地构建目录。是否接受？
4. **旧库兼容**：只保留媒体/原始数据复用 + `reindex()` 生成新数据；旧 HTML/JS 数据不再生成。是否接受？
5. **`save_all()` 异常**：按建议改为 `RuntimeError`（不保留 `ImportError`）是否确认？
6. **直播录制/弹幕记录**：当前为 Windows cmd + rich TUI；新方案建议改为后台线程/CLI 子进程 + 日志/进度回调，可能改变旧命令行为；需要确认可接受。
7. **静态资源/合规**：下载内容仅限用户有权保存的内容；保留第三方资源许可；表情/图片等资源迁移到新前端时的版权/来源说明。

## 7. 交付物

- `acfunsdk/saver/` 完整实现、数据契约文档与离线测试；`Acer` 集成与兼容别名。
- 本地静态 HTTP 服务 + CLI（download/serve/reindex/record-live/log-danmaku）。
- acsaver 独立 npm 前端工程（新仓库结构/构建/静态分发）及与 SDK 的联调验证。
- 文档更新与迁移说明；暂不发版本、不打标签、不推送。
