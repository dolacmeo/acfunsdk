# acfunsdk 开发与测试指南

> 适用版本：`0.10.0` · 要求 Python >= 3.11.5（支持至 3.14） · 包管理使用 [uv](https://docs.astral.sh/uv/)。

本文介绍项目结构、本地开发环境、测试分类与运行方式、CI、代码约定、发布流程与已知限制。使用说明见 [guide.md](guide.md)，完整 API 见 [api.md](api.md)。

## 目录

- [1. 项目结构](#1-项目结构)
- [2. 本地开发](#2-本地开发)
- [3. 测试分类与运行](#3-测试分类与运行)
- [4. CI](#4-ci)
- [5. 代码约定](#5-代码约定)
- [6. 发布流程](#6-发布流程)
- [7. 已知限制](#7-已知限制)

---

## 1. 项目结构

```text
acfunsdk/
├── .github/workflows/ci.yml     # GitHub Actions：lint（ruff + mypy）+ 离线测试 + 构建
├── .github/workflows/publish.yml # GitHub Actions：PyPI 发布（trusted publishing / API token）
├── .gitignore                   # 忽略 *.cookies、.venv、缓存、dist 等
├── .python-version              # 3.12
├── CHANGELOG.md                 # Keep a Changelog 格式的变更记录
├── LICENSE                      # MIT
├── README.md                    # 项目总览与快速上手
├── pyproject.toml               # 构建（hatchling）、依赖、pytest/ruff/mypy 配置
├── requirements.txt             # pip 兼容的运行时依赖简表
├── uv.lock                      # uv 锁文件
├── acfunsdk/
│   ├── __init__.py              # 仅导出 Acer、AsyncAcer
│   ├── base.py                  # Acer：HTTP 客户端、请求重试、登录/Cookie、账号接口
│   ├── async_api.py             # AsyncAcer：基于 httpx.AsyncClient 的异步入口
│   ├── exceptions.py            # 异常类与 need_login / not_404 装饰器
│   ├── constants.py             # resource_type_map / routes_type_map 等映射
│   ├── source.py                # AcSource：域名、路由、接口、频道数据等静态配置
│   ├── app/                     # AcFun App 接口（client.py：匿名只读 P0/P1 + 登录态只读查询，随 wheel 发布）
│   ├── ws/                      # WebSocket 子包（直播事件流、私信、Reader、协议编解码）
│   │   ├── __init__.py          # 导出 AcLiveRoom/AcIM/LiveEvent/IMEvent 等
│   │   ├── live.py              # AcLiveRoom/AcLiveScreen/AcLiveDanmaku
│   │   ├── im.py                # AcIM/IMEvent
│   │   ├── reader.py            # AcLiveReader 格式化
│   │   ├── connection.py        # WebSocket 连接/注册/请求响应
│   │   ├── codec.py             # 帧/AES/Protobuf
│   │   └── _proto/              # 由 scripts/gen_ws_protos.py 生成的 pb2
│   └── page/
│       ├── __init__.py          # AcFun 对象工厂与 URL 路由（get/resource/各 AcXxx 工厂）
│       ├── utils.py             # AcDetail、VideoItem、B64s、解析与字符串工具
│       ├── video.py             # AcVideo
│       ├── article.py           # AcArticle、AcWen
│       ├── album.py             # AcAlbum
│       ├── bangumi.py           # AcBangumi、AcBangumiList
│       ├── member.py            # AcUp
│       ├── moment.py            # AcMoment、MyMoment
│       ├── live.py              # AcLive、AcLiveUp、LiveItem
│       ├── comment.py           # AcComment、Comment
│       ├── danmaku.py           # AcDanmaku、Danmaku
│       ├── index.py             # AcIndex、AcPagelet
│       ├── channel.py           # AcChannel、ChannelBlock、BlockContent
│       ├── search.py            # AcSearch
│       ├── rank.py              # AcRank
│       ├── doodle.py            # AcDoodle
│       ├── extra.py             # AcLink、AcImage、AcHelp、AcInfo、AcReport、AcAcademy、AcDownload、AcLab、AcScreeningRoom
│       ├── message.py           # MyMessage、Message、ReplyMsg、LikeMsg、AtMsg、GiftMsg、NoticeMsg、SystemMsg
│       └── acer.py              # MyFansClub、MyFollow、MyFavourite、MyAlbum、MyContribute、MyDanmaku、BananaMall
├── protos/                      # 最新 AcFunDanmaku v3.0.0 的 493 个 .proto 源文件（不进入 wheel，进入 sdist）
├── scripts/gen_ws_protos.py     # 重新生成 acfunsdk/ws/_proto 的脚本
├── docs/
│   ├── guide.md                 # 使用指南
│   ├── api.md                   # API 参考
│   ├── ws-style-guide.md        # WS 代码风格与模板
│   ├── plans/                   # 实施计划与复盘
│   └── development.md           # 本文
├── examples/
│   └── acer_demo.py             # 示例脚本（会访问真实站点）
└── tests/
    ├── __init__.py
    ├── conftest.py              # fixtures：访客/登录 acer、Cookie 路径与环境变量
    ├── demo_urls.py             # 访客集成测试的 URL 列表（与 examples/acer_demo.py 对齐）
    ├── ws_helpers.py            # WS 离线测试夹具（FakeServer/FakeTransport、下行帧构造）
    ├── test_offline.py          # 离线单元测试（MockTransport / monkeypatch）
    ├── test_async.py            # 离线异步测试（MockTransport）
    ├── test_acer_core.py        # Acer 核心离线测试（请求层、Cookie、登录/登出）
    ├── test_api_offline.py      # page/acer.py 个人中心模块离线测试
    ├── test_extra_offline.py    # page/extra.py 离线测试
    ├── test_live_offline.py     # page/live.py 离线测试
    ├── test_review_fixes.py     # 审查回归测试（历史问题修复）
    ├── test_app_offline.py      # acfunsdk/app 匿名与登录态只读接口离线测试
    ├── test_app_login_offline.py # Web/App 统一登录与 v2 Cookie 离线测试
    ├── test_index_dom.py        # 首页 pagelet 单元测试 + 可选集成测试
    ├── test_acer_visitor.py     # 访客集成测试（需外网）
    ├── test_acer_authenticated.py # 登录集成测试（需 Cookie，含签到写操作）
    ├── test_source_urls.py      # AcSource 地址可达性探测（HTTP + WSS）
    ├── test_ws_codec.py         # WS 编解码离线测试
    ├── test_ws_live.py          # 直播 WebSocket 离线测试
    ├── test_ws_im.py            # 私信 WebSocket 离线测试
    ├── test_ws_fixes.py         # WS 审查修复回归（连接层/编解码/直播/IM/兼容层，离线）
    ├── test_ws_api.py           # WS 与现有 SDK 公共入口集成（离线）
    ├── test_ws_style.py         # WS 风格/模块约定/懒加载测试
    └── test_ws_integration.py   # 真实直播 WS 集成测试（默认跳过，需显式开启）
```

打包说明：`pyproject.toml` 使用 `hatchling` 构建。`[tool.hatch.build.targets.wheel] packages = ["acfunsdk"]` 决定 wheel 只包含 `acfunsdk/` 包，因此根目录的 `protos/` 不会进入 wheel，`acfunsdk/ws/_proto` 生成代码随包发布；`[tool.hatch.build] exclude` 只有 `acfunsdk/src` 一项，`acfunsdk/app` 随 wheel 发布。sdist 默认包含仓库中的源文件，其中包含 `protos/` 下全部 493 个 `.proto` 以及 `acfunsdk/ws/_proto` 生成代码。

---

## 2. 本地开发

### 2.1 环境准备

- 系统 Python 3.12（`.python-version` 固定为 `3.12`，最低支持 3.11.5）；没有解释器时先执行 `uv python install 3.12`。
- 安装 [uv](https://docs.astral.sh/uv/) 后，在仓库根目录同步环境：

```shell
uv sync --all-groups
```

`pyproject.toml` 的 `[dependency-groups] dev` 包含 `pytest>=9.2.0` 与 `grpcio-tools==1.86.1`（重新生成 `acfunsdk/ws/_proto` 时由 `scripts/gen_ws_protos.py` 使用）；`--all-groups` 会一并安装开发依赖。若只需要运行时代码，`uv sync` 也可用。

### 2.2 运行示例

```shell
uv run python examples/acer_demo.py
```

示例会创建访客 `Acer()` 并访问真实 AcFun 站点。Windows 控制台为 GBK 时，如遇中文/emoji 输出 `UnicodeEncodeError`，可先设置 `PYTHONIOENCODING=utf-8` 或在脚本中 `sys.stdout.reconfigure(encoding='utf-8', errors='replace')`。

### 2.3 测试

```shell
# 离线单元测试（不访问网络，适合 CI）
uv run pytest -m "not integration"

# 仅访客 / 公开 URL（需外网）
uv run pytest -m "not requires_cookies"

# 全量（需已配置登录 Cookie，见 3.4；包含签到写操作用例）
uv run pytest

# 全量但不执行账号写操作（跳过 writes_account_state）
uv run pytest -m "not writes_account_state"
```

测试分类、标记与环境变量见[第 3 节](#3-测试分类与运行)。

### 2.4 代码检查（ruff + mypy）

```shell
uv sync --all-groups
uv pip install "ruff==0.17.8" "mypy==2.5.0"

# 与 CI 一致
uv run ruff check acfunsdk tests examples
uv run python -m mypy
```

CI 的 `lint` job 会先安装项目依赖（`python -m pip install -e .`），再使用固定版本的 `ruff==0.17.8` 与 `mypy==2.5.0` 检查；本地可用 `uv` 按上面命令复现。

- `ruff` 配置：`target-version = "py311"`，`select = ["F", "E9", "B"]`，`ignore = ["E501"]`（不限制行宽）；`extend-exclude` 排除生成的 `acfunsdk/ws/_proto` 与 `protos`。
- `mypy` 配置在 `pyproject.toml` 的 `[tool.mypy]`，检查文件清单见 `files`。`ignore_missing_imports = true` 只用于没有类型信息的第三方库，因此**必须在安装项目依赖的环境中运行 mypy**（否则 `httpx`、`bs4`、`lxml` 等会被当作 `Any`，出现“假绿”）。ruff 与 mypy 均未列入 dev 依赖，CI 与本地按上面的固定版本安装。

### 2.5 构建

```shell
uv build
```

产物输出到 `dist/`（sdist 与 wheel）。构建前请确认版本号、依赖与 `CHANGELOG.md` 已更新（见[第 6 节](#6-发布流程)）。

---

## 3. 测试分类与运行

### 3.1 pytest 标记

标记定义在 `pyproject.toml` 的 `[tool.pytest.ini_options]`：

| 标记 | 含义 |
| --- | --- |
| `integration` | 访问真实 AcFun HTTP 接口 |
| `requires_cookies` | 需要环境变量 `ACFUNSDK_TEST_LOADING` 及对应的 `.cookies` 文件 |
| `writes_account_state` | 可能执行签到等账号侧写操作 |
| `source_urls` | 探测 `AcSource` 中的 HTTP(S)/WSS 端点（需要网络） |

### 3.2 测试文件分类

| 文件 | 标记 | 是否联网 | 覆盖内容 |
| --- | --- | --- | --- |
| `tests/test_offline.py` | 无 | 否 | 离线单元测试：`AcFun.get()` 路由（移动端分享、多 P、query/fragment、番剧后缀）、`resource()`、`get_async()` 包装、`data` 预填、解析失败抛 `WabbyWabbo`、`AcReport` 参数校验、消息对象、`AcDoodle`、`AcPagelet` 容错、涂鸦短链不自动跟随、`_request` 重试退避、类级默认值隔离等 |
| `tests/test_async.py` | 无 | 否 | 离线异步测试：`Acer.get_async()` 不阻塞事件循环、`AsyncAcer` 的 `get`/`video`/`comment`/`danmaku`/`close`、`page_text`/`page_obj`/`pagelets` 填充、弹幕分页、移动端分享链接归一化 |
| `tests/test_acer_core.py` | 无 | 否 | Acer 核心：`_from_parts`、`_request`（重试/429/Retry-After/异常映射）、`update_token`、`loading`/`login`/`logout`、`_get_personal`、账号辅助方法 |
| `tests/test_api_offline.py` | 无 | 否 | `page/acer.py` 各个人中心模块（MyFansClub/MyFollow/MyFavourite/MyAlbum/MyContribute/MyDanmaku/BananaMall） |
| `tests/test_extra_offline.py` | 无 | 否 | `page/extra.py`：AcDownload、AcHelp、AcReport、AcAcademy、AcLab、AcScreeningRoom |
| `tests/test_live_offline.py` | 无 | 否 | `page/live.py`：AcLive、LiveItem、AcLiveUp 的列表/加载/互动方法 |
| `tests/test_review_fixes.py` | 无 | 否 | 审查回归：logout 配置保留、评论/楼层分页边界、收藏/关注登录校验、番剧举报、频道媒体类型、异步弹幕回退等 |
| `tests/test_index_dom.py` | 前两条无；后两条 `integration`（`test_acindex_get_when_logged_in` 另加 `requires_cookies`） | 部分 | `AcPagelet` DOM/bigPipe 容错单元测试 + 可选首页集成测试 |
| `tests/test_acer_visitor.py` | `integration` | 是 | 访客初始化（`client`、`did`、`tokens`、`is_logined=False`、账号模块为 `None`）；遍历 `tests/demo_urls.py` 中全部公开 URL，断言 `get()` 非空、`is_404` 为假且 `repr()` 可用 |
| `tests/test_acer_authenticated.py` | `integration` + `requires_cookies`；`test_signin_idempotent_or_success` 另加 `writes_account_state` | 是 | 登录后 `client`/`did`/`tokens`、账号模块类型、`signin()`（账号写操作）、`acoin()` 返回结构 |
| `tests/test_source_urls.py` | `integration` + `source_urls` | 是 | 对 `AcSource.routes` / `apis` / `app_apis` / `domains` / 静态资源 URL 做 HTTP 可达性探测，对 `websocket_links` 做 TLS 握手 |
| `tests/test_ws_codec.py` | 无 | 否 | WS 编解码离线测试：帧头、AES、Protobuf、直播信号解析、gzip 限制等（使用 `tests/ws_helpers.py` 的假服务端与下行帧） |
| `tests/test_ws_live.py` | 无 | 否 | 直播 WebSocket 离线测试：注册/进房/心跳/重连、事件队列、`AcLiveReader`、旧版兼容封装 |
| `tests/test_ws_im.py` | 无 | 否 | 私信 WebSocket 离线测试：会话列表、拉取旧消息、发送文本/图片、推送事件 |
| `tests/test_ws_fixes.py` | 无 | 否 | WS 审查修复回归：连接层、编解码、直播状态机、IM、旧版兼容层 |
| `tests/test_ws_api.py` | 无 | 否 | WS 与现有 SDK 公共入口的集成（离线）：`AcLiveUp.watch()`、`AcLiveRoom`、`AcIM` 等入口 |
| `tests/test_ws_style.py` | 无 | 否 | WS 模块风格与约定（AST 扫描模块 docstring/`__author__`/future import、库代码无 `print`、不依赖 `acfunsdk.base`/`page`）、`__all__` 公共类与方法 docstring、懒加载 |
| `tests/test_ws_integration.py` | `integration`（默认 skip，需 `ACFUNSDK_TEST_WS_INTEGRATION=1`） | 是 | 真实直播 WS：连接直播间、接收 action/state 事件并关闭 |

说明：`tests/demo_urls.py` 只供 pytest parametrize 使用，其中的 URL 与 `examples/acer_demo.py` 各条 `acer.get(...)` 保持一致；修改时请两边同步。

### 3.3 环境变量

| 变量 | 作用 | 取值/默认 |
| --- | --- | --- |
| `ACFUNSDK_TEST_LOADING` | 登录测试的 Cookie 用户名（与 `Acer(loading=...)` 一致，对应文件 `<该字符串>.cookies`） | 未设置时 `requires_cookies` 用例跳过 |
| `ACFUNSDK_TEST_COOKIE_DIR` | 存放 `<ACFUNSDK_TEST_LOADING>.cookies` 的目录 | 默认 `tests/` |
| `ACFUNSDK_SKIP_SOURCE_URLS` | 设为 `1` / `true` / `yes`（忽略大小写与首尾空白）时跳过 `tests/test_source_urls.py` 全部用例 | 默认不跳过 |
| `ACFUNSDK_SOURCE_URL_TIMEOUT` | `test_source_urls.py` 单次请求超时（秒），同时用于 WSS TLS 握手 | 默认 `20` |
| `ACFUNSDK_TEST_WS_INTEGRATION` | 设为 `1` / `true` / `yes`（忽略大小写与首尾空白）时运行 `tests/test_ws_integration.py` 的真实直播 WS 用例 | 未设置时该用例跳过 |
| `ACFUNSDK_TEST_LIVE_UID` | 可选：真实 WS 集成测试使用的直播间 UP 主 uid；不设置时从直播列表自动挑选 | 默认不指定 |

PowerShell（Windows）示例：

```powershell
$env:ACFUNSDK_TEST_LOADING = "your_username"
$env:ACFUNSDK_TEST_COOKIE_DIR = "C:\path\to\cookies"
$env:ACFUNSDK_SKIP_SOURCE_URLS = "1"
$env:ACFUNSDK_SOURCE_URL_TIMEOUT = "30"
uv run pytest
```

Bash（Linux / macOS）示例：

```bash
export ACFUNSDK_TEST_LOADING=your_username
export ACFUNSDK_TEST_COOKIE_DIR=/path/to/cookies
export ACFUNSDK_SKIP_SOURCE_URLS=1
export ACFUNSDK_SOURCE_URL_TIMEOUT=30
uv run pytest
```

真实直播 WS 集成测试默认跳过；需要联网验证时显式设置 `ACFUNSDK_TEST_WS_INTEGRATION=1`（可用 `ACFUNSDK_TEST_LIVE_UID` 指定直播间）。

### 3.4 登录态测试与 conftest fixtures

`tests/conftest.py` 提供：

| fixture | 说明 |
| --- | --- |
| `acfun_loading_username` | 读取 `ACFUNSDK_TEST_LOADING` |
| `acfun_cookie_dir` | 读取 `ACFUNSDK_TEST_COOKIE_DIR` 并 `resolve()`；未设置时返回 `tests/` 目录 |
| `acfun_authenticated_username` | 校验环境变量与 `<cookie_dir>/<username>.cookies` 存在，否则 `pytest.skip(...)` |
| `acer_visitor` | 返回 `Acer()`（会访问真实站点） |
| `acer_logged_in` | 临时 `chdir` 到 Cookie 目录后返回 `Acer(loading=username)`；若抛出 `AssertionError` 或 `WabbyWabbo`（Cookie 过期/无效）则 `pytest.skip` |

因此，未配置 `ACFUNSDK_TEST_LOADING` 或 Cookie 文件缺失/失效时，登录相关用例会被**跳过**而不是失败。注意：全量运行 `uv run pytest` 时 `test_signin_idempotent_or_success` 会对登录账号执行签到（标记为 `writes_account_state`）；不想触发账号写操作时请使用 `uv run pytest -m "not writes_account_state"`。

### 3.5 AcSource 地址探测（test_source_urls.py）

- 探测对象：`AcSource.routes`（其中与 `tests/demo_urls.py` 同名的 key 使用完整示例 URL）、`AcSource.apis`、`AcSource.app_apis`、`AcSource.domains`、静态资源（`Weixin_qrcode_img`、`ico`、`logo`、`login_bg`、`danmaku_bg`）以及 `AcSource.websocket_links`。
- HTTP 探测：使用与 SDK 相同的 `AcSource.header`；优先 `HEAD`，若抛 `httpx.HTTPError` 或返回 405/501 则改用 `GET`；遇到 502/503/504 会等待 1.5 秒重试一次；状态码 `< 500` 即视为可达（4xx 说明主机与路径可达）。
- 特例：`apis:im_image_upload` 允许返回 500；`apis:doodle_comment`、`app_apis:safetyid`、`domains:app_cdn` 在简单探测下常返回 502，遇到 502 时记为 **xfail**，不导致套件失败。
- WSS 探测：对 `websocket_links` 的 host/port 做 TLS 握手（`ssl.create_default_context()`）。

```shell
# 只跑 AcSource 探测（约 200+ 条 HTTP + 若干 WSS）
uv run pytest tests/test_source_urls.py -m integration

# 按标记筛选
uv run pytest -m source_urls

# 查看通过 / xfail 等摘要（含 xfail 原因）
uv run pytest tests/test_source_urls.py -m integration -ra --tb=no -q

# 无网络时跳过整个文件
$env:ACFUNSDK_SKIP_SOURCE_URLS = "1"
uv run pytest tests/test_source_urls.py -m integration
```

---

## 4. CI

工作流文件：`.github/workflows/ci.yml`，触发条件为 `push` 与 `pull_request`，包含三个 job（另有 `.github/workflows/publish.yml` 负责发布，见[第 6 节](#6-发布流程)）：

| job | 运行环境 | 步骤 |
| --- | --- | --- |
| `lint` | `ubuntu-latest`，Python 3.12 | `actions/checkout@v4` → `actions/setup-python@v5`（`python-version: "3.12"`）→ `python -m pip install -e . "ruff==0.17.8" "mypy==2.5.0"` → `ruff check acfunsdk tests examples` → `python -m mypy` |
| `test` | `ubuntu-latest`，Python 矩阵 `3.11`–`3.14`，环境变量 `ACFUNSDK_SKIP_SOURCE_URLS="1"` | `actions/checkout@v4` → `actions/setup-python@v5`（`python-version: ${{ matrix.python-version }}`）→ `python -m pip install -e . pytest` → `python -m pytest tests -m "not integration" -q` |
| `build` | `ubuntu-latest`，Python 矩阵 `3.11`–`3.14` | `actions/checkout@v4` → `actions/setup-python@v5`（`python-version: ${{ matrix.python-version }}`）→ `python -m pip install build` → `python -m build` → 在临时 venv 安装 `dist/*.whl` 并 `import acfunsdk, acfunsdk.ws` 冒烟 |

要点：

- `test` job 仅运行离线测试（`-m "not integration"`），并显式设置 `ACFUNSDK_SKIP_SOURCE_URLS=1` 作为双保险；不会访问外网，也不会触发登录 Cookie 或账号写操作。
- `lint` job 先 `pip install -e .` 安装项目依赖，再运行固定版本的 `ruff==0.17.8` 与 `mypy==2.5.0`；这样 mypy 能读到第三方库的真实类型，而不是因 `ignore_missing_imports` 全部退化为 `Any`（假绿）。
- `test` job 通过 `pip install -e . pytest` 安装可编辑包与 pytest；`build` job 在 3.11–3.14 矩阵上分别构建 sdist/wheel 并冒烟导入 wheel。
- 若新增运行时依赖，请同步更新 `pyproject.toml` 的 `dependencies` 与 `requirements.txt`；若新增测试文件，确保离线用例不标记 `integration`，以便被 CI 覆盖。

---

## 5. 代码约定

### 5.1 统一请求入口 `Acer._request`

```python
Acer._request(method: str, url: str, **kwargs) -> httpx.Response
```

所有业务网络请求都应经过 `acer._request()`（`Acer` 与页面对象都持有 `acer`），不要在新代码中直接调用 `httpx.get/post`。其行为：

- `method` 统一转大写；GET 走 `client.get`，POST 走 `client.post`，其他方法走 `client.request`。
- **仅 GET 重试**：`retries = max(int(self.retries or 0), 0)`，POST 与其他方法的 `retries` 恒为 0。总尝试次数为 `retries + 1`。
- 触发重试的情况：`httpx.TimeoutException`、`httpx.ConnectError`、其他 `httpx.HTTPError`，以及 GET 收到 `status_code >= 500`（5xx 仅在还有剩余尝试时重试）。退避时间为 `min(0.5 * (attempt + 1), 2.0)` 秒。
- 重试耗尽后映射为 `AcExploded`：超时为 `网络请求超时: {url}`，连接错误为 `网络连接失败: {url}`，其他为 `网络请求失败: {url} ({last_exc})`；异常对象的 `url` 属性为请求地址。
- `_request()` **不会因非 2xx 状态码自动抛异常**，而是返回 `httpx.Response`，由调用方决定：例如 `_get_personal()` 对 app 页/token/personalInfo 的非 200 抛带 `status_code` 的 `AcExploded`；`AcDetail.loading()` 把非 2xx 记为 `is_404=True`；接口 JSON 的 `result` 非预期通常抛 `WabbyWabbo`。
- 现有例外：`AcHelp`、`AcReport`、`AcAcademy` 的静态方法保留直接 `httpx.post(..., timeout=10)`，因此不继承 `Acer` 的代理/重试配置；测试代码使用 `httpx.MockTransport`。

测试 `tests/test_offline.py::test_request_retry_backoff` 覆盖了 GET 重试退避行为。

### 5.2 `data` 预填参数与无网络构造

内容对象支持用已有数据构造，避免在列表/搜索/排行场景重复请求：

- `AcDetail.__init__(acer, rtype, rid, data=None)`：当 `data is not None` 时直接 `self.raw_data = data` 并 `_bind_funcs()`，**跳过 `loading()` 与 `loading_more()`**，`page_text`/`page_obj` 保持 `None`、`pagelets` 为空列表。适用于 `AcVideo`、`AcArticle`、`AcAlbum`、`AcBangumi`、`AcMoment`；工厂方法 `AcFun.AcVideo(ac_num, data)` 等透传该参数。
- `data` 必须符合各对象属性读取的结构，例如 `AcVideo` 期望 `title`、`user`、`videoList` 等；`AcAlbum` 期望 `albumInfo`；`AcBangumi` 期望 `{'data': ..., 'list': ...}`；`AcArticle` 期望 `title`/`contentTitle`、`user`；`AcMoment` 期望 `replaceUbbText`、`user`。
- `AcLiveUp(acer, uid, data=None)`：传入 `data` 时直接作为 `raw_data` 并跳过 `loading()`（`live` 为 `None`、`report_data` 为空）；`AcUp` 为惰性 property，首次访问 `AcUp`/`up()` 才请求 `userInfo`；`title` 在未加载 `live` 时返回预填的标题。
- `AcUp(acer, uid, up_data=None)`：`up_data` 仅作为初始 `raw_data`，传入时**不再请求 `userInfo` 接口**；不传时构造即请求。
- `AcDetail._ensure_loaded()`：`data` 预填对象在调用需要完整页面的方法（`AcVideo.video()`、`AcBangumi.video()`、`AcArticle.recommends()`）时自动 `loading()` 补拉页面。
- `AcComment(acer, rtype, rid, main=None)`：传入 `main` 可复用已加载的主内容对象，避免重复请求。
- `AcDanmaku(acer, video_id, parent, data=None)`：传入 `data` 时直接复用弹幕列表，不再分页拉取。
- `Acer._from_parts(client, *, did=None, tokens=None, config=None)`：用已有 `client`/`did`/`tokens` 构造 `Acer`，**不发起任何网络请求**；`AsyncAcer` 的同步 facade 与离线测试均使用它。

### 5.3 异常体系

异常定义在 `acfunsdk/exceptions.py`，`__all__` 包含 `need_login`、`not_404` 与六个异常类：

| 异常 | 基类 | 使用约定 |
| --- | --- | --- |
| `AcExploded` | `ConnectionError` | 网络异常或接口 HTTP 状态异常；由 `_request()` 或调用方显式抛出，携带 `url`、`status_code` |
| `NotInCar` | `PermissionError` | 未登录调用 `@need_login` 方法时由装饰器抛出 |
| `ShuiNi` | `FileNotFoundError` | 对象 `is_404=True` 时调用 `@not_404` 成员由装饰器抛出 |
| `NiShuiA` | `PermissionError` | 预留：非本人无权操作；当前 SDK 未直接抛出 |
| `LuanJiangHua` | `ConnectionRefusedError` | 预留：401 被服务器拒绝；当前 SDK 未直接抛出 |
| `WabbyWabbo` | `ValueError` | 数据格式/页面结构/接口 `result` 不符合预期、`tokens` 缺字段、Cookie 格式错误等解析类错误 |

约定：

- 网络层错误统一为 `AcExploded`；解析层错误统一为 `WabbyWabbo`；参数非法用 `ValueError`、越界用 `IndexError`、未知 key 用 `KeyError`。
- 页面 404 用 `obj.is_404` 标记，不抛异常；仅对 `@not_404` 装饰的成员抛 `ShuiNi`。
- `need_login` 同时支持 `Acer`（检查 `self.is_logined`）与页面对象（检查 `self.acer.is_logined`）；`not_404` 检查 `self.is_404`。
- 不要静默吞掉 `AcExploded` / `WabbyWabbo`；如需容错（如 `AcPagelet.to_dict`、`Acer.logout`），应记录日志或返回 `None` 并保持同类方法一致。
- 新增异常时保持现有继承关系与中文默认消息风格，避免破坏已有 `except` 分支。

### 5.4 禁止类级可变默认值

不要在类体中定义可变的默认值（`list` / `dict` / `set`），否则所有实例会共享同一个对象。正确做法是在 `__init__` 中初始化：

```python
# 错误：实例间共享同一个列表
class Bad:
    items = []

# 正确：每个实例独立
class Good:
    items = None  # 或省略类属性

    def __init__(self):
        self.items = []
```

`CHANGELOG.md` 记录已修复的类包括 `AcDetail`、`AcAlbum`、`AcWen`、`AcBangumiList`、`AcChannel`、`AcComment`、`AcDanmaku`、`Danmaku`、`AcIndex`、`AcLive`、`LiveItem`、`AcLiveUp`、`AcSearch`、`MyMoment`、`Comment`、`AcDoodle`、`AcLab` 等。测试 `tests/test_offline.py::test_class_level_defaults_not_shared` 验证了 `AcBangumiList`、`AcWen`、`AcDoodle`、`AcLab`、`MyMoment` 的实例隔离。新增页面类时请遵守同一约定。

### 5.5 兼容性与代码风格

- **Python 版本**：最低 3.11.5、最高支持至 3.14（`pyproject.toml` 的 `requires-python = ">=3.11.5"`，ruff `target-version = "py311"`，CI 矩阵覆盖 3.11–3.14）；可使用 `X | None`、`list[...]` 等语法。
- **公共 API 稳定**：不随意重命名公开方法或调整参数顺序；新增构造参数必须有默认值；`Acer.__init__` 通过 `**kwargs` 兼容旧关键字（`loading`、`username`、`password`、`header`、`acsaver_path`、`saver_path`、`saver_config`）。
- **保留历史命名**：为兼容已有用户，以下拼写/命名保持不变：`AcBangumiList.tans_filters()`、`ReplyMsg.replay()`、`MyContribute` 的 `sortby='viwed'`、`AcFun.AcWen(realm_ids=..., sort_type=...)` 与 `AcWen(acer, realmIds=..., sortType=...)` 的参数命名差异等。
- **`obj` 约定**：列表/详情方法用 `obj: bool` 控制返回原始数据还是页面对象，默认值沿用现有实现（例如 `AcAlbum.list(obj=False)`、`AcChannel.videos(obj=True)`、`AcSearch.page()` 始终返回对象列表）。
- **`__repr__` 安全**：404、空数据、缺字段场景下 `repr(obj)` 不应抛异常；集成测试会断言 `repr(obj)` 可用。
- **解析容错**：读取页面内嵌 JSON 与接口字段时使用 `.get()` 并处理缺失/类型错误；解析失败抛 `WabbyWabbo`，或在同类方法返回 `None`/记录 warning（如 `AcPagelet.to_dict`）。
- **日志**：库代码使用 `logging`（`logging.warning` / `logging.debug`），避免新增 `print`。
- **文档同步**：修改公开行为或 API 时同步更新 `README.md`、`docs/` 与 `CHANGELOG.md`；运行时依赖变更同时更新 `pyproject.toml` 与 `requirements.txt`。
- **不提交敏感文件**：`.gitignore` 已忽略 `*.cookies`、`.venv`、`dist`、缓存等；不要在测试、示例或文档中写入真实账号凭据。
- **ruff / mypy**：ruff 规则集为 `F`、`E9`、`B`，忽略 `E501`；mypy 配置见 `pyproject.toml` 的 `[tool.mypy]`。提交前运行与 CI 一致的检查命令（需先安装项目依赖与固定版本工具，见 2.4）。
- **WS 扩展**：新增 `acfunsdk/ws/` 公共类/方法时，遵循 [ws-style-guide.md](ws-style-guide.md) 的描述式 docstring、`Ac...` 命名、现有异常体系与 `docs/api.md` 表格格式；模块模板见 `docs/templates/ws_module_template.py`。

### 5.6 测试编写约定

- **离线优先**：新增测试尽量不访问网络。使用 `httpx.MockTransport` 构造 `httpx.Client`，通过 `Acer._from_parts(client, config={})` 得到不发起初始化请求的 `Acer`；必要时用 `monkeypatch` 替换 `AcDetail.loading` 或页面方法；可用 `_NoNetworkClient` 断言不会发请求（参考 `tests/test_offline.py`）。
- **标记完整**：访问真实网络必须加 `@pytest.mark.integration`；依赖 Cookie 的用例加 `@pytest.mark.requires_cookies`；会执行签到等账号写操作的用例加 `@pytest.mark.writes_account_state`；仅探测 `AcSource` 地址的用例加 `@pytest.mark.source_urls`。
- **URL 对齐**：新增访客集成用例的 URL 应与 `examples/acer_demo.py`、`tests/demo_urls.py` 保持一致。
- **WS 离线夹具**：使用 `tests/ws_helpers.py` 的 `FakeTransport`/`FakeServer` 构造假服务端与下行帧；不要依赖真实直播/私信网络。真实直播集成测试用 `ACFUNSDK_TEST_WS_INTEGRATION=1` 显式开启。
- **本地验收**：提交前至少运行 `uv run pytest -m "not integration"`、`uv run ruff check acfunsdk tests examples` 与 `uv run python -m mypy`。

---

## 6. 发布流程

### 6.1 版本号

- 版本号唯一来源：`pyproject.toml` 的 `[project] version`（当前为 `0.10.0`）。
- 包内没有定义 `__version__`；需要读取版本时使用 `importlib.metadata.version("acfunsdk")`。
- 遵循[语义化版本](https://semver.org/lang/zh-CN/)：修复 bug 升 patch，向后兼容的新功能升 minor，破坏性变更升 major/minor（0.x 阶段按项目约定）。

### 6.2 发布步骤

1. **同步主分支并确认工作区干净**；运行完整离线测试、ruff 与 mypy：

   ```shell
   uv run pytest -m "not integration"
   uv run ruff check acfunsdk tests examples
   uv run python -m mypy
   ```

   如有条件，再在本地配置 Cookie 运行 `uv run pytest`（注意会执行签到）或 `uv run pytest -m "not writes_account_state"`。

2. **更新 `CHANGELOG.md`**：把 `## [Unreleased]` 下的条目移到新版本标题（如 `## [0.10.0] - 2026-01-01`），并新建空的 `## [Unreleased]`；分类沿用 `Added` / `Changed` / `Fixed` / `Removed`（参考 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)）。
3. **更新 `pyproject.toml` 的 `version`**，检查 `dependencies` 与 `requirements.txt` 是否一致。
4. **构建**：

   ```shell
   uv build
   ```

   产物位于 `dist/`（sdist 与 wheel）。确认 wheel 中包含 `acfunsdk/` 的运行时模块（含 `acfunsdk/app`）且不包含 `acfunsdk/src`（`[tool.hatch.build]` 的 exclude 配置）；wheel 不含 `protos/`（因为 `packages = ["acfunsdk"]`），但 sdist 包含 493 个 `.proto` 源文件；确认 `README.md`、`LICENSE` 等元数据正常。
5. **发布到 PyPI**：打 tag 并创建 GitHub Release（触发 `release: published`），或手动触发 `workflow_dispatch`，由 `.github/workflows/publish.yml` 自动发布：
   - `preflight` job 检查发布凭据：若配置了 GitHub secret `PYPI_API_TOKEN` 则使用 API token；否则用 GitHub OIDC id token 调用 PyPI 的 `https://pypi.org/_/oidc/mint-token` 验证 trusted publisher。凭据未配置时 `preflight` 以 `::warning` 结束并跳过 `publish` job（workflow 不会变红），配置指引写入 job summary。
   - `publish` job 仅在 `needs.preflight.outputs.can_publish == 'true'` 时运行：构建 sdist/wheel、在干净 venv 安装 `dist/*.whl` 并 `import acfunsdk, acfunsdk.ws` 冒烟，然后发布（有 token 时用 `password: ${{ secrets.PYPI_API_TOKEN }}`，否则不传 password 走 trusted publishing）。
   - 维护者仍可在本地用 `uv publish`（或 twine）手动上传 `dist/` 产物作为备选。
6. **发布后验证**：在干净的虚拟环境中安装新版本并做导入与版本检查：

   ```shell
   python -m pip install --upgrade acfunsdk
   python -c "import acfunsdk, importlib.metadata as m; print(m.version('acfunsdk'), acfunsdk.Acer, acfunsdk.AsyncAcer)"
   ```

### 6.3 PyPI 发布凭据配置（Trusted Publisher / API token）

此前 Publish workflow 在 `pypa/gh-action-pypi-publish` 报错：

```text
Trusted publishing exchange failure: invalid-publisher: valid token, but no corresponding publisher (Publisher with matching claims was not found)
```

原因是 PyPI 项目 `acfunsdk` 尚未配置 trusted publisher，GitHub 仓库也没有 `PYPI_API_TOKEN` secret：GitHub 能签发出 OIDC token，但 PyPI 找不到与 claims 匹配的发布者（claims 为仓库 `dolacmeo/acfunsdk`、workflow `publish.yml`、environment 为空）。仓库侧已通过 `preflight` job 在发布前检测并给出提示，但凭据本身必须在 PyPI/GitHub 网页配置，无法由代码代劳。

**方案一：PyPI Trusted Publishing（推荐，无需保存 token）**

1. 登录 PyPI，打开项目 `acfunsdk` 的 **Publishing** 设置页（`https://pypi.org/manage/project/acfunsdk/settings/publishing/`）。
2. 点击 **Add a new trusted publisher**，选择 **GitHub Actions**，填写：
   - Owner：`dolacmeo`
   - Repository name：`acfunsdk`
   - Workflow name：`publish.yml`
   - Environment name：留空（workflow 的 `publish` job 未指定 environment）
3. 保存后重新运行 Publish workflow（重新发布 Release 或手动 `workflow_dispatch`）。

**方案二：GitHub secret `PYPI_API_TOKEN`（备选）**

1. 在 PyPI 的 Account settings → API tokens 创建仅限 `acfunsdk` 项目、用途为上传的 token。
2. 在 GitHub 仓库 **Settings → Secrets and variables → Actions** 新建 secret，名称为 `PYPI_API_TOKEN`，值为该 token。
3. 重新运行 Publish workflow；`preflight` 会检测到该 secret 并让 `publish` job 使用 `password: ${{ secrets.PYPI_API_TOKEN }}` 上传。

未配置任何凭据时，`preflight` 会输出 `::warning` 并在 job summary 写入上述配置步骤，`publish` job 被跳过，workflow 整体不会失败。

### 6.4 伴随包与兼容性

| 伴随包 | 关系 | 约束 |
| --- | --- | --- |
| `acsaver`（旧） | 旧版独立 Python 包/静态资源；**不再改造** | 仅作迁移/旧实现参考；`acfunsdk` 不再运行时依赖或检测它，`acsaver_path` 仅作为新 `saver_path` 的兼容别名 |
| `acfunsdk.saver`（内置） | 内容保存/下载/资料库/迁移/本地只读服务/CLI | 随主包发布；`import acfunsdk` 不加载，首次访问 `acer.saver`/`save_all()` 懒加载；数据契约见 `docs/saver-data-contract.md`，测试见 `tests/test_saver_*.py` |
| `acsaver-ui`（新） | 独立 npm 前端项目 | 新仓库，承载前端源码与 `ui-v*` Release/manifest；旧 `acsaver` 仓库不修改 |
| `acfunsdk-ws` | 已合并进 `acfunsdk`（0.10.0）；旧包仅保留过渡兼容层 | 过渡层依赖 `acfunsdk>=0.10.0`，不再维护第二套实现 |

- **`<0.10.0` 兼容约束**：在 `0.9.x` 系列中，伴随包（`acsaver`、`acfunsdk-ws`）面向 `acfunsdk<0.10.0` 兼容。因此 0.9.x 的补丁/次版本不得引入破坏性 API 变更；发布 `0.10.0` 前需评估破坏性改动，并同步升级伴随包的版本约束与实现。
- `saver` 集成点：`acfunsdk/base.py`（`saver_path`/`saver`/`acsaver` 懒属性与 `Acer.close()` 级联）、`acfunsdk/page/utils.py`（`AcDetail.save_all()`）、`acfunsdk/page/live.py`（`AcLiveUp.save_all()`）、`acfunsdk/page/member.py`（`AcUp.save_all()`）。修改这些位置时需跑 `tests/test_saver_integration.py` 与契约测试。
- `acfunsdk-ws` 为独立伴随包，不在核心包内导入；其兼容性依赖 `acfunsdk` 的公共 API（`Acer`、页面对象、`AcSource` 等）保持稳定。

---

## 7. 已知限制

- **同步实现**：`Acer` 及页面对象构造/方法调用会同步发起 HTTP 请求；`get_async()` 通过 `asyncio.to_thread()` 执行同步 `get()`，不阻塞事件循环但底层仍为同步请求。`AsyncAcer` 仅对内容页（视频/文章/合辑/番剧/动态）与 `video`/`comment`/`danmaku` 提供真异步，其余回退线程池，且**仅支持访客初始化**（不支持登录/Cookie）。
- **WebSocket**：WS 为同步/后台线程模型，`AsyncAcer` 暂不提供 WS 入口；直播事件流只读，发送弹幕/点赞/送礼继续走 HTTP；`import acfunsdk` 不加载 WS 依赖，只有调用 `watch()`/`AcIM()` 等入口时才懒加载 `acfunsdk.ws`。
- **不支持创作类写操作**：未提供上传视频、投稿、发文章/动态等接口；`MyContribute.post_article()` / `post_video()` 仅为占位。
- **依赖页面内嵌 JSON 与接口结构**：`videoInfo`、`__INITIAL_STATE__`、`__schema__` 等页面数据或接口字段变化会导致 `WabbyWabbo` 或返回 `None`；站点改版时需更新解析逻辑。
- **登录态测试依赖 Cookie**：需 `ACFUNSDK_TEST_LOADING` 与对应的 `<username>.cookies`；未配置或 Cookie 过期时相关用例跳过。Cookie 仅做简单编码（非加密）。
- **账号模块需登录**：`message`、`fansclub`、`moment`、`follow`、`favourite`、`album`、`contribute`、`danmaku`、`bananamall` 在访客状态下为 `None`；`BananaMall.my_orders()` 当前直接抛 `PermissionError`。
- **已知小缺陷**：`AcHelp`/`AcReport`/`AcAcademy` 的静态方法直接调用 `httpx.post`，不继承 `Acer` 的代理与重试配置（`AcReport.submit`/`feedback`、`AcAcademy.acer_teacher` 的调用不受 `Acer(trust_env=False)` 影响）。
- 已修复：`AcFun.resource(6, rid)` 现在抛明确的 `ValueError`（提示改用 `AcComment(rtype, rid)`）；`AcUp.report()` 与 `Comment.report()` 的 `AcReport.submit(rtype, rid, uid)` 参数顺序已修正；`VideoItem.m3u8_url()` 的返回类型注解已改为 `tuple | dict | None`。
- **非官方库**：接口与页面结构可能随时变更；请控制请求频率、遵守 AcFun 用户协议与法律法规，并自行承担使用风险。
- **打包范围**：`acfunsdk/app` 为 AcFun App 接口（匿名只读 P0/P1 + 登录态只读查询），随 wheel 与 sdist 发布；`acfunsdk/src` 排除在构建产物之外。wheel 不含 `protos/`（`packages = ["acfunsdk"]`），但 sdist 包含 `protos/` 下全部 493 个 `.proto` 源文件。
