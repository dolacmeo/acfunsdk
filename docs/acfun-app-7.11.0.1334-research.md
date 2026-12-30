# AcFun Android 客户端 7.11.0.1334 解包与接口调研报告

> 调研日期：2026-12-30（Asia/Shanghai）  
> 调研对象：[AcFun 官方客户端下载页](https://www.acfun.cn/app/) 当前分发的 Android 安装包  
> 调研方式：静态解包、JADX 反编译、Retrofit 声明抽取、少量匿名只读 HTTP 抽样  
> 配套接口清单：[acfun-app-7.11.0.1334-endpoints.csv](./acfun-app-7.11.0.1334-endpoints.csv)

## 0. 结论摘要

- **样本确认**：官方下载页的 `packageUrl` 接口返回 `AcFun-acfunh5-release-7.11.0.1334_x64_28b96e.apk`。包名 `tv.acfundanmaku.video`，版本名 `7.11.0.1334`（versionCode `1334`），APK 大小 103,526,962 字节，SHA-256 为 `C921AC3D07FA7C25880380BEF38B8FADE6ADC8F79E8422D9CCEFA1BBE69DA690`。
- **客户端形态**：release 构建（`DEBUG=false`），仅 `arm64-v8a` 原生库；11 个 DEX（78.6 MiB，未压缩）、87 个 `.so`（124.1 MiB）、71 项权限、201 个 Activity。核心业务在 `tv.acfun.*`，直播/IM/安全大量复用快手系 SDK（`com.kwai.*`、`com.kuaishou.*`）。
- **接口规模**：共定位 **24 个 Retrofit 服务接口、441 个方法、423 个唯一路径**（POST 324 / GET 117）。核心 `AcFunApiService` 占 **294 个方法 / 278 个唯一路径**（POST 194 / GET 100，其中 163 个方法为 `FormUrlEncoded`），是 App 业务接口的主体。
- **主要入口**：业务 REST 为 `https://api-new.app.acfun.cn`；登录/访客令牌为 `https://id.app.acfun.cn`；直播/部分互动走 Azeroth（默认 `https://api.kuaishouzt.com/`、`https://api.kwaizt.com/`）；日志为 `apilog.app.acfun.cn` 与 Kanas 的 `acfun-log-sdk.gifshow.com`。
- **鉴权与签名**：登录态用 `access_token` 请求头/Cookie；`SecureSignInterceptor` 把 query、form 字段和 `random` 头按 key 排序拼接，交给 `KSecurity.atlasSign()` 生成 `sign` 请求头。注意：`token` 请求头来自 `messageUnreadToken`（消息未读令牌），**不是**登录 `access_token`。Azeroth/直播请求另有 `__clientSign`，并可能带 `__NS_sig3`。
- **在线抽样**：匿名、不带 `sign` 只读探测 9 个接口，8 个返回 `result=0` 且响应非空，包括 `selection/feed`、`discovery/feed/tags`、`douga/info`、`search/video`、`new-danmaku/list`；`comment/list` 对 dougaId 与 videoId 两种 `sourceId` 均返回 `result=105001`（`error_msg` 为空），推测需签名或登录态，未进一步绕过。
- **与现有 SDK 的差距**：`acfunsdk` 当前 `AcSource.apis` 142 项 + `app_apis` 15 项，去重后 154 个路径；与 APK 的 423 个唯一路径仅重合 20 个（核心接口重合 14 个）。现有 15 个 `app_apis` 均能在 APK 中找到；APK 另有 403 个唯一路径未出现在 SDK 中，覆盖发现页、视频详情/播放、弹幕、评论、搜索、用户关系、收藏历史、直播与投稿上传。
- **建议优先级**：先接入匿名可用的公开读接口（P0），再补登录态读接口（P1），暂缓需要 `sign`/`__NS_sig3` 的写接口与高风控链路（P2/P3）。不要复制 APK 内硬编码的安全 SDK 初始化值，也不要把签名算法逆向作为 SDK 的前置依赖。

## 1. 样本来源与解包方法

### 1.1 样本来源

| 项目 | 值 |
| --- | --- |
| 官方下载页 | `https://www.acfun.cn/app/` |
| 下载地址接口 | `GET https://www.acfun.cn/rest/pc-direct/download/channel/packageUrl?channel=default` |
| APK 地址 | `https://cdn.aixifan.com/downloads/AcFun-acfunh5-release-7.11.0.1334_x64_28b96e.apk` |
| 包名 / 版本 | `tv.acfundanmaku.video` / `7.11.0.1334`（versionCode `1334`） |
| 文件大小 | 103,526,962 字节（约 98.7 MiB） |
| APK SHA-256 | `C921AC3D07FA7C25880380BEF38B8FADE6ADC8F79E8422D9CCEFA1BBE69DA690` |
| 签名证书 | `O=AcFun`；SHA-256 `A5:FA:FC:E0:E2:72:B9:41:BB:25:4A:C9:2A:AD:E4:FD:5E:37:E4:C3:0F:9D:F9:35:F8:4F:E4:0E:F8:BA:A2:58`；有效期 2013-01-18 至 2063-01-06 |
| 最低 / 目标 SDK | minSdk 21 / targetSdk 30（compileSdk 30） |

### 1.2 解包工具与步骤

使用工具：JADX 1.5.7（全量 DEX → Java）、Androguard 3.3.5（manifest、权限、组件、证书）、Python 3.10 `zipfile`（包结构与哈希）、自写 Retrofit 注解抽取脚本。未使用模拟器、Frida、抓包或真机运行，因此本报告属于**静态分析 + 匿名只读探测**，不是完整的动态协议取证。

复现步骤（路径为工作目录，APK 不进入仓库）：

```shell
# 1. 从官方下载接口获取当前 APK 地址，下载并校验
curl -L -o AcFun-7.11.0.1334.apk 'https://cdn.aixifan.com/downloads/AcFun-acfunh5-release-7.11.0.1334_x64_28b96e.apk'
sha256sum AcFun-7.11.0.1334.apk

# 2. 解析 manifest、签名与包结构
#    androguard 读取 package/version/minSdk/permissions/components/certificate

# 3. JADX 全量反编译（本报告关闭资源解码，仅取源码）
jadx -j 16 -r --show-bad-code --comments-level error -d jadx_out AcFun-7.11.0.1334.apk
```

实际产物规模：JADX 生成 30,429 个 `.java` 文件，其中 `tv/acfun/` 下 6,360 个；JADX 结束时报告 190 条反编译错误。接口清单来自对所有 `@GET/@POST/@PUT/@DELETE/@PATCH/@HTTP` 注解的扫描，再对核心服务人工核对。

### 1.3 局限与未决项

- **未做真机抓包**：TLS 层是否有额外证书固定、动态下发路由、设备指纹实际取值，未通过运行时验证。
- **原生签名未还原**：`KSecurity.atlasSign`、`MXSec` 的 `__NS_sig3` 属于 native/安全 SDK 黑盒，本报告只描述调用入口与输入拼接方式，不给出密钥或算法实现。
- **WebSocket 地址非硬编码**：APK 未在 Java 字符串中给出 `wss://` 直播/IM 地址；KwaiLink 通过默认服务器列表、备份 IP 或 `LinkProxyService` 动态取地址，因此当前 SDK 的 WS 端点需要真机抓包复核。
- **部分常量被内联/混淆**：少量参数名在反编译结果中以 `str/str2` 或常量表达式出现，已按调用上下文还原（如 `keyword`、`mkey`、`videoId`、`resourceIds`、`subChannelId` 等）；未还原的保留原表达式。
- **接口可能含历史/灰度/未使用路径**：清单是“客户端代码中声明的接口集合”，不等于每个都仍在服务端生效；在线抽样仅覆盖少量只读接口。

## 2. 客户端画像

### 2.1 基础信息与 Manifest

| 项目 | 值 |
| --- | --- |
| 应用名 | AcFun |
| 包名 | `tv.acfundanmaku.video` |
| 版本 | `7.11.0.1334`（versionCode `1334`，`tv.acfun.core.BuildConfig` 为 release、DEBUG=false） |
| 启动 Activity | `tv.acfun.core.module.splash.SplashActivity` |
| Application | `tv.acfun.core.application.AcFunApplication` |
| 权限 / 组件 | 71 项权限；201 个 Activity；47 个 Service；13 个 Receiver；11 个 Provider |
| Manifest 安全项 | `allowBackup=false`；声明了 `networkSecurityConfig`；未显式声明 `usesCleartextTraffic`；`debuggable` 未开启 |
| 应用自有导出组件 | 显式 `exported=true` 的 `tv.acfun` 组件为 `MainActivity`、`WXEntryActivity`（及其别名）；`SchemeActivity` 带 VIEW/BROWSABLE intent-filter 且未显式声明 exported，在 targetSdk 30 下按默认规则也会导出，用于处理 `acfun://detail` 等深链 |
| 显式深链 | `acfun://detail`、`acfun://videopost`（另有支付 SDK 的 `acfun://kspay/...`）；部分路由由 `SchemeActivity`/路由表内部处理 |

权限面较宽，包含电话状态、位置、相机、麦克风、存储、通知、安装包请求、悬浮窗等；同时集成多家厂商推送与支付/分享/人脸 SDK。对接口调研而言，这意味着启动阶段存在较多 SDK 初始化和设备标识采集，但不影响静态定位业务接口。

### 2.2 包结构

| 组成 | 规模 / 说明 |
| --- | --- |
| DEX | 11 个 `classes*.dex`，合计 78.6 MiB（未压缩） |
| 原生库 | 87 个 `.so`，仅 `arm64-v8a`，合计 124.1 MiB |
| 总解压大小 | 约 227.4 MiB（6,005 个 ZIP 条目） |
| 关键安全/网络库 | `libaegon.so`、`libkwai-crypto.so`、`libWasabiJni.so`、`libklink.so`、`libkwai-ssl.so`、`libksse.so`、`libkwaivoip.so`、`libskwai.so`、`libksuploaderjni.so` |
| 媒体/算法库 | `libffmpeg.so`、`libavcodec.so`、`libavformat.so`、`libycnn2.so`、`libFaceMagic.so`、`libopencv_world.so`、`libtensorflow-lite.so` |
| 资源/配置 | `assets/push_config.json`、`assets/arkapsconf.json`、`assets/sdk_list.html`、`assets/config`（DLNA 设备表）、人脸模型等 |

`assets/push_config.json` 给出推送回调路径：`/rest/infra/push/ack/acfun/arrive`、`/rest/infra/push/ack/acfun/click`、`/rest/infra/push/token/acfun/bind/android`、`/rest/infra/push/status/acfun/set`。

### 2.3 代码结构与技术栈

| 区域 | 作用 |
| --- | --- |
| `tv.acfun.core.module.*` | 业务功能模块：视频、文章、番剧、直播、评论、弹幕、搜索、收藏、历史、投稿、消息等 |
| `tv.acfun.core.refactor.http.*` | Retrofit/OkHttp 封装、拦截器、转换器、错误码、API 服务声明 |
| `tv.acfun.core.common.domain.*` | `HostProvider` / `DomainHelper` 统一管理各业务域名 |
| `tv.acfun.core.common.azeroth.*` | 接入快手 Azeroth 网络库（直播、互动、部分鉴权令牌） |
| `com.kwai.middleware.azeroth.*` | Azeroth 请求参数、签名（`__clientSign`/`__NS_sig3`）、路由 |
| `com.kwai.middleware.live.*` | 直播间控制器、`KwaiLiveService`、KwaiLink 直播长连接 |
| `com.kwai.chat.sdk.*`、`com.kwai.chat.kwailink.*`、`com.kwai.imsdk.*` | KwaiLink 长连接、IM 会话与消息 |
| `com.kuaishou.android.security.*`、`com.middleware.security.*` | KSecurity / DFP / MXSec 安全 SDK |
| `tv.acfun.core.application.delegates.*` | 启动时初始化网络、Azeroth、直播、IM、安全、推送等 |
| 第三方依赖 | Retrofit2、OkHttp3、RxJava2、Gson、FastJSON、Cronet（可选）、protobuf nano/lite、MMKV、Bugly、华为/小米/OPPO/vivo/魅族推送、支付宝/微信/QQ/微博、腾讯云人脸等 |

整体是“**Retrofit 业务 API + 快手系 SDK**”的混合架构：AcFun 自有业务接口使用 `tv.acfun.core.refactor.http`，直播/IM/安全/风控则复用快手现成组件。这解释了为什么大量接口不在 `tv/acfun` 下，而在 `com.kwai.middleware.live`、`com.kwai.middleware.azeroth` 等包里。

## 3. 网络架构与鉴权

### 3.1 域名与基础地址

| 用途 | Host / Base URL | 对应服务 / 证据 |
| --- | --- | --- |
| App 业务 REST | `https://api-new.app.acfun.cn` | `AcFunApiService`、`ContributionService`、`AcFunReportApiService`；`HostProvider.d()` + `ServiceBuilder.q()` |
| 登录 / 访客令牌 | `https://id.app.acfun.cn` | `LoginService`、`IdService`（`/rest/app/token/get`、`/rest/app/visitor/login`） |
| PC 侧 App 接口 | `https://apipc.app.acfun.cn` | `PCApiService`（离线检查、地区推荐） |
| 旧版移动接口 | `https://mobile.app.acfun.cn` | `LegacyApiService`（`/fb/feedback/submit.aspx`） |
| App 日志 | `https://apilog.app.acfun.cn` | `LogService`（`/rest/app/search/log`、`/rest/app/report/playContent`，protobuf） |
| Kanas 埋点 / 启动 | `acfun-log-sdk.gifshow.com`、`acfun-log-sdk.ksapisrv.com` | `KanasAppDelegate`；`/rest/log/sdk/startup` |
| 推送 | `https://push.gifshow.com` | `HostProvider.c()`；`assets/push_config.json` 的 ack/bind/status 路径 |
| 安全 ID | `https://sec-cdn.gifshow.com` | `SafetyIdService`（`POST /safetyid`） |
| 免流 | `https://zt.gifshow.com` | `FreeTrafficService`（`/rest/zt/freeTraffic/...`） |
| 客服 | `https://csc.m.kuaishou.com` | `CscService`（`POST /rest/csc/center/url/get`） |
| 实名核验 | `https://id-card.gifshow.com` | `KwaiNameVerifyService` |
| 直播 / Azeroth | 默认 `https://api.kuaishouzt.com/`、`https://api.kwaizt.com/` | `KwaiLiveService`、`InteractService`；`Azeroth2` 的 `mDefaultBaseUrl`，可被动态路由/配置覆盖 |
| H5 / 主站 / 直播页 | `https://www.acfun.cn`、`https://m.acfun.cn`、`https://live.acfun.cn` | `HostProvider` / `BaseHostProvider` |
| CDN / 图片 / 视频 | `http://cdn.aixifan.com`、`https://imgs.aixifan.com`、`https://ali-imgs.acfun.cn`、`*.yximgs.com` | 资源、封面、视频 CDN（部分地址来自响应动态下发） |

补充：`ServiceList` 还列出若干备用/测试域名，例如 `http://acfunapi.gifshow.com`、`https://id-card.ksapisrv.com`、`https://push.staging.kuaishou.com`，以及内网测试域名。`HostProvider` 通过 `HttpUtils.b()` 决定 `http://` 或 `https://`：release 且 HTTPS 开关开启时返回 `https://`；`RouterInterceptor` 可按服务端下发的路由表改写 host，并在特定路由下把 scheme 切到 `http`。

### 3.2 请求栈与拦截器

`AcFunRetrofitConfig` 构建的 OkHttpClient 连接/读/写超时均为 20 秒，拦截器按以下顺序装配：

1. `RouterInterceptor`：根据 host/path 与路由表改写目标 host（动态选路、测速）。
2. `RandomInterceptor`：每次请求生成 UUID，写入 `random` 请求头。
3. `HeaderInterceptor`：注入 `AcFunParams.getHeaders()` 返回的公共头（已存在的头不覆盖）。
4. `AcfunParamsInterceptor`：把 `AcFunParams.getUrlParams()` 的公共 query 参数合并到 URL；对 3 个免流接口改用完整的 `kpn/kpf/did/...` 参数集。
5. `RecognitionInterceptor`：仅 LoginService、AcFunApiService、ContributionService；处理人脸核验挑战。
6. `SecureSignInterceptor`：主进程且偏好未关闭时启用；计算 `sign` 并追加 `token` 头。
7. `AcfunCronetInterceptor`：可选 Cronet 通道（按构建/开关）。

转换器由 `AcFunConverterFactory` 在 Gson 与 FastJSON 之间切换；`AcFunCall`/`LoggedCall` 负责重试（`ExponentialAPIRetryPolicy` 注解）、登录检查（`NeedLoginPolicy`）和日志采样。`RouterInterceptor` 之外，`ServiceBuilder` 还通过 `AcFunRetrofitConfig` 的 base URL 直接创建各服务。

**TLS 观察**：`AcFunRetrofitConfig.k()` 的 `HostnameVerifier` 恒返回 `true`；`HttpUtils` 里也存在 `UnSafeTrustManager`（空实现）。静态上说明该客户端的证书/主机名校验被明显弱化，但本次未验证这些代码是否在所有请求路径上实际生效。

### 3.3 公共请求头

`AcFunParams.getHeaders()` 构造的公共头（按用途分组）：

| 分组 | 字段 |
| --- | --- |
| 设备/客户端 | `User-agent`（`acvideo core/<版本>(<品牌>;<型号>;<Android版本>)`）、`udid`、`random_id`、`did_tag`、`uuid`、`requestTime`、`resolution`、`mod`、`market`、`deviceType=1`、`productId=2000`、`appVersion`、`acPlatform=ANDROID_PHONE`、`language`、`isp`、`net`、`gid`、`isChildPattern`、`url_page`、`npr` |
| 隐私同意后的标识 | `oaid`；以及 `imei`、`mac`、`androidId`（受隐私开关/权限控制） |
| 内容类型/追踪 | `Content-Type: application/json; charset=UTF-8`（静态写法）；`trace-context`（开启 debug/追踪时） |
| 登录态 | `uid`、`access_token`；Cookie 中含 `did`、`safety_id`，登录后还有 `auth_key`、`userId`、`acPasstoken`、`acfun.midground.api_st`、`old_token` |
| 防重放/签名 | `random`（UUID）、`sign`（KSecurity 生成）、`token`（`messageUnreadToken`）、`X-SPECIAL-HOST`（路由内部用，最终会被移除） |

默认 query 参数（`AcFunParams.getUrlParams()`）：`product=ACFUN_APP`、`socName`、`boardPlatform`、`appMode=0`、`app_version`、`sys_name=android`、`sys_version`、`market`，可选 `ftt`（免流信息）与 IPv6 地址相关字段。对 `/rest/zt/freeTraffic/device/state`、`/rest/zt/freeTraffic/activate/kcard/auto`、`/rest/zt/freeTraffic/dev/removeDevice` 三个路径，`AcfunParamsInterceptor` 会改用另一组完整参数：`kpn=ACFUN_APP`、`kpf=ANDROID_PHONE`、`did`、`random_id`、`did_tag`、`userId`、`appver`、`ver`、`mod`、`net`、`sys=ANDROID_<版本>`、`c`、`language`。

### 3.4 访客、登录与令牌

| 阶段 | 请求 | 关键参数 | 返回/用途 |
| --- | --- | --- | --- |
| 访客 | `POST https://id.app.acfun.cn/rest/app/visitor/login` | form `sid=acfun.api.visitor` | `KwaiVisitorToken`：`userId`、`apiSt`、`ssecurity`；供 Azeroth/直播/IM 访客态使用 |
| 登录 | `LoginService`（`https://id.app.acfun.cn/rest/app/login/...`） | `signin` 使用 `FieldMap`；另有短信、验证码、密码、第三方登录等 | 建立登录态，保存 `acPasstoken` 与 `token`（access token） |
| 中台令牌 | `POST https://id.app.acfun.cn/rest/app/token/get` | form `sid=acfun.midground.api` | `KwaiToken`：`userId`、`apiSt`、`ssecurity`；供 Azeroth/直播/IM 登录态使用 |
| 普通 REST | `AcFunApiService` 等 | 请求头 `uid`、`access_token`；Cookie 带 `acfun.midground.api_st` | 业务接口登录态 |
| IM / 直播长连接 | `KwaiIMManager.connect(apiSt, sid, ssecurity, callback)` | `sid` 为 `acfun.midground.api`（登录）或 `acfun.api.visitor`（访客） | 建立 KwaiLink 长连接 |

`MidgroundTokenManager` 在登录后保存 `apiSt`、`ssecurity`、`userId`，再通知 `AcAzerothManager` 重新登录 Azeroth；`VisitorUtils` 在访客态保存对应字段。`AzerothInitCommonParams` 根据登录态选择 `getPassportServiceID()` 为 `acfun.midground.api` 或 `acfun.api.visitor`，并把 `passportServiceToken`/`passportServiceSecurity` 交给 Azeroth。

### 3.5 签名与风控链路

**App REST 的 `sign`**（`SecureSignInterceptor`）：

```text
map = 所有 query 参数 + 所有 FormBody 字段 + random 请求头
按 key 字典序排序
queryStr = join(k + '=' + v, '&')   # 空值只保留 key=
sign = KSecurity.atlasSign(queryStr)
请求头追加 sign=sign
请求头追加 token=messageUnreadToken（消息未读令牌，非 access_token）
```

该拦截器只处理 query 与 `FormBody`，不把 JSON/Protobuf 请求体纳入拼接；仅主进程启用，且受偏好开关控制。`KSecurity.Initialize()` 在 `SecuritySDKAppDelegate` 中以硬编码的 appId/appKey 初始化，本报告**不转录**这两个值。

**Azeroth / 直播的签名**：`BaseApiParams.processSignature()` 使用 `passportServiceSecurity` 调 `SignatureUtil.createSignature()` 生成 `__clientSign`；当 `enableSecuritySig3()` 为真时，再由 `MXSec` 对 `method + path + params` 的规范化串计算 `__NS_sig3`（`AzerothParamProcessor.getSig3`）。这也是 `acfunsdk/app/utils.py` 里提到的“未解决快手加密算法”的实际入口。

**人脸核验门禁**：`RecognitionInterceptor` 对以下路径（含前缀匹配）检查响应 `result` 是否落在 `400001..410999` 且存在 `error_url`：`/rest/app/login/signin`、`/rest/app/login/sms/send`、`/rest/app/comment/add`、`/rest/app/new-danmaku/add`、`/rest/app/article/contribute`、`/rest/app/contribute/createDouga`、`/rest/app/moment/add`、`/rest/app/relation/follow`。命中后拉起人脸核验，成功后在 Cookie 追加 `ztIdentityVerificationType` 与 `ztIdentityVerificationCheckToken` 再重试。自动化写操作可能因此不可用。

**错误码（`AcFunErrorCode`）**：`401` 未登录、`600` 未连接、`602` 连接错误、`603` 解析错误、`604` 超时、`-1/-2` 未知网络/客户端、`10/11` 服务繁忙/服务端错误、`13` 请求禁止、`21` 请求非法、`102002` 关注上限、`218001` 用户未登录。

**响应形态**：App 接口并非统一 `{data: ...}` 包装。常见为顶层 `result` + `error_msg`/`msg`，成功时业务字段直接在顶层（例如 `douga/info` 的 `title`、`videoList`、`user`，`selection/feed` 的 `body`、`pcursor`，`discovery/feed/tags` 的 `tags`）；也有 `vdata`、`data` 等字段。调用方应按接口模型解析，不要假设统一信封。

## 4. 接口地图

### 4.1 服务接口总览

共 24 个服务、441 个方法、423 个唯一路径（同一路径可因重载出现多次，核心服务有 16 个此类重载）。主要服务如下，完整 441 条见[配套 CSV](./acfun-app-7.11.0.1334-endpoints.csv)。CSV 只收录 Retrofit 注解声明的 441 条；推送回调、Kanas 启动日志、路由测速及 SDK 回退接口等资产/动态路径在正文单独说明，不在这 441 条内。

| 服务接口 | 方法 / 唯一路径 | 基础地址（静态定位） | 职责 |
| --- | ---: | --- | --- |
| `AcFunApiService` | 294 / 278 | `https://api-new.app.acfun.cn` | App 核心业务 |
| `KwaiLiveService` | 51 / 50 | Azeroth 默认 `api.kuaishouzt.com`、`api.kwaizt.com` | 直播 REST |
| `ContributionService` | 25 / 25 | `https://api-new.app.acfun.cn` | 投稿、上传、合集/文章/动态编辑 |
| `LoginService` | 17 / 17 | `https://id.app.acfun.cn` | 登录、短信、密码、手机绑定 |
| `GatewayPayApiService` | 8 / 8 | 支付 SDK（动态配置） | 支付网关 |
| `IApiService`（ksuploader） | 7 / 7 | 上传服务（SDK 配置） | 分片上传、发布 |
| `ApiService`（ksmedialivekit） | 7 / 7 | Azeroth | 直播推流 |
| `BiometricApiService` | 6 / 6 | 人脸核验服务 | 活体/实名核验 |
| `FreeTrafficService` | 3 / 3 | `https://zt.gifshow.com` | 免流 |
| `InteractService` | 3 / 3 | Azeroth（`subBiz=mainApp`） | 点赞/互动 |
| `IdService` | 2 / 2 | `https://id.app.acfun.cn` | 访客/中台令牌 |
| `PCApiService` | 2 / 2 | `https://apipc.app.acfun.cn` | PC 侧 App 接口 |
| 其余 12 个服务 | 16 / 16 | 各自 SDK/域名 | 日志、安全、实名、客服、旧接口、上传辅助等 |

整体 HTTP 方法分布为 POST 324 / GET 117；核心服务为 POST 194 / GET 100，其中 163 个 POST 使用 `FormUrlEncoded`。这说明 App 接口大量依赖表单字段，且写操作/查询操作都可能使用 POST（部分 POST 只带 query，如 `POST /rest/app/live/info?authorId=...`）。

### 4.2 核心业务域分布

对 `AcFunApiService` 的 278 个唯一路径按业务归类（一个路径只归一类）：

| 业务域 | 唯一路径数 | 代表接口 |
| --- | ---: | --- |
| 用户 / 关系 / 账号 | 55 | `user/userInfo`、`user/personalInfo`、`relation/follow`、`fansClub/...`、`qr/...` |
| 收藏 / 历史 / 合集 / 动态 | 36 | `favorite/...`、`browse/history/list`、`arubamu/...`、`moment/detail` |
| 首页 / 推荐 / 频道 | 35 | `selection/feed`、`discovery/feed/tags`、`feed/profile`、`tag/feed`、`configuration/navigationBar` |
| 任务 / 支付 / 活动 | 28 | `task/taskPanel`、`user/signIn`、`clock/r`、`pay/wallet/balance`、`banana/throwBanana` |
| 弹幕 | 22 | `new-danmaku/list`、`new-danmaku/add`、`new-danmaku/poll`、`new-danmaku/pollByPosition` |
| 通知 / 设置 / 反馈 / 举报 | 18 | `notify/...`、`feedback/...`、`exposures/spam`、`teenage/mode/...` |
| 播放 / 视频详情 | 14 | `douga/info`、`play/playInfo/m3u8V2`、`play/playInfo/mp4`、`play/playInfo/cast` |
| 直播 | 13 | `live/info`、`live/channel`、`live/schedule/list`、`live/throwBanana` |
| 评论 | 11 | `comment/list`、`comment/add`、`comment/sublist`、`comment/listByFloor` |
| 搜索 | 10 | `search/video`、`search/complex`、`search/user`、`search/article`、`search/suggest` |
| 番剧 | 10 | `new-bangumi/detail`、`new-bangumi/list`、`new-bangumi/index`、`new-bangumi/itemList` |
| 排行 / 榜单 | 6 | `rank/channel`、`rank/hot`、`rank/banana`、`rank/youngStar` |
| 上传 / 投稿 | 6 | `upload/ali/getToken`、`upload/ali/uploadFinish`、`article/contribute`、`article/update` |
| 标签 | 4 | `tag/feed`、`tag/getResourceFeed`、`tag/getCategoryList`、`tag/getRecommendList` |
| 稍后再看 | 3 | `waitingList`、`addWaiting`、`cancelWaiting`（`LaterPageList`/`LaterContentManager` 使用） |
| 创作 / 弹幕管理 | 3 | `manage/getVideoList`、`manage/getDougaList`、`manage/searchDanmaku` |
| 日志 / 埋点 | 2 | `log/action`、`/rest/log/common/collect` |
| 文章 | 1 | `article/info` |
| 其他 | 1 | `emotion/getUserEmotion` |

### 4.3 关键接口速查

以下仅列代表接口与关键参数；参数完整列表（含类型、Query/Field 归属、`FormUrlEncoded` 标记）见 CSV。`mkey` 是推荐/详情接口常见的客户端追踪参数，调用链中可见 `generateMkeyAndReport()` 字样（用于生成/上报 `mkey`）；匿名抽样中多个接口省略 `mkey` 仍返回成功，是否必需需按端点验证。

#### 首页 / 推荐 / 频道

| 方法 | 路径 | 关键参数 | 备注 |
| --- | --- | --- | --- |
| GET | `/rest/app/configuration/navigationBar` | 无 | 导航栏配置；匿名探测 `result=0` |
| GET | `/rest/app/search/recommend` | 无 | 搜索发现/推荐词；匿名探测 `result=0` |
| GET | `/rest/app/selection` | `mkey`（声明） | 精选页聚合数据；匿名探测 `result=0`，响应约 1 MB |
| POST | `/rest/app/selection/feed` | `mkey`、`pcursor`、`count`、`extParams` | 精选 feed；匿名探测 `result=0` |
| POST | `/rest/app/discovery/feed/tags` | `pcursor`、`resourceCountPerTag` | 发现页标签 feed；匿名探测 `result=0` |
| GET | `/rest/app/feed/profile` | `pcursor`、`userId`、`count`、`mkey`、`type` | 用户主页 feed |
| GET | `/rest/app/tag/feed` | `categoryId`、`count`、`pcursor` | 标签 feed；匿名探测 `result=0`（`categoryId=0` 时为空） |
| POST | `/rest/app/discovery/feed/resources` | `pcursor` | 发现页资源 feed |
| GET | `/rest/app/feed/followFeedV2` | `pcursor`、`count`、`mkey`、`resourceTypes`、`followTypes`、`repostTypes` | 关注 feed（登录） |
| POST | `/rest/app/operation/getOperations` | `pcursor`、`limit` | 运营位/活动 |

#### 视频详情与播放

| 方法 | 路径 | 关键参数 | 备注 |
| --- | --- | --- | --- |
| GET | `/rest/app/douga/info` | `dougaId`、`mkey`、`videoId` | 视频详情；匿名探测 `dougaId=4741185` 返回 `result=0`，含 `title`、`videoList`、`user` 等 |
| GET | `/rest/app/play/playInfo/m3u8V2` | `videoId`、`resourceId`、`resourceType`、`mkey` | HLS 播放信息（参数名来自常量还原） |
| GET | `/rest/app/play/playInfo/mp4` | `videoId`、`resourceId`、`resourceType`、`mkey` | MP4 播放信息 |
| GET | `/rest/app/play/playInfo/cast` | `videoId`、`resourceId`、`resourceType`、`mkey`、`expiredSeconds` | 投屏播放信息 |
| POST | `/rest/app/play/playInfo/videoDownloadInfos` | `resourceId`、`resourceType` | 离线下载信息 |
| POST | `/rest/app/play/playInfo/anchorPoint` | `resourceId`、`resourceType` | 播放器锚点 |
| POST | `/rest/app/play/playInfo/spriteVtt` | `videoId`、`resourceId`、`resourceType` | 预览雪碧图 VTT |
| POST | `/rest/app/play/playInfo/maskVtt` | `videoId`、`resourceType`、`resourceId` | 弹幕蒙版 VTT |
| POST | `/rest/app/multiInteraction` | `resourceId`、`resourceType` | 视频多互动信息 |

#### 弹幕

| 方法 | 路径 | 关键参数 | 备注 |
| --- | --- | --- | --- |
| POST | `/rest/app/new-danmaku/list` | `resourceId`、`resourceType`、`enableAdvanced`、`pcursor`、`count`、`sortType`、`asc` | 弹幕列表；匿名探测 `result=0`；`resourceId` 需为视频 `videoId`（分 P id，如 `6430725`）、`resourceType=9`，否则返回空列表 |
| POST | `/rest/app/new-danmaku/add` | `body`、`videoId`、`position`、`mode`、`size`、`color`、`type`、`id`、`subChannelId`、`subChannelName`、`danmakuStyle`、`danmakuImgUrl` | 发弹幕（登录 + 可能人脸核验） |
| POST | `/rest/app/new-danmaku/poll` | `videoId`、`lastFetchTime`、`resourceTypeId` | 增量拉弹幕 |
| POST | `/rest/app/new-danmaku/pollByPosition` | `resourceId`、`resourceType`、`lastFetchTime`、`positionFromInclude`、`positionToExclude`、`enableAdvanced` | 按播放位置拉弹幕 |
| POST | `/rest/app/new-danmaku/preload` | `videoId` | 弹幕预加载 |
| POST | `/rest/app/danmaku/report` | `reportedUserId`、`videoId`、`danmakuId`、`content`、`contentId`、`bangumiId`、`mainChannelId`、`subChannelId` | 举报弹幕 |
| POST | `/rest/app/new-danmaku/blockWords/add` | `blockWordsType`、`blockWords` | 添加屏蔽词（登录） |

#### 评论

| 方法 | 路径 | 关键参数 | 备注 |
| --- | --- | --- | --- |
| GET | `/rest/app/comment/list` | `sourceId`、`sourceType`、`pcursor`、`count`、`showHotComments`；可选 `access_token` | 评论列表；匿名探测 `result=105001`，用 `sourceId=4741185` 和 `6430725` 均失败，未验证签名/登录后的行为 |
| GET | `/rest/app/comment/listByFloor` | `sourceId`、`sourceType`、`pcursor` | 按楼层取评论 |
| GET | `/rest/app/comment/sublist` | `sourceId`、`sourceType`、`pcursor`、`count`、`rootCommentId`、`isIssueTimeUbb`；可选 `access_token` | 子评论 |
| GET | `/rest/app/comment/listPivot` | `sourceId`、`resourceType`、`newCommentId` | 评论定位 |
| GET | `/rest/app/comment/subCommentSession` | `sourceId`、`sourceType`、`commentId`、`pcursor`、`isIssueTimeUbb` | 子评论会话 |
| POST | `/rest/app/comment/add` | `sourceId`、`sourceType`、`content`、`replyToCommentId`、`syncToMoment`、`videoId`、`itemId`、`sideLightAcId` | 发评论（登录 + 可能人脸核验） |
| POST | `/rest/app/comment/like` | `sourceId`、`sourceType`、`commentId`、`access_token` | 点赞评论 |
| POST | `/rest/app/comment/unlike` | 同上 | 取消点赞 |
| POST | `/rest/app/comment/delete` | `sourceId`、`sourceType`、`commentId`、`access_token` | 删除评论 |
| POST | `/rest/app/comment/addStickyComment` | `sourceId`、`sourceType`、`commentId` | 置顶评论 |

视频评论的 `sourceId` 在 `VideoDetailCommentFragment` 中取自 `VideoDetailInfo.getContentId()`；`douga/info` 返回的 `videoList[0].id` 是 `6430725`（与 `dougaId=4741185` 不同）。匿名探测两种值都返回 `105001`，因此当前无法仅凭静态信息确认是缺 `sign`、缺登录态还是其他风控参数。

#### 搜索

| 方法 | 路径 | 关键参数 | 备注 |
| --- | --- | --- | --- |
| GET | `/rest/app/search/video` | `keyword`、`requestId`、`sortType`、`channelId`、`pCursor`、`mkey`、`arubamuId` | 视频搜索；匿名探测 `keyword=猫` 返回 `result=0` |
| GET | `/rest/app/search/complex` | `keyword`、`requestId`、`pCursor`、`mkey`、`sortType` | 综合搜索 |
| GET | `/rest/app/search/user` | `keyword`、`requestId`、`sortType`、`pCursor`、`mkey` | 用户搜索 |
| GET | `/rest/app/search/article` | `keyword`、`requestId`、`sortType`、`pCursor` | 文章搜索 |
| GET | `/rest/app/search/bgm` | `keyword`、`requestId`、`sortType`、`pCursor` | 番剧搜索 |
| GET | `/rest/app/search/album` | `keyword`、`requestId`、`sortType`、`pCursor` | 合辑搜索 |
| GET | `/rest/app/search/tag` | `keyword`、`requestId`、`pCursor` | 标签搜索 |
| GET | `/rest/app/search/suggest` | `keyword` | 搜索建议 |
| GET | `/rest/app/search/recommend` | 无 | 搜索推荐/发现词 |
| GET | `/rest/app/search/recommend/resource` | `tagCount`、`count` | 推荐搜索资源 |

#### 用户、关系与登录

| 方法 | 路径 | 关键参数 | 备注 |
| --- | --- | --- | --- |
| GET | `/rest/app/user/userInfo` | `userId` | 用户公开信息 |
| GET | `/rest/app/user/personalInfo` | 无 | 当前登录用户信息 |
| POST | `/rest/app/user/getUserCardList` | `ids` | 批量用户卡片 |
| GET | `/rest/app/user/liveUserInfo` | `userId` | 用户直播信息 |
| GET | `/rest/app/relation/getFollows` | `toUserId`、`pcursor`、`count`、`action`（部分重载带 `page`、`groupId`） | 关注/粉丝列表 |
| POST | `/rest/app/relation/follow` | `action`、`groupId`、`scenario`、`toUserId`（部分重载无 `scenario`） | 关注/取关；人脸核验名单内 |
| POST | `/rest/app/relation/followBatch` | `action`、`toUserIds` | 批量关注 |
| GET | `/rest/app/relation/getGroups` | 无 | 关注分组 |
| POST | `/rest/app/user/block/add` | `blockType`、`blockedUserId` | 拉黑 |
| POST | `/rest/app/login/signin` | `FieldMap`（账号/密码/验证码等，具体键由登录页组装） | 登录；host `id.app.acfun.cn`；人脸核验名单内 |
| POST | `/rest/app/login/sms/send` | `mobile`、`type` | 发短信验证码 |
| GET | `/rest/app/login/logout` | 无 | 退出登录 |
| GET | `/rest/app/login/captcha` | 无 | 图形验证码 |
| POST | `/rest/app/token/get` | `sid` | 中台令牌（host `id.app.acfun.cn`） |
| POST | `/rest/app/visitor/login` | `sid` | 访客令牌（host `id.app.acfun.cn`） |

#### 番剧、排行、收藏与历史

| 方法 | 路径 | 关键参数 | 备注 |
| --- | --- | --- | --- |
| POST | `/rest/app/new-bangumi/detail` | `bangumiId` | 番剧详情 |
| POST | `/rest/app/new-bangumi/list` | `pageNo`、`pageSize`、`sortType`、`asc`、`isNew`、`weekDay` | 番剧列表/时间表 |
| GET | `/rest/app/new-bangumi/index` | `entries`、`pageSize`、`pageNo` | 番剧首页 |
| POST | `/rest/app/new-bangumi/itemList` | `bangumiId`、`pageSize`、`pageNo`、`mkey` | 番剧分集列表 |
| GET | `/rest/app/rank/channel` | `rankPeriod`、`channelId`、`mkey` | 频道榜单 |
| GET | `/rest/app/rank/hot` | `count`、`pcursor`、`mkey` | 热门榜 |
| GET | `/rest/app/rank/banana` | `rankPeriod` | 香蕉榜 |
| GET | `/rest/app/rank/condition` | 无 | 榜单条件 |
| POST | `/rest/app/favorite/resource/add` | `addFolderIds`、`resourceId`、`resourceType` | 收藏（登录） |
| POST | `/rest/app/favorite/resource/remove` | `delFolderIds`、`resourceId`、`resourceType` | 取消收藏 |
| POST | `/rest/app/favorite/folder/list` | `resourceId`（部分重载无参） | 收藏夹列表 |
| POST | `/rest/app/favorite/folder/add` | `name` | 新建收藏夹 |
| POST | `/rest/app/browse/history/list` | `pcursor`、`resourceTypes` | 历史记录 |
| POST | `/rest/app/browse/history/deleteAll` | `resourceTypes` | 清空历史 |
| GET | `/rest/app/arubamu/content/list` | `page`、`size`、`arubamuId` | 合辑内容 |
| POST | `/rest/app/arubamu/add` | `title`、`intro`、`coverImage`、`resourceType` | 新建合辑（ContributionService） |

#### 直播、IM 与长连接

App 内直播有两层：`AcFunApiService` 的 `/rest/app/live/*`（13 个路径，`api-new.app.acfun.cn`）负责直播列表、预约、频道、基础信息；`KwaiLiveService` 的 `/rest/zt/live/*`（51 个方法 / 50 个唯一路径，Azeroth）负责播放、送礼、弹幕/聊天、红包、付费直播、主播管理。

| 方法 | 路径 | 关键参数 | 说明 |
| --- | --- | --- | --- |
| POST | `/rest/app/live/info` | query `authorId` | 直播间基础信息（App 服务） |
| POST | `/rest/app/live/liveTabList` | `count`、`pcursor`、`filters` | 直播 Tab 列表 |
| POST | `/rest/app/live/channel` | `count`、`pcursor`、`filters` | 直播频道 |
| POST | `/rest/app/live/schedule/list` | `time` | 直播日程 |
| POST | `/rest/app/live/schedule/reserve` | `activityId`、`opType` | 预约直播 |
| POST | `/rest/zt/live/startPlay` | `authorId` | 开始播放（Azeroth） |
| POST | `/rest/zt/live/getPlayUrls` | `liveId` | 获取直播播放地址 |
| POST | `/rest/zt/live/audience/action/comment` | `liveId`、`content` | 直播间发言 |
| POST | `/rest/zt/live/gift/send` | `liveId`、`giftId`、`batchSize`、`comboKey` | 送礼 |
| POST | `/rest/zt/live/watchingList` | `liveId` | 在线观众 |
| POST | `/rest/zt/live/startPush` / `stopPush` | `body` / `liveId` | 主播推流控制 |
| POST | `/rest/zt/live/pay/wallet/balance` | 无 | 直播钱包余额 |

**长连接协议**：`KwaiLiveController("mainApp")` 创建 `KwaiLiveLink("mainApp")` 与 `KwaiLiveApi("mainApp")`；`KwaiLiveLink` 通过 `KwaiSignalManager` 发送 `Global.ZtLiveInteractive.CsCmd`、接收 `Push.ZtLiveInteractive.Message`，内部再解出 `ZtLiveCsEnterRoom`、`ZtLiveCsHeartbeat`、`ZtLiveCsUserExit` 等 protobuf 命令。`BaseLiveRoom` 维护进房/心跳定时器（默认 10 秒）。房间票据来自直播接口，进房失败/票据失效会触发重试或结束。

**IM 配置**：`KlinkHost.getZtCommonInfo()` 使用 `KPN=ACFUN_APP`、`KPF=ANDROID_PHONE`、`sub_biz=""`；`IMZtCommonInfo` 从 Azeroth 公共参数读取 KPN/KPF。`KwaiIMManager.connect()` 使用上文的 `apiSt`、`sid`、`ssecurity`；`KwaiIMConfig` 支持主/子业务、长心跳、消息处理器与扩展工厂。IM 附件上传服务的常量 `UPLOAD_SERVICE_HOST = upload.kuaishouzt.com`（`ResourceConfigManager`）。

**WS 地址说明**：APK 的 Java 代码没有直接写死 `wss://...`；KwaiLink 的 `KlinkConfig`/`KwaiLinkDefaultServerInfo` 使用默认服务器列表、备份 IP 和 `LinkProxyService`（`POST /api/mock/longConn/open/startService`）动态获取。当前 `acfunsdk` 使用的 `klink-newproduct-ws1/2/3.kuaishouzt.com` 属于既有调研结论，**本次静态样本无法直接确认**，建议用真机抓包复核后再更新 `AcFunSource.websocket_links`。

#### 投稿、上传与图片

| 方法 | 路径 | 关键参数 | 说明 |
| --- | --- | --- | --- |
| POST | `/rest/app/upload/ali/getToken` | `name`、`size`、`template` | 阿里云 OSS 上传凭证 |
| POST | `/rest/app/upload/ali/refreshToken` | `videoId` | 刷新上传凭证 |
| POST | `/rest/app/upload/ali/uploadFinish` | `uploadInfo`、`errorCode`、`errorMsg`、`requestId` | 完成上传 |
| POST | `/rest/app/image/upload/getToken` | `mKey`、`fileExtension` | 图片上传凭证 |
| POST | `/rest/app/image/upload/getUrlAfterUpload` | `token`、`bizFlag` | 图片上传后取 URL |
| POST | `/rest/app/upload/ksCloud/prepareUpload` | `resourceType` | 快手云上传准备 |
| POST | `/rest/app/upload/ksCloud/uploadFinish` | `resourceType`、`signature`、`token`、`errorCode`、`errorMsg` | 快手云上传完成 |
| POST | `/rest/app/contribute/createVideo` | `originalKey`、`fileName`、`vodType` | 创建视频稿件 |
| POST | `/rest/app/contribute/createDouga` | `channelId`、`creationType`、`videoKey`、`title`、`coverUrl`、`vodType`、`tags`、`tagNames`、`description`、`isJoinUpCollege`、`isKmovie`、`fansOnlyDesc`、`publishTime` | 发布视频稿件；人脸核验名单内 |
| POST | `/rest/app/article/contribute` | `channelId`、`realmId`、`creationType`、`title`、`tags`、`tagNames`、`description`、`coverUrl`、`detail` | 发布文章；人脸核验名单内 |
| POST | `/rest/app/article/update` | `articleId` 及上述文章字段 | 更新文章 |
| POST | `/api/upload/apply_video_upload` | `requestBody` | ksuploader 申请视频上传 |
| POST | `/api/upload/fragment` | `requestBody`、`fragment_id`、`content_md5`、`upload_token` | 分片上传 |
| POST | `/api/upload/complete` | `fragment_count`、`upload_token` | 完成上传 |

#### 任务、支付、配置与日志

| 方法 | 路径 | 关键参数 | 说明 |
| --- | --- | --- | --- |
| GET | `/rest/app/task/taskPanel` | 无 | 任务面板（需登录 + sign，现有 SDK 注释已提到） |
| GET | `/rest/app/task/reportTaskAction` | `taskType` | 上报任务 |
| GET | `/rest/app/task/receiveNewbieTaskAward` | `taskType`、`isTemporary` | 领新手任务奖励 |
| GET | `/rest/app/task/receiveTaskAward` | `taskType`、`isTemporary` | 领任务奖励 |
| GET | `/rest/app/task/receiveLimitedTaskAward` | `taskType` | 领限时奖励 |
| POST | `/rest/app/user/signIn` | `access_token` | App 签到（需登录 + sign） |
| POST | `/rest/app/user/hasSignedIn` | `access_token` | 是否已签到 |
| GET | `/rest/app/user/getSignInInfos` | 无 | 签到信息 |
| GET | `/rest/app/clock/r` | `access_token` | 未读/消息时钟 |
| POST | `/rest/app/pay/wallet/balance` | 无 | 钱包余额 |
| POST | `/rest/app/pay/deposit/prepay` | `productId`、`depositAmount` | 押金/保证金预支付 |
| POST | `/rest/app/banana/throwBanana` | `resourceId`、`resourceType`、`count` | 投蕉 |
| POST | `/rest/app/system/startup` | `access_token` | 启动配置 |
| GET | `/rest/app/abTest/config` | 无 | AB 实验配置 |
| GET | `/rest/app/system/speed` | 无（由测速/路由模块使用） | 测速；动态路径，不在 Retrofit 441 条清单内 |
| POST | `/rest/app/log/action` | `AbstractMessage`（protobuf） | 行为日志 |
| POST | `/rest/log/common/collect` | `byte[]` body | 通用日志上报 |
| POST | `/rest/app/search/log` | `AbstractMessage`（protobuf） | 搜索日志 |
| POST | `/rest/app/report/playContent` | `AbstractMessage`（protobuf） | 播放内容上报 |
| POST | `/rest/log/sdk/startup` | 由 Kanas SDK 发送 | Kanas 启动日志 |

`assets/push_config.json` 还给出 4 个推送回调：`/rest/infra/push/ack/acfun/arrive`、`/rest/infra/push/ack/acfun/click`、`/rest/infra/push/token/acfun/bind/android`、`/rest/infra/push/status/acfun/set`。`SafetyIdService` 的 `/safetyid` 用于安全 ID，`FreeTrafficService` 的 `/rest/zt/freeTraffic/...` 用于免流。

### 4.4 匿名只读抽样结果

抽样时间：2026-12-30；环境：单机出口，匿名（无登录、无 `access_token`、无 `sign`）；请求头使用 `User-Agent: acvideo core/7.11.0.1334(Xiaomi;MI 9;11)` 及第 3.3 节的公共 query/headers。每个接口只做少量只读请求（`comment/list` 额外换了 `sourceId` 复测），不写入任何账号数据。

| # | 方法 | 路径 | 关键参数 | HTTP | `result` | 观察 |
| ---: | --- | --- | --- | ---: | ---: | --- |
| 1 | GET | `/rest/app/configuration/navigationBar` | 无 | 200 | 0 | 2,025 字节；返回 `defaultBar`、`tabs`、`barOrder` 等 |
| 2 | GET | `/rest/app/search/recommend` | 无 | 200 | 0 | 2,848 字节；返回 `searchKeywords`、`requestId` |
| 3 | GET | `/rest/app/selection` | 无（省略 `mkey`） | 200 | 0 | 1,016,585 字节；返回 `vdata` |
| 4 | GET | `/rest/app/douga/info` | `dougaId=4741185` | 200 | 0 | 13,571 字节；返回 `title`、`videoList`、`user` 等 |
| 5 | GET | `/rest/app/search/video` | `keyword=猫`、`requestId=probe-1`、`sortType=1` | 200 | 0 | 193 字节；返回 `pCursor`、`totalNum` 等 |
| 6 | POST | `/rest/app/new-danmaku/list` | form：`resourceId=6430725`（videoId）、`resourceType=9`、`count=3` | 200 | 0 | 返回 `danmakus`、`pcursor`、`totalCount=592` 等；`4741185/resourceType=2` 时返回空列表 |
| 7 | POST | `/rest/app/selection/feed` | form：`pcursor`、`count=10` | 200 | 0 | 76,286 字节；返回 `body`、`pcursor` |
| 8 | POST | `/rest/app/discovery/feed/tags` | form：`pcursor`、`resourceCountPerTag=3` | 200 | 0 | 258,431 字节；返回 `tags`、`pcursor` |
| 9 | GET | `/rest/app/comment/list` | `sourceId=4741185`、`sourceType=2`、`count=5`、`showHotComments=1` | 200 | 105001 | 32 字节，`error_msg` 为空；换 `sourceId=6430725`（`videoList[0].id`）仍为 105001 |

结论：**8/9 返回 `result=0` 且响应非空**，说明公开读接口在匿名 + 无 `sign` 的条件下可用；`comment/list` 在当前参数下返回 105001，推测需要 `sign`、登录态或其他风控参数，未进一步尝试绕过。另测 `/rest/app/tag/feed`（`categoryId=0`）返回 `result=0` 但数据为空。该结果仅代表 2026-12-30 的一次抽样，不能推断所有接口或长期行为。

## 5. 与现有 acfunsdk 的对照与接入建议

### 5.1 覆盖对照

| 指标 | 现有 SDK | APK 7.11.0.1334 |
| --- | ---: | ---: |
| 接口声明来源 | `AcSource.apis` 142 项 + `app_apis` 15 项 | 24 个 Retrofit 服务 |
| 路径数（去重） | 154 | 423 个唯一路径 / 441 个方法 |
| 核心 App 路径 | `app_apis` 15 项 | `AcFunApiService` 278 个唯一路径 |
| 路径重合 | 20（含全部 15 个 `app_apis`；核心服务 14 个） | — |
| 未在 SDK 出现的 APK 路径 | — | 403 |

现有 SDK 以 PC Web 的 `/rest/pc-direct/...` 接口为主，App 则使用 `/rest/app/...`。两者在能力上有重叠（评论、弹幕、收藏、关注、历史、签到、任务），但参数和响应模型不同；App 还有大量 PC Web 没有直接对应的能力：`selection`/`discovery` 推荐流、`play/playInfo/m3u8V2`、`new-danmaku/list` 的 App 参数、短/长视频互动、App 任务面板、快手云上传等。

另需注意：现有 `app_apis` 同时使用 `api-new.app.acfun.cn` 与 `api-ipv6.acfunchina.com` 两个 host；APK 7.11 的 `HostProvider` 统一指向 `api-new.app.acfun.cn`。后续应把 App 接口统一到一个可配置的 base URL，并用契约测试验证，而不是继续混用历史 host。

### 5.2 优先级建议

| 优先级 | 接口范围 | 理由 / 前置条件 |
| --- | --- | --- |
| **P0：公开只读，已验证** | `selection/feed`、`discovery/feed/tags`、`selection`、`douga/info`、`search/video`、`new-danmaku/list`；已有的 `configuration/navigationBar`、`search/recommend` | 匿名、无 sign 即可返回 `result=0`；只需公共 query/headers，改造成本最低 |
| **P1：公开只读，待逐项验证** | `search/complex`、`search/user/article/bgm/album/tag/suggest`、`feed/profile`、`tag/feed`、`rank/channel`、`new-bangumi/detail`/`list`/`index`、`article/info`、`user/userInfo`、`comment/list`、`comment/sublist`、`play/playInfo/m3u8V2`/`mp4`、`live/info` | 多数应可匿名读，但需处理分页游标（`pcursor`/`pCursor`）与 `mkey`；`comment/list` 先解决 105001 或保留 Web 回退 |
| **P2：登录态 / 需 sign** | `user/personalInfo`、`relation/*`、`favorite/*`、`browse/history/*`、`task/taskPanel`、`user/signIn`、`clock/r`、`new-danmaku/add`、`comment/add` | 需要 `access_token` + `sign`；可能触发人脸核验；建议先做只读，写操作后置 |
| **P3：高复杂/高合规风险** | 支付/钱包/押金、直播付费/礼物/红包、手机号登录/SMS、人脸核验、投稿发布、`KSecurity`/`MXSec` 签名复现 | 依赖 native 安全 SDK、支付 SDK 与实名风控；不建议在第三方 SDK 中复刻 |

### 5.3 对 acfunsdk 的落地建议

1. **新增 App API 适配层**：在 `acfunsdk/app/` 下实现统一的 `AppApi` 请求构造器（公共 query/headers、`api-new.app.acfun.cn`、可选 `mkey`/`pcursor`），不要复用 PC Web 的 `pc-direct` 参数假设。
2. **先落 P0**：把已验证的 `selection/feed`、`discovery/feed/tags`、`douga/info`、`search/video`、`new-danmaku/list` 封装成只读方法，返回原始 dict，并提供分页辅助；用 `httpx.MockTransport` 增加离线契约测试。
3. **评论先保留 Web 回退**：`comment/list` 的 105001 尚未定位；在解决 `sign`/登录态前，继续用现有 `/rest/pc-direct/comment/list`，不要把 App 评论接口作为唯一实现。
4. **直播接口后置**：现有 Web 直播 API + WS 已覆盖主要能力；`KwaiLiveService` 需要 Azeroth 的 `__clientSign`/`__NS_sig3`，建议只在确有必要时接入，并保持 `AcSource.websocket_links` 可配置、以真机抓包复核。
5. **更新文档与清单**：把本报告的 CSV 作为接口清单基线；后续每新增一个 App 接口，在 `docs/api.md`/`docs/guide.md` 标注“匿名可用 / 需登录 / 需签名 / 待验证”。
6. **不要复刻安全 SDK 常量**：`SecuritySDKAppDelegate` 中的 KSecurity 初始化 appId/appKey 属于客户端安全材料，不应写入 SDK、测试或公开文档。

## 6. 风险、合规与隐私

- **范围**：本次只做静态解包、公开接口读取与文档整理；没有登录、没有写操作、没有绕过付费/DRM/风控、没有提取或使用账号凭据。
- **安全观察**：`AcFunRetrofitConfig` 的 `HostnameVerifier` 恒为 true，且存在空实现的 `UnSafeTrustManager`；静态上说明 TLS 主机名校验被弱化。`SecuritySDKAppDelegate` 硬编码了 KSecurity 初始化值；本报告不转录，也不应被复用。
- **风控**：写接口可能要求 `sign`，部分路径会触发人脸核验；`__NS_sig3` 依赖 native 安全 SDK。任何试图复现签名/绕过核验的做法都可能违反平台协议，本报告不建议。
- **隐私**：App 声明了位置、电话状态、相机、麦克风、存储等权限，并在隐私同意后可能采集 OAID、IMEI、MAC、Android ID 等标识；集成第三方推送、支付、人脸 SDK。接入或分发 SDK 时应遵守最小必要与本地隐私法规。
- **接口稳定性**：本报告对应 7.11.0.1334；接口、host、签名策略可能随版本变化。上线前应以当前 APK + 真机只读抓包复核，并设置合理限速与错误处理。

## 附录 A：证据索引

以下类路径均来自 JADX 反编译输出，便于在本地复核（APK 与反编译产物不提交仓库）：

| 主题 | 关键类 / 文件 |
| --- | --- |
| 域名 | `tv/acfun/core/common/domain/HostProvider.java`、`BaseHostProvider.java`、`DomainHelper.java`、`ServiceList.java` |
| 核心 API | `tv/acfun/core/refactor/http/service/AcFunApiService.java`、`ContributionService.java`、`LoginService.java`、`IdService.java` |
| 服务装配 | `tv/acfun/core/refactor/http/service/ServiceBuilder.java`、`AcFunRetrofitConfig.java`、`AcFunConverterFactory.java` |
| 公共参数 | `tv/acfun/core/refactor/http/AcFunParams.java`、`interceptors/AcfunParamsInterceptor.java`、`RandomInterceptor.java`、`HeaderInterceptor.java` |
| 签名/风控 | `tv/acfun/core/refactor/http/interceptors/SecureSignInterceptor.java`、`RecognitionInterceptor.java`、`tv/acfun/core/application/delegates/SecuritySDKAppDelegate.java`、`com/kuaishou/android/security/KSecurity.java` |
| 访客/登录令牌 | `tv/acfun/core/module/signin/VisitorUtils.java`、`tv/acfun/core/utils/MidgroundTokenManager.java`、`tv/acfun/core/model/sp/SigninHelper.java` |
| 直播 | `com/kwai/middleware/live/api/KwaiLiveService.java`、`com/kwai/middleware/live/link/KwaiLiveLink.java`、`KwaiLiveLinkConstants.java`、`tv/acfun/core/application/delegates/LiveAppDelegate.java` |
| IM / 长连接 | `tv/acfun/core/module/message/im/IMHelper.java`、`com/kwai/chat/kwailink/adapter/KlinkHost.java`、`com/kwai/chat/sdk/IMZtCommonInfo.java`、`com/kwai/imsdk/KwaiIMManager.java` |
| Azeroth | `com/kwai/middleware/azeroth/network/BaseApiParams.java`、`net/handler/AzerothParamProcessor.java`、`tv/acfun/core/common/azeroth/AzerothInitCommonParams.java`、`AzerothInitApiParams.java` |
| 推送/日志 | `assets/push_config.json`、`tv/acfun/core/application/delegates/KanasAppDelegate.java`、`com/kwai/kanas/h/a.java` |
| 错误码 | `tv/acfun/core/refactor/http/exception/AcFunErrorCode.java`、`model/ApiResponse.java` |

## 附录 B：最小匿名请求示例

以已探测成功的导航栏接口为例（仅演示公共参数；实际使用时应按需替换设备参数）：

```shell
curl 'https://api-new.app.acfun.cn/rest/app/configuration/navigationBar?product=ACFUN_APP&socName=Qualcomm%20Snapdragon%20855&boardPlatform=cepheus&appMode=0&app_version=7.11.0.1334&sys_name=android&sys_version=11&market=oppo' \
  -H 'User-Agent: acvideo core/7.11.0.1334(Xiaomi;MI 9;11)' \
  -H 'appVersion: 7.11.0.1334' \
  -H 'acPlatform: ANDROID_PHONE' \
  -H 'productId: 2000' \
  -H 'deviceType: 1' \
  -H 'did_tag: acfun-research-probe'
```

该请求不需要 `sign` 或登录态；需要登录/写操作的接口请按第 3.5 节补齐 `access_token`、`sign` 与 Cookie，并自行评估风控与合规。

---

修订记录：v1.0（2026-12-30）初版；样本 7.11.0.1334；接口清单 441 条 / 423 唯一路径。
