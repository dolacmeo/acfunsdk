# acfunsdk Saver 集成计划（develop-saver）

- 状态：**计划定稿 v3（已确认，待新会话实施）**
- 分支：`develop-saver`（基于已本地合并的 `main` @ `bad26c3`；`main` 未打标签、未推送）
- 日期：2026-12-30
- 参考项目：[dolaCmeo/acsaver](https://github.com/dolaCmeo/acsaver)
  - `main` @ `d917311`：旧 Python 包 `acsaver` 0.1.5
  - `assets` @ `951b6e4`：旧静态资源分支（仅保留历史参考）
- 版本策略：**暂不发版本**（不升版本号、不打标签、不推送、不发布 PyPI）

## 0. 已确认决策

| 项目 | 决定 |
| --- | --- |
| 网页端职责 | **只负责浏览**，不发起下载；下载/保存只通过 Python API 或 CLI |
| 前端形态 | `acsaver` 重新设计为**独立 npm 前端项目**，放弃 Jinja2/服务端模板/服务端渲染 |
| 前端技术栈 | **Vite + Vue 3 + TypeScript**（轻量静态 SPA） |
| acsaver 仓库布局 | `main` 放前端源码（npm）；构建产物发布到 `dist` 分支/Release（含 manifest）；旧 `assets` 分支只保留历史参考 |
| 旧保存库 | **不做运行时兼容**；提供独立的转换/迁移工具 |
| `save_all()` 未配置 saver | 抛 **`RuntimeError`**（不保留 `ImportError`） |
| 直播录制/弹幕记录 | 改为**后台线程/CLI 子进程**，不再弹 Windows cmd 窗口 |
| 版本/发布 | 暂不发版本；不升版本号、不打标签、不推送 |

## 1. 意图与范围

1. **下载/保存逻辑迁入 acfunsdk**：`AcSaver`、各类型 Saver、m3u8+ffmpeg 下载、弹幕转换、评论/成员数据、资料库 JSON 索引、本地 HTTP 服务、CLI 等由 SDK 原生提供，不再依赖独立 `acsaver` Python 包。
2. **acsaver 成为独立前端项目**：只包含 npm 前端工程与静态资源；由 SDK 同步/托管构建产物；不包含 Python 代码，不再使用 Jinja2 模板。
3. **网页端只浏览**：不实现网页端下载/任务 API/进度接口；下载保存由 Python API/CLI 完成。
4. **数据与展示解耦**：SDK 负责抓取/下载/保存媒体与原始数据，并生成前端可直接读取的版本化 JSON；页面路由、播放器、弹幕、评论等展示全部由独立前端完成。
5. **旧库迁移**：旧 `acsaver` 保存库不要求新 SDK/新前端直接读取；提供独立转换工具把旧目录迁移为新布局/新 JSON。
6. **暂不发版本**：先在 `develop-saver` 完成开发与验证；发布/推送/打标签需用户另行确认。

## 2. 旧实现调查（acsaver 0.1.5）

### 2.1 旧 Python 包能力清单

| 模块 | 现有能力 | 迁移处理 |
| --- | --- | --- |
| `saver.py`：`AcSaver`、`SaverLocal` | `get(url)` / `resource(rtype, rid)` / `get_saver(obj)`；创建保存目录；同步静态资源；生成入口页与 `CivetWeb.bat` | 保留 `AcSaver` 入口；删除入口页/Jinja/CivetWeb 逻辑；静态资源同步改为前端 `dist` 同步 |
| `utils/__init__.py`：`SaverBase` | 保存 raw JSON、封面/二维码、视频（m3u8+ffmpeg）、弹幕（json/DPlayer/ASS）、评论、成员、`update_js_data()` | 保留保存逻辑；删除 `_gen_html`/模板渲染；修复类级可变状态（`tasks = list()` 等）；补齐 `MemberSaver`（旧 `ac_saver_map` 有 `AcUp -> MemberSaver` 但无实现） |
| `video.py` / `bangumi.py` | 视频/番剧：raw、图片、逐 P/逐集视频、弹幕、评论、JS 索引 | 保留；视频/番剧下载依赖 ffmpeg/ffprobe |
| `article.py` / `moment.py` | 文章/动态：raw、图片、正文/UBB 转 HTML、评论、JS 索引 | 保留保存逻辑；UBB→HTML 可保留为数据预处理或交给前端 |
| `live.py`：`LiveSaver` | 直播：raw/二维码、成员数据、直播场次 raw/封面、ffmpeg 录制、弹幕记录、`gen_datas()` 弹幕日志转 json/DPlayer/ASS | 保留能力；去掉 Windows `start cmd`；改用 `acfunsdk.ws.AcLiveDanmaku`；录制/记录改为后台线程或 CLI 子进程 |
| `utils/utils.py` | 下载器（httpx、m3u8+ffmpeg）、JSON/JS 写入、缩略图/雪碧图、`danmaku2ass`/`danmaku2dplayer`、UBB→HTML、成员数据/头像、`saver_template`、`live_recorder`、`live_danmaku_logger`、`live_danmaku_log_to_json`、`update_js_data`、`create_http_server_bat` | 迁移所需工具；删除 Jinja/模板与 CivetWeb；`rich`/`click` 改用标准库（logging/argparse）；`Pillow` 仅雪碧图缩略图可选；`filetype` 可用 `mimetypes` 替代 |
| `templates/` | 旧网页端入口页与详情页（Jinja2） | **废弃**，由独立 Vue 前端替代 |
| `__main__.py` | Click CLI：`download`、`live_recorder`、`live_danmaku` | 改为 `python -m acfunsdk.saver ...`，标准库 argparse |
| `assets` 分支 | 旧 CSS/JS/图片/表情、`assets.map`、`assets.zip` | 仅保留历史参考；新前端自建静态资源（表情/图片按需迁移） |

### 2.2 acfunsdk 当前接入点

- `acfunsdk/base.py`：导入时检测 `acsaver` 包版本；`Acer(acsaver_path=已存在目录)` 时创建 `self.acsaver = AcSaver(...)`。
- `acfunsdk/page/utils.py`：`AcDetail.save_all()`；`acfunsdk/page/live.py`：`AcLiveUp.save_all()`。
- 文档（README / docs/api.md / docs/guide.md / docs/development.md）把 `acsaver` 描述为可选伴随包。
- WS 已集成（`acfunsdk.ws`），直播弹幕落盘直接使用 `acfunsdk.ws.AcLiveDanmaku`。
- `pyproject.toml` 当前不含 saver 依赖；本机 `.venv` 无 `jinja2`/`Pillow`/`rich`/`click`，ffmpeg 可用。

## 3. 目标架构

### 3.1 总体分层

```text
acfunsdk（Python 包，含 saver 子包）
├── 核心 HTTP / WS
└── acfunsdk.saver（懒加载）
    ├── AcSaver / SaverBase / 各类型 Saver
    ├── download：图片、m3u8+ffmpeg、弹幕转换、缩略图、评论、成员
    ├── library：生成/更新静态 JSON（资料库索引 + 详情）
    ├── migrate：旧 acsaver 保存库 → 新布局/新 JSON 的独立转换工具
    ├── server：本地只读 HTTP 服务（前端静态文件 + 数据 + 媒体，Range 支持）
    └── cli：python -m acfunsdk.saver download/serve/migrate/record-live/log-danmaku

保存目录 <save_root>/
├── web/           # acsaver 前端构建产物（index.html + assets/*）
├── data/          # SDK 生成的静态 JSON（index.json + 各内容详情）
├── video/ article/ moment/ bangumi/ live/ member/   # 媒体与原始数据

acsaver 仓库（独立 npm 前端项目，纯静态构建）
├── main：package.json / vite.config / src/ ...（前端源码）
├── dist 分支 / Release：构建产物 dist/ + manifest.json
└── 旧 assets 分支：仅历史参考

浏览器 → http://127.0.0.1:<port>/ → web/ 前端 → fetch data/*.json + 媒体
```

### 3.2 数据契约（SDK → 前端）

SDK 不生成 HTML；只写版本化 JSON + 媒体。建议 schema（实施时定稿并写 `docs/saver-data-contract.md`）：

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
  "raw": "video/4741185/data/4741185.json",
  "meta": { /* 前端展示所需字段 */ },
  "parts": [ { "index": 0, "title": "P1", "file": "video/4741185/4741185.mp4",
                "danmaku": "video/4741185/data/4741185.danmaku.json", "scenes": "..." } ],
  "comments": { "hot": [], "root": [], "sub": {} },
  "members": { "39088": { "name": "...", "avatar": "member/39088_avatar" } }
}
```

- 媒体路径相对 `<save_root>`；前端通过本地 HTTP 服务同源访问。
- 旧 `data.js` / `data/*.js` / 旧 HTML 不再生成；旧库通过独立迁移工具处理（见 3.7）。

### 3.3 acfunsdk.saver 模块（建议）

```text
acfunsdk/saver/
  __init__.py      # AcSaver 等公开导出（按需懒加载）
  core.py          # AcSaver、SaverLocal、SaverConfig
  base.py          # SaverBase（raw/图片/视频/弹幕/评论/成员/数据索引）
  video.py / bangumi.py / article.py / moment.py / live.py / member.py
  download.py      # downloader、m3u8_downloader、ffmpeg 检测、缩略图、danmaku 转换
  library.py       # index.json / 详情 JSON 生成
  migrate.py       # 旧 acsaver 保存库转换工具
  server.py        # 本地只读 HTTP 服务（SPA fallback + Range）
  cli.py           # python -m acfunsdk.saver ...
```

- **懒加载**：`import acfunsdk` 不导入 saver 子包；只有配置/访问 saver 时导入。
- **依赖**：不依赖 `jinja2`；`rich` → 标准库 `logging` + 可选进度回调；`click` → `argparse`；`Pillow` 仅雪碧图/场景缩略图可选（缺失时跳过）；`filetype` 可用 `mimetypes` 替代；`ffmpeg`/`ffprobe` 为视频下载/直播录制的外部可选依赖。
- 不再有 `_gen_html`/`saver_template`/入口页生成；`SaverBase` 只负责数据与媒体。
- `LiveSaver` 去掉 Windows `start cmd`；录制/弹幕记录改为后台线程或 `sys.executable -m acfunsdk.saver ...` 子进程；弹幕日志用 `acfunsdk.ws.AcLiveDanmaku`。

### 3.4 公开 API（草案）

```python
acer = Acer(saver_path=r'D:/acfun-save')      # 新参数；acsaver_path 保留为兼容别名
saver = acer.saver                            # 新属性；acer.acsaver 兼容别名
job = saver.get('https://www.acfun.cn/a/ac37416587')
job.save_all()
acer.saver.serve(host='127.0.0.1', port=666)  # 本地只读浏览（可选 background=True）

# 旧写法继续可用
acer = Acer(acsaver_path=r'D:/acfun-save')
video.save_all()
```

- `Acer(saver_path=...)`：目录不存在时自动创建；`acsaver_path` 兼容旧写法（已存在目录或同样自动创建，实施时定）。
- `Acer.saver`：仅配置保存目录时实例化；`Acer.acsaver` 只读兼容别名。
- `AcSaver`：保留 `get(url)`、`resource(rtype, rid)`、`get_saver(obj)`、各类型 Saver 工厂；补齐 `MemberSaver`；新增 `serve()`/`shutdown()`、`sync_web()`。
- CLI：`python -m acfunsdk.saver download <url> --root <dir> [--quality ...]`、`serve <root> [--port ...]`、`migrate <old_root> <new_root>`、`record-live`、`log-danmaku`。
- 可选配置：`web_path`（本地前端 `dist/` 目录，开发/离线）、`web_manifest_url`（默认 acsaver 分发）、`ffmpeg` 路径、`quality` 等。

### 3.5 acsaver：独立 npm 前端项目

- **技术栈（已定）**：**Vite + Vue 3 + TypeScript**；Vue Router 客户端路由；纯静态 SPA，无服务端渲染。
- **仓库布局（已定）**：`main` = 前端源码（npm 工程）；构建产物发布到 `dist` 分支/Release（`dist/` + `manifest.json`，含版本/文件/哈希）；旧 `assets` 分支只保留历史参考。
- **页面/功能**：
  - 资料库首页：按类型（视频/番剧/文章/动态/直播/成员）筛选、搜索、最近保存；
  - 视频/番剧详情：分 P/分集、播放器（HTML5 `<video>`，弹幕用 JSON 自绘或 DPlayer）、弹幕列表/开关、评论树、UP 主信息；
  - 文章/动态详情：正文/UBB 渲染、图片、评论；
  - 直播：录制场次列表、回放、弹幕日志；
  - 成员页：资料/头像/投稿（按需）。
- **构建与分发**：`npm run build` → `dist/`（index.html + 带 hash 的 assets）；SDK 默认按 manifest 同步到 `<save_root>/web/`；开发/离线可用 `web_path` 指向本地 `dist/`。
- **边界**：前端只读 `data/*.json` + 媒体；不发起下载、不写文件、不需要 token。

### 3.6 本地 HTTP 服务（只读浏览）

- 用标准库 `ThreadingHTTPServer` + 自定义 Handler 替代 `CivetWeb.bat`/CivetWeb 外部 exe。
- 默认只监听 `127.0.0.1`；端口可配置（默认建议 666 以延续旧地址，或自动选择）；支持 SPA fallback（非静态路径回退到 `web/index.html`）。
- 路由：`/` → `web/index.html`；`/assets/*` → `web/assets/*`；`/data/*` → `data/*`；内容媒体/图片按保存目录路径访问。
- 必须支持 HTTP Range（mp4 拖动/播放）、正确 MIME、缓存控制；禁止路径穿越；不开启目录列表；不提供任何下载/写入 API。

### 3.7 旧保存库转换工具（不做运行时兼容）

- **不要求**新 SDK/新前端直接读取旧 `acsaver` 目录；也不生成旧 HTML/`data.js`/`data/*.js`。
- 提供独立迁移命令：`python -m acfunsdk.saver migrate <old_root> <new_root> [--move] [--dry-run]`。
- 迁移内容：
  - 扫描旧目录 `video/`、`bangumi/`、`article/`、`moment/`、`live/`、`member/`；
  - 读取旧 `data.js` / `data/*.js`（`AcSaver`/`LOADED.*`）与各内容 `data/*.json` 原始数据；旧 HTML 忽略；
  - 生成新 `data/index.json` 与 `data/<type>/<id>.json`；媒体/图片/弹幕/评论/成员文件复制（或 `--move` 移动）到新目录；
  - 输出迁移报告（成功/跳过/缺失/未知项）；`--dry-run` 只报告不写入；重复运行幂等。
- 迁移工具不参与日常保存流程；旧库在新目录迁移完成后即可用新前端浏览。

### 3.8 `save_all()` 未配置 saver 时的异常（已确认）

- 旧实现抛 `ImportError("Depend on acsaver>=0.1.3...")`。
- **新实现抛 `RuntimeError`**：

```python
raise RuntimeError("未配置保存目录：请在 Acer(saver_path=...) 中设置 saver_path 后重试")
```

- 原因：集成后不存在缺包导入；`ImportError` 会误导安装已不存在的 `acsaver` 包；这是配置/状态错误，`acer.saver is None` 可直接判断。
- 不自动写当前目录；`acsaver_path` 旧配置写法仍兼容，仅异常类型变化；文档/迁移说明标注。

## 4. 分阶段实施计划

### Phase 0：计划确认（已完成）

- 本计划 v3 已确认；技术栈/仓库布局/旧库迁移/异常/直播后台化/暂不发版本均已定。

### Phase 1：保存核心迁入 acfunsdk + 新数据契约

- 新建 `acfunsdk/saver/`，迁移 `AcSaver`、`SaverBase`、Video/Bangumi/Article/Moment/Live Saver、下载/弹幕/UBB/成员/索引工具；补齐 `MemberSaver`；修复类级可变状态、`acfunsdk-ws` 依赖、Windows `start cmd` 直播逻辑。
- 删除 Jinja/HTML 生成路径：Saver 只保存媒体/原始数据并输出 `data/index.json` + `data/<type>/<id>.json`；定义并文档化数据契约。
- 改造 `base.py`：移除 `acsaver` 包检测；新增 `saver_path`/`acer.saver`，保留 `acsaver_path`/`acer.acsaver`；`save_all()` 改走新 saver；`RuntimeError` 语义；懒加载；移除 `jinja2`/`rich`/`click` 依赖（Pillow 可选）。
- 实现独立 `migrate` 转换工具（旧 acsaver 保存库 → 新布局/新 JSON），带 `--dry-run`/`--move`/报告。
- 测试：离线 fake acer/obj + tmp_path，覆盖保存布局、raw/图片/视频/弹幕/评论/成员、数据 JSON、迁移工具、无 saver 异常、`import acfunsdk` 懒加载。
- 验收：真实账号轻量保存（文章/动态）生成新数据；旧库样本可迁移并在新前端打开；无 ffmpeg 时文章/动态可用、视频给出明确错误。

### Phase 2：本地只读浏览服务

- 实现 `server.py`：静态前端（`web/`）+ 数据（`data/`）+ 媒体，SPA fallback、Range、MIME、路径安全；替换 CivetWeb。
- 实现前端构建产物同步：`web_manifest_url`（默认 acsaver 分发）或 `web_path` 本地目录；manifest 版本/哈希校验、缺失补齐/zip 回退；支持离线。
- CLI `serve` / `acer.saver.serve()`；可选 `background=True` + `shutdown()`。
- 验收：本地服务在浏览器可打开前端并读取 JSON/媒体；视频 Range 可播放/拖动；无路径穿越；不监听非本机地址。

### Phase 3：acsaver 独立前端项目（另一个仓库）

- 在 acsaver 仓库新建 Vite + Vue 3 + TypeScript 前端工程：资料库、视频/番剧播放与弹幕、文章/动态、评论、直播回放、成员页；读取 `data/*.json` 契约。
- 实现构建/版本/分发（`dist` 分支/Release + manifest）；与 SDK 联调；旧静态资源（表情/图片）按需迁移。
- 用本地服务 + 浏览器（ego）做冒烟：首页/详情/播放器/弹幕/评论/图片加载；检查 404/路径/数据契约兼容。
- 验收：新前端完全脱离 Jinja/服务端渲染，能浏览 SDK 生成的新数据；迁移后的旧库可浏览。

### Phase 4：文档、迁移与验证（暂不发布）

- 更新 README / docs/api.md / docs/guide.md / docs/development.md / CHANGELOG：新 API、数据契约、前端仓库、旧 acsaver 包/CLI 迁移、`save_all()` 异常变化。
- CI：Python 3.10–3.14；无 ffmpeg/无 Pillow 环境跳过相关用例；ruff/mypy/offline tests/build+install smoke。
- 验证记录：离线测试、真实账号轻量保存、旧库迁移、ego 浏览器冒烟。
- **暂不发版本**：不升版本号、不打标签、不推送、不发布；等用户另行决定。

## 5. 测试与验收矩阵

| 范围 | 测试方式 | 验收标准 |
| --- | --- | --- |
| 保存目录/数据契约 | 离线单测（fake acer/obj、tmp_path） | `data/index.json`、`data/<type>/<id>.json` 符合 schema；媒体/raw 文件位置正确 |
| 各类型 Saver | 离线单测 + 本地 mock HTTP | 视频/番剧/文章/动态/直播/成员保存正确；缺 ffmpeg/图片失败有明确错误 |
| 旧库迁移 | 旧 acsaver 目录 fixture + `migrate` | 旧目录可转换为新布局/新 JSON；报告完整；`--dry-run` 不写入；可重复执行 |
| 本地 HTTP 服务 | 单测（Range/SPA fallback/路径穿越/404/并发）+ ego 浏览器 | 前端/数据/媒体可访问；只监听 127.0.0.1；安全用例通过 |
| 独立前端 | npm build + 本地服务 + ego 浏览器 | 页面/路由/播放器/弹幕/评论/图片正常；只依赖 JSON 契约 |
| 包与导入 | `import acfunsdk` 不加载 saver 依赖；wheel 安装 | 核心安装轻量；saver 依赖按需；CI 3.10–3.14 |

## 6. 实施时再定的小项（不阻塞开始）

- 数据契约具体字段名/分页结构；播放器用 HTML5 原生还是 DPlayer；弹幕渲染细节；
- `Acer(saver_path=...)` 不存在目录时自动创建；`acsaver_path` 是否同样自动创建；
- `migrate` 默认复制还是硬链接媒体；是否支持就地迁移；
- 直播录制/弹幕记录的 CLI 参数、停止方式、日志/进度输出格式；
- 前端视觉风格/主题（沿用旧 A 站风格或全新设计）、静态资源（表情/图片）迁移清单；
- 静态分发 manifest 字段与默认 URL（GitHub `dist` 分支/Release/镜像）。

## 7. 交付物

- `acfunsdk/saver/` 完整实现、数据契约文档、迁移工具与离线测试；`Acer` 集成与兼容别名。
- 本地只读静态 HTTP 服务 + CLI（download/serve/migrate/record-live/log-danmaku）。
- acsaver 独立 npm 前端工程（Vite + Vue 3 + TS、构建/静态分发）及与 SDK 的联调验证。
- 文档更新与迁移说明；**暂不发版本、不打标签、不推送**。

## 8. 给新会话的起点

- 仓库：`C:\Projects\acfunsdk`，分支 `develop-saver`，本计划文档：`docs/plans/20261230-saver-integration.md`。
- `main` 已在本地合并 `develop-ws`（`bad26c3`，未推送/未打标签）；`develop-ws` 保留在 `fa85fe4`。
- 先做 Phase 1：新建 `acfunsdk/saver/`、迁移旧 acsaver 保存逻辑、定义数据契约、改造 `Acer`/`save_all()`、实现 `migrate` 工具与测试；之后再进入 Phase 2/3。
- 全程遵守：暂不发版本、不推送、不打标签；除非用户明确指示。
