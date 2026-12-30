# acfunsdk Saver 集成计划（develop-saver）

- 状态：计划稿（待确认）
- 分支：`develop-saver`（基于已合并的 `main` @ `bad26c3`；`main` 仅本地合并，未打标签、未推送）
- 日期：2026-12-30
- 参考项目：[dolaCmeo/acsaver](https://github.com/dolaCmeo/acsaver)
  - `main` @ `d917311`（Python 包 `acsaver` 0.1.5）
  - `assets` 分支 @ `951b6e4`（CSS/JS/图片/表情等静态资源）
- 目标版本：待定（0.10.0 尚未发布，可作为 0.10.0 的一部分；若独立发布则建议 0.11.0）

## 1. 意图理解

1. **把 acsaver 的下载/保存能力整体迁入 acfunsdk**：`AcSaver`、各内容类型 Saver、视频/直播下载（m3u8 + ffmpeg）、弹幕转换、评论/成员数据、静态页面生成、本地数据索引、本地 Web 服务等都由 `acfunsdk` 原生提供，不再依赖独立的 `acsaver` Python 包。
2. **acsaver 仓库以后只作为静态资源存放**：保留本地网页端所需的前端资源（HTML 模板、CSS、JS、图片、表情、资源清单等），不再包含 Python 业务代码/命令行；它是“本地网页端”的前端部分。
3. **本地网页端**：用于浏览已下载/保存的内容；并可以在网页端发起下载（由 `acfunsdk` 提供本地 HTTP 服务/API 支撑）。
   - 这里的“可以下载这些资源”我理解为：用户在本地网页端提交 AcFun 链接，由 `acfunsdk` 后端下载保存，完成后在网页端浏览。
   - 如果实际意图是“下载仍只通过 Python API/CLI，网页端只负责浏览”，则第 4 节的 Phase 3 可以裁剪，网页端只保留浏览。
4. **保持兼容**：现有 `obj.save_all()` 用法、`Acer(acsaver_path=...)` 配置习惯、已保存目录结构（`data.js`、`data/*.js`、`video/`、`article/` 等）应继续可用，旧库能用新网页端打开。

## 2. 现状调查

### 2.1 acsaver（main 分支，Python 包 0.1.5）

| 模块 | 现有能力 | 备注 / 需要处理的问题 |
| --- | --- | --- |
| `saver.py`：`AcSaver`、`SaverLocal` | 入口：按页面对象映射 Saver、`get(url)` / `resource(rtype, rid)`；创建保存目录、同步静态资源、生成入口页与 `CivetWeb.bat` | `SaverLocal.__assets_check_times` 为类级可变状态；静态资源硬编码 GitHub raw（`dolaCmeo/acsaver/assets`）；`CivetWeb.bat` 依赖外部 CivetWeb 可执行文件 |
| `utils/__init__.py`：`SaverBase` | 保存 raw JSON、封面/二维码、HTML、视频（m3u8 + ffmpeg）、弹幕（json/DPlayer/ASS）、评论、成员、`update_js_data()` | `tasks = list()` 为类级可变状态；缺少 `MemberSaver`（`ac_saver_map` 有 `AcUp -> MemberSaver`，但无此类/方法）；无合辑 Saver |
| `video.py` / `bangumi.py` | 视频/番剧：raw、图片、HTML、逐 P/逐集视频下载、弹幕、评论、更新 JS 索引 | 视频下载依赖 ffmpeg/ffprobe；番剧使用 `episode_data` |
| `article.py` / `moment.py` | 文章/动态：raw、图片、HTML（文章正文/动态 UBB 转 HTML）、评论、更新 JS 索引 | 图片下载、UBB 转换；动态评论数量等 |
| `live.py`：`LiveSaver` | 直播：raw/二维码、主播成员数据、直播场次 raw/封面、启动 ffmpeg 录制、弹幕记录、`gen_datas()` 将弹幕日志转为 json/DPlayer/ASS | 目前用 Windows `start cmd` 启动子进程；依赖旧 `acfunsdk-ws` 包；集成后应改用 `acfunsdk.ws.AcLiveDanmaku` 与跨平台后台任务/CLI |
| `utils/utils.py` | 下载器（httpx 客户端、m3u8 + ffmpeg）、JSON/JS 写入、缩略图/雪碧图、`danmaku2ass`/`danmaku2dplayer`、UBB→HTML、成员数据/头像、`saver_template()`（Jinja2）、`live_recorder`、`live_danmaku_logger`、`live_danmaku_log_to_json`、`update_js_data`、`create_http_server_bat` | 依赖 `jinja2`、`Pillow`、`rich`、`click`、`filetype`；`rich` 仅用于进度/TUI，可考虑改为日志/回调以减依赖；`saver_template()` 用 `PackageLoader('acsaver', 'templates')`；`downloader` 是同步阻塞 |
| `templates/` | `index/anime/feed` 入口页、`video/article/moment/bangumi` 详情页、`part/*` 公共片段（Jinja2） | 目前在 Python 包内；按新定位应迁移到静态资源仓库（或由 SDK 下载/缓存） |
| `__main__.py` | Click CLI：`download`、`live_recorder`、`live_danmaku` | 集成后应改为 `python -m acfunsdk.saver ...`（或等价 CLI），不再从 acsaver 包启动 |
| `assets` 分支 | `assets/css`、`assets/js`（`acsaver.js`、DPlayer、viewer 等）、`assets/img`、`assets/emot`、`assets.map`、`assets.zip` | 前端 JS 从 `data.js` / `data/*.js` 读取数据并渲染列表/评论/播放器；浏览器直接 `file://` 打开无法加载弹幕/数据（CORS），所以需要本地 HTTP 服务 |

**现有数据布局（需保持兼容）：**

```text
<save_root>/
  index.html / anime.html / feed.html
  assets/                     # 从 acsaver 静态资源同步
  data.js                     # let AcSaver={...};
  video/<rid>/<rid>.html、data/、img/、*.mp4、cover._
  article/<rid>/...
  moment/<rid>/...
  bangumi/<rid>/...
  live/<uid>/<begin_time>/...
  member/<uid>.json / <uid>.js / <uid>_avatar
```

### 2.2 acfunsdk 当前接入点

- `acfunsdk/base.py`：导入时检测 `acsaver` 包版本（`>=0.1.3`），`Acer(acsaver_path=已存在目录)` 时创建 `self.acsaver = AcSaver(self, path)`。
- `acfunsdk/page/utils.py`：`AcDetail.save_all()` 调用 `self._saver.save_all()`；`acfunsdk/page/live.py`：`AcLiveUp.save_all()` 同理。
- 文档（README / docs/api.md / docs/guide.md / docs/development.md）把 `acsaver` 描述为可选伴随包。
- WS 已集成进 `acfunsdk.ws`（0.10.0），`acsaver` 旧代码里的 `acfunsdk-ws` 可选依赖与 `exts` 检测可以移除。
- `pyproject.toml` 当前没有 `jinja2` / `Pillow` / `rich` / `click` 依赖；本机 `.venv` 中只有 `filetype`，没有 `jinja2`/`PIL`/`rich`/`click`。ffmpeg 本机可用（`C:\bins\ffmpeg\ffmpeg.exe`）。

## 3. 目标架构

### 3.1 分层

```text
acfunsdk（一个包）
├── 核心：Acer / AcFun / 页面对象（HTTP、WS）
├── acfunsdk.saver（新增，懒加载）
│   ├── AcSaver / SaverBase / 各类型 Saver
│   ├── download：图片、m3u8+ffmpeg、弹幕、缩略图、评论、成员
│   ├── library：data.js / data/*.js 索引
│   ├── templates：从静态资源加载 Jinja2 模板并渲染详情页
│   ├── server：本地 HTTP 服务（浏览 + 可选下载 API）
│   └── cli：python -m acfunsdk.saver ...
└── 保存目录 <save_root>/：内容文件 + 静态网页端 + data.js

acsaver 仓库（仅静态资源，无 Python 包）
└── 网页端前端：templates/ + assets/（CSS/JS/图片/表情）+ manifest/map/zip

浏览器（http://127.0.0.1:<port>/）
└── 本地网页端：浏览已保存内容；可选：提交链接触发下载
```

### 3.2 acfunsdk.saver 模块建议

```text
acfunsdk/saver/
  __init__.py      # 公开导出 AcSaver、SaverConfig 等（按需懒加载）
  core.py          # AcSaver、SaverLocal/资源同步、SaverConfig
  base.py          # SaverBase（保存 raw/图片/HTML/视频/弹幕/评论/成员/索引）
  video.py         # VideoSaver
  bangumi.py       # BangumiSaver
  article.py       # ArticleSaver
  moment.py        # MomentSaver
  live.py          # LiveSaver（录制、弹幕日志、gen_datas）
  member.py        # MemberSaver（补齐当前缺失的映射）
  download.py      # downloader、m3u8_downloader、ffmpeg 检测/缩略图、danmaku2ass/dplayer
  library.py       # update_js_data / data.js 兼容读写
  templates.py     # Jinja2 模板加载与渲染（模板来自静态资源/保存目录）
  server.py        # ThreadingHTTPServer + Range 支持 + 可选 JSON API
  cli.py           # download / serve / record-live / log-danmaku
```

- **懒加载**：`import acfunsdk` 不导入 saver 子包及重依赖（沿用 `ws` 的懒加载边界）；只有配置/访问 saver 时才导入。
- **依赖**：建议作为可选 extra（如 `acfunsdk[saver]`）提供 `jinja2`、`Pillow`、`filetype` 等；`rich`/`click` 仅在 CLI/进度显示使用，可保留为 CLI extra 或改为标准库实现。ffmpeg/ffprobe 仍是视频/直播录制的可选外部依赖（可配置路径，缺失时给出明确错误，文章/动态/评论等不依赖 ffmpeg）。
- **不新增顶层异常**：沿用 `WabbyWabbo`、`AcExploded`、`NotInCar` 等；配置/环境错误用 `RuntimeError`/`FileNotFoundError` 等既有语义。

### 3.3 公开 API 设计（草案）

```python
# 新写法（推荐）
acer = Acer(saver_path=r'D:/acfun-save')
saver = acer.saver                    # AcSaver；旧别名 acer.acsaver 保留
job = saver.get('https://www.acfun.cn/a/ac37416587')
job.save_all()
acer.saver.serve(host='127.0.0.1', port=666)   # 本地浏览（可选 background=True）

# 旧写法继续可用
acer = Acer(acsaver_path=r'D:/acfun-save')
acer.acsaver is acer.saver
video.save_all()                      # 页面对象上的 save_all 继续调用 saver
```

- `Acer(..., saver_path=...)`：新规范参数；`acsaver_path` 作为兼容别名（两者同时给出时 `saver_path` 优先）。目录不存在时是否自动创建（旧行为要求已存在目录；建议新参数允许自动创建，`acsaver_path` 保持旧行为或一并放宽，待确认）。
- `Acer.saver`：仅在配置了保存目录时实例化；`Acer.acsaver` 作为只读兼容别名。
- `save_all()` 未配置 saver 时的异常：旧行为抛 `ImportError`；集成后建议抛 `RuntimeError`（信息提示配置 `saver_path`），或保留一版 `ImportError` 兼容——待确认。
- `AcSaver`：保留 `get(url)`、`resource(rtype, rid)`、`get_saver(ac_obj)`、`VideoSaver/.../LiveSaver` 工厂；新增 `MemberSaver`、`serve()`/`shutdown()`、`sync_web_assets()`、`jobs`（若做网页下载）。
- `SaverConfig`（可选）：`root`、`assets_base_url`/`assets_path`、`ffmpeg`、`quality`、`with_comment`/`with_danmaku`、`workers` 等；也可继续通过 `Acer(**kwargs)` 传递。
- CLI：`python -m acfunsdk.saver download <url> -root <dir>`、`serve <root>`、`record-live`、`log-danmaku`；不再要求安装 `acsaver` 包。

### 3.4 acsaver 仓库静态化方案（建议）

- **移除 Python 业务代码**：`acsaver/*.py`、`pyproject.toml` 的包配置/CLI 入口等不再作为 Python 包发布；旧版本可保留 git 历史/tag 供参考。
- **静态资源布局**（建议）：
  - `assets/`：CSS/JS/图片/表情等（沿用现有 `assets` 分支内容）。
  - `templates/`：Jinja2 模板（从当前 `acsaver/templates` 迁入静态资源）。
  - `assets.map` / `assets.zip`（或新的 `manifest.json` + zip）：列出文件清单/校验和/版本，供 SDK 同步与校验。
  - `manifest.json`：`version`、`files`、`sha256`、`min_sdk_version`、入口页等。
- **分支建议**：保留 `assets` 分支作为构建产物/分发分支（现有 SDK 下载地址不变），`main` 放静态网页端源码与说明（不含 Python）；或把静态资源统一放 `main` 并提供 release 资产。需要确认采用哪种。
- **资源分发**：默认仍从 GitHub raw 下载（可配置镜像/本地路径/离线目录）；首次使用或版本变化时同步到 `<save_root>/assets/`（模板同步到 `<save_root>/templates/` 或缓存目录）；校验哈希，失败时可回退旧版本/本地目录。
- **网页端**：保留现有 `acsaver.js` 的列表/评论/播放器渲染与 `data.js`/`data/*.js` 数据格式；详情页继续用 Jinja2 模板渲染（由 SDK 完成）或后续逐步改为纯客户端渲染。

### 3.5 本地网页服务

- 用 Python 标准库 `ThreadingHTTPServer` + 自定义 Handler 替换 `CivetWeb.bat`/CivetWeb exe 依赖；默认只监听 `127.0.0.1`，端口可配置（默认建议 666 以延续旧地址，或自动选择空闲端口）。
- 必须支持 HTTP Range（mp4 拖动/播放）、正确 MIME、缓存控制；只允许访问 `<save_root>` 内文件，防止路径穿越；默认不开启目录列表。
- **如果做网页端下载（Phase 3）**：
  - API 草案：`GET /api/health`、`GET /api/config`（ffmpeg 是否可用、保存目录只读信息）、`GET /api/library`（可选）、`GET /api/jobs`、`POST /api/jobs`（`{url, quality, with_comment, with_danmaku, ...}`）、`GET /api/jobs/<id>`（状态/进度/错误）、`DELETE /api/jobs/<id>`（取消）；可选 SSE 推送进度。
  - 后端 `JobManager`：解析 URL → 选 Saver → 后台线程执行 `save_all` → 更新 `data.js`；记录状态/日志/结果；限制并发与磁盘占用。
  - 安全：仅本机监听；启动时生成随机 token 注入页面/要求请求头（防止其他本机进程/网页调用）；URL 仅允许 `acfun.cn` 域名；拒绝任意本地路径；不暴露 Cookie/配置敏感信息；CSRF/Origin 检查。
- 如果不做网页端下载：本地服务只提供静态浏览；下载通过 `save_all()`/CLI 完成。

## 4. 分阶段实施计划

### Phase 0：计划确认（当前）

- 产出：本计划文档；确认第 6 节待确认事项。
- 验收：用户确认范围（尤其是网页端是否触发下载、acsaver 静态仓库分支布局、可选依赖与目标版本）。

### Phase 1：核心保存逻辑迁入 acfunsdk

- 新建 `acfunsdk/saver/`，迁移 `AcSaver`、`SaverBase`、Video/Bangumi/Article/Moment/Live Saver、下载/弹幕/UBB/成员/索引工具与 Jinja2 渲染。
- 补齐 `MemberSaver`（或明确移除 `AcUp` 映射）；修复类级可变状态（`SaverBase.tasks`、`SaverLocal.__assets_check_times` 等）；移除 `acfunsdk-ws` 旧依赖，直播弹幕改用 `acfunsdk.ws.AcLiveDanmaku`。
- 将 `LiveSaver` 的 Windows `start cmd` 子进程逻辑改为跨平台后台线程/子进程（`sys.executable -m acfunsdk.saver ...` 或进程内任务），保留 `live_recorder` / `live_danmaku_logger` / `live_danmaku_log_to_json` 能力。
- 改造 `base.py`：移除 `acsaver` 包检测/导入；新增 `saver_path`、`acer.saver`，保留 `acsaver_path`/`acer.acsaver` 兼容别名；`AcDetail.save_all()`/`AcLiveUp.save_all()` 改走新 saver；懒加载；可选依赖 extra。
- 迁移/新增离线测试：假 Acer/页面对象 + 临时目录，覆盖保存布局、raw/图片/评论/弹幕/成员/索引、HTML 渲染、错误处理；验证 `import acfunsdk` 不加载 saver 重依赖；旧保存目录可读。
- 验收：文章/动态/视频/番剧/直播保存流程在离线夹具下通过；真实账号可做轻量文章/动态保存验证（不下载大视频）。

### Phase 2：acsaver 静态化 + 本地浏览服务

- 将模板迁入静态资源包；在 acsaver 仓库建立静态-only 结构（`templates/` + `assets/` + manifest/map/zip），移除 Python 包代码。
- SDK 实现静态资源同步：manifest 版本/哈希校验、缺失文件补齐/zip 回退、可配置 base URL/镜像/本地目录；模板从 `<save_root>/templates` 加载；兼容旧 `assets.map`/`assets.zip`。
- 实现内置本地 HTTP 服务（含 Range），替换 `CivetWeb.bat`；`acer.saver.serve()` / CLI `serve` 可用。
- 生成/渲染入口页（index/anime/feed）与详情页（video/article/moment/bangumi）；验证旧保存库在新网页端正常显示。
- 验收：全新保存目录可从静态资源包初始化并打开网页端；旧 acsaver 保存目录可直接浏览；本地服务无 404/路径穿越；ego 浏览器冒烟通过。

### Phase 3：网页端下载 API 与前端（待确认是否纳入）

- 实现 `JobManager` 与本地 JSON API（见 3.5）；前端增加下载表单、任务列表/进度、完成后刷新资料库；保留浏览页面。
- 安全加固与测试（token、Origin/CSRF、仅 acfun 域名、并发/路径校验）；网页端与 SDK 同源，无需跨域。
- 验收：在本地网页端提交链接→任务完成→新内容出现在网页端；安全测试通过；关闭服务后不残留后台线程/进程。

### Phase 4：文档、迁移与发布准备

- 更新 README、docs/api.md、docs/guide.md、docs/development.md、CHANGELOG：新 API、可选依赖、ffmpeg、静态资源来源、旧 acsaver 包迁移说明。
- 迁移指引：`from acsaver import AcSaver` → `from acfunsdk.saver import AcSaver` / `acer.saver`；旧 CLI → 新 CLI；旧 `acsaver_path` 仍兼容。
- CI：Python 3.10–3.14；可选依赖安装；无 ffmpeg 环境跳过视频/直播录制用例；ruff/mypy/offline tests/build+install smoke。
- 版本号与发布：确认目标版本；按约定打标签/推送/发布需另行确认（本分支不自动推送/打标签）。

## 5. 测试与验收矩阵

| 范围 | 测试方式 | 验收标准 |
| --- | --- | --- |
| 保存目录/数据索引 | 离线单测（fake acer/obj、tmp_path） | `data.js`、`data/*.js`、各类型目录结构符合旧格式 |
| 各类型 Saver | 离线单测 + 本地 mock HTTP | raw/图片/评论/弹幕/成员/HTML 生成正确；缺失/失败有明确错误 |
| 视频/直播录制 | 单测 mock ffmpeg；有 ffmpeg 时跑小样本 | 命令参数正确、备份线路重试、无 ffmpeg 时报错清晰；不阻塞主线程 |
| 静态资源同步 | 本地 HTTP 模拟 assets/manifest；离线目录 | 校验哈希、缺失补齐、失败回退；无网络时已缓存可用 |
| 本地 HTTP 服务 | 单测（路径穿越/Range/404/并发）+ ego 浏览器 | 页面/资源/视频可访问；只监听 127.0.0.1；安全用例通过 |
| 网页端下载 API（Phase 3） | 单测 + ego 浏览器 | 提交 URL→任务→完成→浏览；取消/失败/并发行为正确 |
| 兼容性 | 旧 acsaver 保存目录 fixture | 新网页端与 SDK 可读旧目录，`save_all`/`acsaver_path` 旧写法可用 |
| 包与导入 | `import acfunsdk` 不加载 saver 依赖；wheel 安装 | 核心安装轻量；`[saver]` extra 安装后可用；CI 3.10–3.14 |

## 6. 风险与待确认事项

1. **网页端是否触发下载**：若需要，必须由 SDK 提供本地 HTTP API/任务管理；请确认是否纳入本期（Phase 3）。
2. **acsaver 静态仓库布局**：是继续用 `assets` 分支作为分发、`main` 放静态源码，还是统一到 `main`/release 资产？模板是否也放静态仓库由 SDK 下载？
3. **模板归属**：模板放 acsaver 静态资源（推荐，符合“仅静态资源”）还是先随 acfunsdk 包分发？若放静态仓库，首次使用需要联网同步或提供本地离线目录。
4. **目标版本与兼容**：`acfunsdk` 0.10.0 尚未发布，saver 集成是并入 0.10.0 还是另发 0.11.0？`acsaver` PyPI 包是否停止更新/发布迁移提示？`save_all()` 未配置 saver 时抛 `RuntimeError` 还是保留 `ImportError`？
5. **可选依赖**：`jinja2`/`Pillow`/`filetype` 是否作为 `acfunsdk[saver]` extra；`rich`/`click` 是否保留或改为标准库；ffmpeg 作为外部可选依赖的提示/自动检测策略。
6. **静态资源下载源**：GitHub raw 在国内可能不稳定；是否需要镜像/自定义 base URL/GitHub Pages；版本锁定与离线缓存策略。
7. **直播录制/弹幕记录**：当前是 Windows cmd 子进程 + rich TUI；改为进程内后台任务、CLI 子进程还是保留独立窗口？直播录制可能长时间运行，需要明确停止/续录/日志轮转。
8. **合规与资源**：下载内容仅限用户有权保存的内容；注意站点条款、版权与磁盘占用；静态资源/模板/第三方 JS 的许可与署名保留。

## 7. 交付物

- `acfunsdk/saver/` 完整实现与测试；`Acer` 集成与兼容别名。
- acsaver 仓库静态化（模板 + assets + manifest），无 Python 包代码。
- 本地 HTTP 服务（浏览，可选下载 API）与 CLI。
- 更新后的 README / docs/api.md / docs/guide.md / docs/development.md / CHANGELOG 及迁移说明。
- 验证记录：离线测试、真实账号轻量保存、ego 浏览器冒烟、构建/安装冒烟。
