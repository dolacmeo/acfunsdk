# acfunsdk WebSocket 完整整合实施计划

- 状态：已复盘（待实施）
- 分支：`develop-ws`
- 日期：2026-12-29
- 目标版本：`0.10.0`
- 旧实现参考：[dolaCmeo/acfunsdk-ws](https://github.com/dolaCmeo/acfunsdk-ws) `v0.1.4`（2022-10-10）
- 最新参考：[wpscott/AcFunDanmaku](https://github.com/wpscott/AcFunDanmaku) `v3.0.0`（2026-12-14）

## 1. 目标与约束

### 1.1 目标

1. **完整整合**：只发布一个 `acfunsdk` 包，默认安装即可使用；用户不再需要安装或导入 `acfunsdk-ws`，继续通过原有 SDK 对象（`Acer`、`AcLiveUp` 等）使用能力。
2. **实现现有 ws 项目的全部功能**：直播 WebSocket（进房、心跳、弹幕/礼物/点赞/状态等事件）、直播 Reader/屏幕输出/评论落盘、IM WebSocket 的 6 个现有方法（会话列表、创建会话、关闭会话、拉取历史消息、发文本、发图片），以及底层连接/协议编解码能力。
3. **WS 部分独立**：WS 代码集中在 `acfunsdk/ws/` 子包；HTTP 核心模块不在模块顶层导入 WS；只有少量公开方法在调用时懒加载；WS 不反向 import `Acer`/页面类，只通过端口（数据对象/回调）交互。
4. **保持原有能力**：不改变现有 HTTP API 的行为；`push_danmaku()`、`like()`、`send_gift()` 等继续走 HTTP；不改变 `Acer.uid` 的既有行为。真实访客接口实测 `uid` 为 `int`，但离线夹具/部分 token 场景可能是字符串；WS 边界统一 `int(uid)` 以兼容两种输入。
5. **可验证**：补齐离线协议测试、连接/重连测试、IM 请求响应测试、真实访客直播集成测试（可跳过）和 Python 3.10–3.14 构建/导入测试。

### 1.2 非目标

- 不把 `AsyncAcer` 的 WS 能力作为本期目标；原 `acfunsdk-ws` 只有同步/回调实现，本期先保证同步 API 完整。
- 不扩展到原 ws 项目没有的 IM 功能（群管理、搜索、回执、语音等 410 个 proto 对应的全部命令）；只实现原 `AcIM` 的 6 个方法与支撑它们的响应/推送闭环。
- 不把现有直播 HTTP 写操作迁移到 WS，也不改动 HTTP 接口。
- 不引入 TCP 连接方式；只整合原项目的 WebSocket 路径。

### 1.3 代码风格与文档约定（沿用现有 SDK）

- 模块文件保留 `# coding=utf-8`、模块 docstring、`__author__`；使用 `from __future__ import annotations` 与 Python 3.10 联合类型（如 `int | str | None`）。
- 公共类名沿用现有体系：`AcLiveRoom`、`AcLiveScreen`、`AcLiveDanmaku`、`AcIM`、`AcLiveReader`、`AcWebSocket`；事件/数据对象用 `LiveEvent`、`IMEvent`；方法/属性用 `snake_case`，内部辅助用 `_` 前缀。不把 `LiveSession` 作为主类名。
- 每个公共类、方法、属性必须有中文描述式 docstring：一句话说明用途，有参数/返回/异常时补充说明。写法对齐现有 `AcLiveUp.push_danmaku()`、`AcLiveUp.gift_list()`：

  ```python
  def watch(self, *, on_event=None, ...):
      """观看直播：创建 AcLiveRoom 会话，供 with/start 进入直播间。"""
  ```

- 返回值沿用现有风格：原始 JSON 用 `dict`/`list`，成功用 `bool`，原始响应放 `raw_data`；公共 API 不暴露 protobuf 对象，事件 payload 用 dict，无法解析的原始数据放 `raw_data`。
- 异常沿用现有体系：连接/超时继承 `AcExploded`，协议/数据继承 `TingBuDong`，未登录用 `NotInCar`，未开播用 `RuntimeError`（与 `LiveItem.m3u8_url` 一致）；不新增用户必须重新学习的顶层异常体系。
- 库代码不 `print`，统一 `logging`；打印只在 `AcLiveScreen`/示例；不使用类级可变默认值，状态放实例/连接内。
- 公共 API 最小化：`_ports.py`、`_adapters.py`、`WsAuth`、`RoomSnapshot` 不导出；`acfunsdk/ws/__init__.py` 只导出用户直接使用的类、事件和异常。
- 文档对齐 `docs/api.md` 现有表格（`成员 | 类型/签名 | 说明`）与 `docs/guide.md` 可运行示例；每个公开成员至少有一条说明和一个示例；README/开发文档同步。
- 测试风格沿用现有 `pytest` + fake transport（类似 `httpx.MockTransport`），测试命名 `test_...`，断言公开行为而非内部实现。

## 2. 现状调查

### 2.1 目标项目能力清单

| 旧模块/入口 | 现有能力 | 备注/需要修正的问题 |
| --- | --- | --- |
| `AcWebSocket`（`acws.py`） | 随机选择 4 个 WSS 地址；注册、ClientConfigGet、KeepAlive、Ping/Pong；`run()`、`close()`、`restart()`、`task()` | `run()` 阻塞；类级共享 `tasks`/`commands`；无可靠重连；`encode()` 对包括 Push Ack 在内的每次发送都自增 seqId |
| `AcLiveRoom`（`aclive.py`） | `enter_room(uid)`；注册完成后进房；EnterRoomAck 后发心跳 | 参考实现只在 EnterRoomAck/心跳 Ack 时发空推送；按 `docs/README.md:80-81`，每个 `Push.ZtLiveInteractive.Message` 都应回空 Push 且回显收到的 seqId。新实现必须按协议逐条 Ack，不能把心跳 Ack 当推送 Ack |
| `AcLiveScreen` | 读取礼物表，使用 `AcLiveReader` 格式化并打印 | 直接 `print`，不适合作为库默认行为；依赖 `AcLiveUp.gift_list()` |
| `AcLiveDanmaku` | 仅过滤 `CommonActionSignalComment`，追加写入 `{uid}_{createTime}.log` | 使用 `AcLiveUp.raw_data['createTime']`，不是 `LiveItem`；模板 `{time}\t{user}\t{content}`，`time_tans=False,userid_only=True,type_name=False` |
| `AcLiveReader`（`reader.py`） | 解析评论、点赞、进房、关注、礼物、状态/通知；支持 `filters`、`output_temp`、`type_name`、`time_tans`、`userid_only`、`gift` | 输出字符串列表；`status`/`notices`/`temps` 为类级可变对象；`CommonActionSignalRichText` 不在 `signal_decodes`，实际只打印原始项，不产生格式化行 |
| `AcIM`（`acim.py`） | `im_get_sessions()`、`im_session_start(uid)`、`im_session_close(uid)`、`im_pull_message(uid,minSeq,maxSeq,count)`、`im_send(uid,content)`、`im_send_image(uid,image_data)` | `reader` 为空实现；响应/推送未路由；方法实际返回 `None`；图片上传依赖 `acer.client`/`update_token` |
| `ProtosMaker`（`models/utils.py`） | 帧头解析、AES-CBC、Protobuf 编解码、gzip 解压；Register/ClientConfig/KeepAlive/Ping/Unregister；IM 的 Session/SessionCreate/SessionRemove/PullOld/Message/MessageContent/MessageImage/UserGroupList；直播进房/心跳/推送 | 手写核心约 900 行；依赖旧 protobuf/proto-plus；导入 `pyext._message`；`decode` 用当前 `seqId < 2` 猜 Upstream/Downstream，未用 `PacketHeader.flags` |
| `protos/` + `models/` | 492 个 `.proto`、492 个 `_pb2.py`；IM 410 个、Live 82 个 | 总计约 0.79 MB / 1004 个文件；`protos/` 是运行时不需要的源文件；当前无重复完全限定符号 |
| `docs/` | 直播协议流程、mkey 资料、2418 条 2020 年抓包（`ws.json`） | 抓包时间较久，只能作参考/夹具来源，不能直接作为当前服务端断言；不提交 1 MB 原件 |

> 说明：以上是旧 `acfunsdk-ws` 的能力清单。最新 `AcFunDanmaku v3.0.0` 已对协议、端点和 IM 行为做了多处更新，新实现以 2.4 的采纳结论为准。

### 2.2 当前项目接入点

- 认证：登录态 `tokens` 有 `ssecurity`、`api_st`、`api_at`；访客有 `userId`、`ssecurity`、`visitor_st`；`did`、`uid`、`is_logined` 已有。见 `acfunsdk/base.py` 的 `_get_personal()`、`uid`、`update_token()`。
- 直播：`AcLiveUp.live`（`LiveItem`）已有 `liveId`、`availableTickets`、`enterRoomAttach`、`is_open`；`AcLiveUp.raw_data` 有 `createTime`；`gift_list()` 已有。见 `acfunsdk/page/live.py`。
- 地址：`AcSource.websocket_links` 当前有 4 个混合 WSS 地址（含 kwaizt）；最新参考使用 `ws1/ws2/ws3.kuaishouzt.com` 依次尝试。`AcSource.apis['im_image_upload']` 已存在。见 `acfunsdk/source.py`。
- 工厂：`AcFun`（`acer.acfun`）已有 `AcLiveUp`、`AcLive` 等工厂方法；适合新增 `AcIM()`，直播入口适合挂到 `AcLiveUp.watch()`。
- 生命周期：`Acer.close()` / 上下文管理器已有，目前只关闭 `httpx.Client`；决定由 `Acer.close()` / `logout()` 联动关闭其创建的活跃 WS 会话。
- 测试与 CI：现有离线测试使用 `httpx.MockTransport`/monkeypatch；CI 覆盖 Python 3.10–3.14；`mypy` 只检查配置的子集；`ruff` 检查 `acfunsdk tests examples`。
- 文档与版本：当前版本 `0.9.9`；`docs/development.md` 将 `acfunsdk-ws` 列为独立伴随包，并说明 `0.9.x` 不引入破坏性 API 变更。

### 2.3 已确认的问题与验证结果

1. **访客 uid 类型需兼容**：真实访客接口实测 `Acer.uid` 为 `int`（`1000000288905388`）；但离线夹具/部分 token 场景为字符串，原 `ProtosMaker.BasicRegister_Request()` 直接赋给 protobuf `int64`，字符串场景会抛 `TypeError`。WS 边界统一 `int(uid)`。
2. **依赖锁死**：原项目固定 `protobuf==3.20.1`、`proto-plus==1.22.1`，并导入 `google.protobuf.pyext._message`；实测 Python 3.10 + 原 pin 可导入，Python 3.14 + 原 pin 导入失败，Python 3.10 + protobuf 7.37.1 也失败。
3. **连接生命周期不完整**：`run_forever()` 阻塞在 `enter_room()` 调用链中；`AcWebSocket.tasks/commands`、`AcLiveReader.status/notices/temps` 为类级共享；心跳回调里 `time.sleep(4)`；`ZtLiveScTicketInvalid` 未处理；用 `past_time` 判断进房，可能对未开播房间也建立连接。
4. **IM 只是发包壳子**：`AcIM.reader` 为 `pass`，6 个方法无法拿到解析后的响应，也没有推送事件；`im_send_image` 固定 300×300 尺寸。
5. **封装问题**：`models/Im/__init__.py`、`models/Live/__init__.py` 修改 `sys.path`；pb2 使用扁平 `import X_pb2`；WSS/上传地址重复硬编码；`sessKey` 写回 `acer.tokens`；没有测试/示例/CI；vendored `blackboxprotobuf` 无许可头且含硬编码的 `acfun.libs...` 模块路径。
6. **真实直播 spike（2026-12-29，旧参考代码 + Python 3.10 + 原 pin）**：成功进入一个当前开播直播间并收到 4 条 `ZtLiveScStateSignal` 推送（`CommonStateSignalDisplayInfo`、`CommonStateSignalTopUsers`、`AcfunStateSignalDisplayInfo` 等）后关闭。说明直播握手/推送链路当前仍可用；IM 响应命令/类型尚未用登录态验证，需在阶段 0/3 前验证。

### 2.4 最新 AcFunDanmaku v3.0.0 对照与采纳结论

最新参考仓库已更新到 `v3.0.0`（2026-12-14），相比 2022 年的 `acfunsdk-ws` 有以下关键变化。新实现以本节结论为准，旧 ws 仅作为待迁移能力清单。

| 主题 | 最新参考实现（AcFunDanmaku v3.0.0） | 对计划的采纳/修订 |
| --- | --- | --- |
| 传输 | 直播与 IM 均走 klink WebSocket；`ws1/ws2/ws3.kuaishouzt.com` 依次尝试；WebSocket 每条二进制消息就是一个完整帧；直播不再走 TCP；WebSocket 层 `KeepAliveInterval=0`，以协议心跳为主 | 端点改为 `ws1/ws2/ws3.kuaishouzt.com` 顺序回退；`Origin` 改为 `https://live.acfun.cn`；`User-Agent` 为 `kuaishou 1.9.0.200`；关闭默认 WS ping；不实现 TCP |
| 握手 | WS 直接 `Basic.Register`，没有 `Basic.Handshake`（仅已移除的 TCP 使用）；直播 Register 成功后发 KeepAlive + EnterRoom；IM Register 成功后发 ClientConfigGet + Message.Session | 直播不再以 ClientConfigGet 为进房前置；IM 注册后自动拉会话列表；握手步骤按角色区分 |
| 身份 | 直播：KPN `ACFUN_APP.LIVE_MATE`、KPF `WINDOWS_PC`、SubBiz `mainApp`；IM：KPN `ACFUN_APP`、KPF `PC_WEB`、SubBiz 空、AppId 0；`sdkVersion=2.13.11-rc.2`、`linkVersion=2.13.8`；IM deviceId 为稳定的 `web_`+SHA256(机器\|用户) 前16 | 身份参数配置化；默认采用最新参考值，阶段 0 用真实访客 A/B 验证旧 KPN（本次 spike 已验证旧值可用）与最新值；IM 稳定 did 由适配器提供（现有 `Acer.did` 需确认是否稳定） |
| 帧/加密 | magic `ABCD0001` + header/payload 长度；校验 header/payload 长度与 `decodedPayloadLen`；AES-CBC/PKCS7；service token 按 UTF-8 原样发送，不 base64 解码；`ssecurity` base64 解码为密钥；gzip 解压上限 8 MiB | 采纳全部校验；gzip 设置 8 MiB 上限；接收固定解析 DownstreamPayload、发送固定 UpstreamPayload，不再用 `seqId`/`flags` 猜方向；`flags` 仅保留字段 |
| 协议树 | 493 个 proto（411 IM + 82 Live）；新增 `OriginalImage.proto`；15 个文件有更新，包括 `RegisterResponse`（字段 9/10 是采样率、字段 11 才是 `accessPointsConfigWs`）、`ImcMessageType`（新增 HTML_TEXT=16、TEMPLATE_MESSAGE_PLACE_HOLDER=102）、直播时间/序号字段改 `uint64/uint32`、`ZtLiveScStatusChanged` 枚举改名 | 使用最新参考的 proto 树（493 个）重新生成，不沿用旧 ws 的 492 个；旧 `RegisterResponse_pb2` 会把字段 9 当 WS 地址，属于必须修复的协议偏差 |
| 直播流程 | 每个 Push（含 status/ticket/unknown）都回空 Push Ack：`PacketHeader.seqId` 回显收到的 seqId，`UpstreamPayload.seqId` 保持当前值、不递增；心跳定时器间隔取 EnterRoomAck（缺省 10s），`HeartbeatSeqId % 5 == 4` 时发 KeepAlive；关闭/终态发 UserExit + Unregister；ticket 失效轮换下一张并重新 EnterRoom | 采纳；Push Ack 的 payload seq 语义按最新实现修正（仅 header 回显、不新增 seq）；关闭增加 UserExit；ticket 循环轮换，连续失败再 refresh/终止；直播自动重连是计划新增能力，参考项目未实现，默认开启但可关闭 |
| IM 流程 | 独立 socket；Register 后 ClientConfigGet + Message.Session（categoryId=0）；会话列表为空时带显式空 SyncCookie 重试一次；PullOld 默认 20 条；Push.Message 解析；`Push.Sesssion`（服务端三 s 拼写）、`Push.SyncSession`、`Push.DataUpdate`、`Push.Message.PassThrough`、`Push.Channel.*`、`Push.Group.*` 暴露为未处理推送；未知 contentType 暴露事件，PlaceHolder 跳过；会话归属 `fromUid==self?toUid:fromUid`；重连 2/4/8/16/32 秒、最多 5 次；LoginRequired/Disabled 不重连 | 采纳接收/会话/重连/状态语义；`AcIM` 注册后自动发 ClientConfigGet + Message.Session，缓存 sessions；保留旧 `im_pull_message(count=10)` 默认，另提供最新参考的 20 默认别名；保留目标项目的 6 个方法，其中发送/图片上传最新参考未实现，需按旧协议实现并单独验证 |
| 其他 | 最新参考新增二维码登录、用户资料缓存、通知轮询/角标、NativeAOT 等，不属于目标 ws 项目 | 不纳入本期范围，仅确认不影响 WS 集成 |

## 3. 范围与旧能力映射

### 3.1 旧能力到新落点

| 旧能力/符号 | 旧签名/属性 | 新落点 | 迁移说明 |
| --- | --- | --- | --- |
| `AcWebSocket` | `AcWebSocket(acer, ws_links=None)`；`run/close/restart/task/ans_task/reader`；`ws_link/tasks/commands/is_register_done/is_close` | `acfunsdk.ws.AcWebSocket` + `connection.py` | 保留类名、构造参数和公开方法；`run()` 阻塞、`restart()` 重连；`task/ans_task` 保留为内部/高级接口；类级状态改为实例属性 |
| `AcLiveRoom` | `AcLiveRoom(acer, ws_links=None)`；`enter_room(uid)`、`reader`、`output` | `acfunsdk.ws.AcLiveRoom` | `AcLiveRoom` 为直播主入口（`watch()` 返回已配置实例）；保留 `enter_room()` 旧阻塞语义（内部 `start()` 后 `join()`） |
| `AcLiveScreen` | `enter_room(uid, msg_temp=None, filters=None)`；`display(data)`；`live_reader/live_obj` | `acfunsdk.ws.AcLiveScreen` + `watch(on_event=...)` | 保留打印能力与旧签名；默认 `watch()` 不打印；礼物表通过 `GiftProvider` 注入 |
| `AcLiveDanmaku` | `enter_room(uid, log_path)`；`log_file_path/live_reader/live_obj` | `acfunsdk.ws.AcLiveDanmaku` + `watch(log_path=...)` | 保留评论过滤与 `{uid}_{createTime}.log` 命名；`createTime` 来自 `AcLiveUp.raw_data`；与 `watch(log_path)` 共用同一实现 |
| `AcLiveReader` | 配置项 `filters/output_temp/type_name/time_tans/userid_only/gift`；`status/notices/temps` | `acfunsdk.ws.AcLiveReader` | 保留配置项与格式化结果；改为实例隔离；`RichText` 保留为原始 `LiveEvent`，不冒充旧 Reader 会格式化 |
| `AcIM` | `AcIM(acer, ws_links=None)`；6 个 `im_*` 方法；`reader` | `AcFun.AcIM()` + `acfunsdk.ws.AcIM` | 保留旧方法名与参数；补充响应关联、错误、推送事件和返回解析结果；`reader` 兼容回调 |
| `ProtosMaker` | `BasicRegister_Request`、`ClientConfigGet_Request`、`KeepAlive_Request`、`Unregister_Request`、`BasicPing_Request`、`MessageSession_Request`、`SessionCreate_Request`、`SessionRemove_Request`、`UserGroupList_Request`、`MessagePullOld_Request`、`Message_Request`、`MessageContent_Request`、`MessageImage_Request`、`ZtLiveInteractive_CsCmd`、`ZtLiveCsEnterRoom_Request`、`ZtLiveCsHeartbeat_Request`、`ZtLiveInteractiveMessage_Request` | `acfunsdk.ws.codec.ProtosMaker` | 保留全部现有 Request 方法；新增最新参考使用的 `ZtLiveCsUserExit` 请求；移除旧依赖与 `pyext` 类型判断 |
| 旧子模块导入 | `acfunsdk_ws.acws`、`.aclive`、`.acim`、`.reader`、`.models.utils` | 旧包 shim | 旧仓库过渡版本覆盖顶层与子模块导入路径并标 deprecated；本仓库不维护旧路径 |
| `ws.json` | 2418 条 2020 抓包 | 测试夹具/参考 | 不提交原件；如使用，仅裁剪少量非敏感帧并注明来源；优先使用合成帧 |

> 协议定义以最新 `AcFunDanmaku v3.0.0` 的 493 个 proto 为准（含 `OriginalImage`、`ImcMessageType` 新值、`RegisterResponse` 字段修正、直播 `uint64/uint32` 字段）；旧 ws 的 492 个 proto 不再作为生成基线。

### 3.2 范围边界

- **直播**：完整接收事件流 + Reader 格式化 + Screen 打印 + Danmaku 评论落盘；包含原协议中 `ZtLiveScActionSignal`、`ZtLiveScStateSignal`、`ZtLiveScNotifySignal`、`ZtLiveScStatusChanged`、`ZtLiveScTicketInvalid` 的解析。
- **IM**：原 `AcIM` 的 6 个方法全部实现并可用；补充 `Push.Message` 推送消费、请求响应关联、文本/图片内容解码；不扩展群组/搜索/回执等原项目未实现的方法。
- **底层**：保留 `AcWebSocket`、`ProtosMaker`、`AcLiveReader` 等底层类名，保证原 ws 项目公开导出的能力都能在新包找到对应实现。
- **不在本期**：`AsyncAcer` 的 WS 入口、独立 `acfunsdk-ws` 包的新功能、全部 IM proto 的封装、TCP 协议。

## 4. 架构设计

```text
用户代码
  ├─ acer.acfun.AcLiveUp(uid).watch()  -> AcLiveRoom
  ├─ acer.acfun.AcIM()                 -> AcIM
  └─ from acfunsdk.ws import ...       -> 底层兼容类
            │ 懒加载（方法内部 import）
            ▼
acfunsdk/ws/  （独立子包）
  _ports.py      内部端口协议（CredentialProvider / RoomProvider / GiftProvider / ImageUploader）
  _adapters.py   内部默认适配器（不 import Acer/page；只读快照/回调）
  auth.py        WsAuth / RoomSnapshot 数据对象
  codec.py       帧/AES/Protobuf 编解码（不 import 页面/连接）
  connection.py  WebSocket 连接、注册、seq/响应关联、Ack、心跳、重连、事件队列
  live.py        AcLiveRoom / AcLiveScreen / AcLiveDanmaku
  im.py          AcIM / IM 请求响应 / Push.Message 事件
  reader.py      AcLiveReader 格式化与过滤
  exceptions.py  WS 异常
  _proto/        重新生成的 pb2（相对导入）
  _vendor/       （仅在许可确认后）blackboxprotobuf
            │
            ▼
websocket-client + pycryptodome + protobuf + filetype
```

### 4.1 端口契约（解决“WS 独立”与 HTTP 需求的冲突）

`acfunsdk/ws/_ports.py` 定义以下内部 Protocol；`acfunsdk/ws/_adapters.py` 提供默认适配器（只通过传入对象的属性/方法工作，不 `import acfunsdk.base` / `acfunsdk.page`；可 import 静态的 `AcSource`）；两者不对外导出：

- `CredentialProvider.auth() -> WsAuth`：每次连接/重连取最新凭据快照。
- `RoomProvider.snapshot() -> RoomSnapshot`、`RoomProvider.refresh() -> RoomSnapshot`：读取/刷新房间信息与票；`RoomSnapshot` 显式包含 `uid`、`live_id`、`create_time`、`is_open`、`enter_room_attach`、`tickets`、`author_uid`。`create_time` 来自 `AcLiveUp.raw_data['createTime']`，`live_id/enter_room_attach/tickets/is_open` 来自 `LiveItem`。
- `GiftProvider.gifts() -> dict`：`AcLiveScreen` / `watch(gift_provider=...)` 使用；默认适配器调用 `AcLiveUp.gift_list()`。
- `ImageUploader.upload(target_uid: int, image_data: bytes) -> dict`：默认适配器使用 `acer.client.post` + `acer.update_token` + `AcSource.apis['im_image_upload']`；`im.py` 不直接碰 `acer.client`。

**唯一组装点**：`AcLiveUp.watch()` 组装 `CredentialProvider`/`RoomProvider`/`GiftProvider` 并注入 `AcLiveRoom`；`AcFun.AcIM()` 组装 `CredentialProvider`/`ImageUploader` 并注入 `AcIM`。`acfunsdk/ws/*` 只调用这些端口；测试全部使用 fake 端口。

### 4.2 模块职责

- `auth.py`：定义 `WsAuth`（`uid:int`、`did`、`is_logined`、`ssecurity`、`visitor_st`、`api_st`）和 `RoomSnapshot`；不修改 `Acer` 状态。
- `codec.py`：纯编解码；保留 `ProtosMaker` 名称；包含 `encode/decode`、AES、帧头、gzip、`ProtosMap`；不访问网络、不启动线程。接收固定解析 `DownstreamPayload`、发送固定构造 `UpstreamPayload`，不再用 `seqId` 或 `flags` 猜方向；校验 magic `ABCD0001`、header/payload 长度、`decodedPayloadLen`、截断/尾随字节；支持 encryptionMode 0/1/2；service token 按 UTF-8 原样发送，`ssecurity` base64 解码为密钥；gzip 解压上限 8 MiB；`encodingType` 为 LZ4（不支持）时保留原始 payload/报明确错误。Repeated 字段按通用迭代处理，不依赖 `RepeatedScalarFieldContainer`/`pyext` 类型。未知消息保留原始 payload（base64），vendored `blackboxprotobuf` 仅在许可确认后启用。使用最新 `AcFunDanmaku v3.0.0` 的 proto 树（493 个，含 `RegisterResponse` 字段 11 修正与直播 `uint64/uint32` 字段）。
- `connection.py`：通用连接管理；`connect()` 完成 WebSocket 连接和按角色区分的握手：直播 `Basic.Register -> KeepAlive -> EnterRoom`，IM `Basic.Register -> Basic.ClientConfigGet -> Message.Session`；WS 直接 Register，无 Handshake；`request(command, payload, response_type=...)` 按 `(seqId, expected_command)` 等待响应；`send(command, payload)` 发送不等待；`send_ack(seq_id, command, payload)` 使用指定 header seqId 发送、不分配新 seqId；接收循环分发响应/推送/直播 Ack。关闭默认 WebSocket ping（协议心跳为主）；`origin` 默认 `https://live.acfun.cn`，`User-Agent` 为 `kuaishou 1.9.0.200`，允许构造参数覆盖；端点按 `ws1/ws2/ws3.kuaishouzt.com` 顺序回退；支持注入 clock/sleep/WebSocket 工厂以便测试。
- `live.py`：`AcLiveRoom` 为直播主入口；处理进房、EnterRoomAck、心跳定时、**每个直播推送的显式 Ack**、`ZtLiveScTicketInvalid` 轮换、`ZtLiveScStatusChanged`；把原始信号解析为 `LiveEvent` 并放入事件队列；关闭/终态发送 `UserExit` + `Unregister`。
- `im.py`：`AcIM` 为 IM 主入口；实现 6 个方法；`Message.Session`、`Session.Create`、`Message.PullOld`、`Message.Send`、`Message.SessionRemove` 的响应关联；`Push.Message` 进入事件队列；`Push.Sesssion`（服务端三 s 拼写）等未处理推送、未知 contentType 以事件暴露而非吞掉；文本/图片内容编解码；图片上传走注入的 `ImageUploader`；`clientSeqId` 使用唯一单调值；注册后自动 `ClientConfigGet + Message.Session`，会话列表为空时带显式空 SyncCookie 重试一次。
- `reader.py`：`AcLiveReader` 实例化后持有自己的 `status/notices/temps/gift_data/filters/config`；输出格式化字符串；可独立用于原始事件列表。
- `exceptions.py`：沿用现有 SDK 异常语义，`WSConnectionError` / `WSClosed` / `WSTimeoutError` 继承 `AcExploded`，`WSProtocolError` / `WSRemoteError` 继承 `TingBuDong`；登录继续用 `NotInCar`；不另造一套用户必须重新学习的异常体系。
- `__init__.py`：导出 `AcLiveRoom`、`AcLiveScreen`、`AcLiveDanmaku`、`AcLiveReader`、`AcIM`、`AcWebSocket`、`ProtosMaker`、`LiveEvent`、`IMEvent`、异常类；不导出 `_ports`/`_adapters`/`WsAuth`/`RoomSnapshot`，不导入 `Acer`/页面类。

### 4.3 依赖方向

- `acfunsdk/page/live.py` 的 `AcLiveUp.watch()` 在方法内部 `from ..ws.live import AcLiveRoom`；`acfunsdk/page/__init__.py` 的 `AcFun.AcIM()` 在方法内部 `from ..ws.im import AcIM`。
- `acfunsdk/ws/*` 不 `import acfunsdk.base`、不 `import acfunsdk.page`；只依赖端口、数据对象和 `AcSource` 静态配置。
- `acfunsdk/__init__.py` 保持只导出 `Acer`、`AsyncAcer`；`import acfunsdk` 不加载 WS 重依赖。
- `Acer` 不导入 `ws`；联动关闭通过 `weakref.WeakSet` 注册表和鸭子类型 `close()` 实现：`AcLiveUp.watch()` / `AcFun.AcIM()` 创建会话时向 `Acer` 注册，`Acer.close()` / `logout()` 逐个关闭；不产生反向依赖。

### 4.4 连接、Ack、心跳与生命周期契约

- **启动**：`AcLiveUp.watch()` 只构造 `AcLiveRoom`（不连接）；`with live.watch() as room:` 的 `__enter__` 调用 `start()`，等待 EnterRoomAck 后返回；`start(timeout=...)` 握手/进房失败直接抛 `WSConnectionError`/`WSProtocolError`。`AcIM.start()` 等待 Register 完成；注册成功后自动 `ClientConfigGet + Message.Session`，首次会话列表到达后 `ready=True`。`events()` 在未启动时自动 `start()`。
- **状态属性**：直播 `connected` 表示 Register 完成；`is_open` 表示 EnterRoomAck 已收到且会话未关闭；IM `connected` 表示 Register 完成，`ready` 表示首次会话列表已到达。
- **正常结束**：`close()` 后 `events()` 迭代器正常结束（StopIteration）；`LIVE_CLOSED`/`LIVE_BANNED`/ticket 耗尽且 refresh 失败等终态先产出 `status` 事件再正常结束。**异常结束**：不可恢复错误产出 `error` 事件后抛 WS 异常（连接类继承 `AcExploded`，协议类继承 `TingBuDong`）；自动重连期间继续产出 `status` 事件，不结束迭代器。
- **关闭**：`close()` 停止定时器；直播尽力发送 `UserExit` + `Unregister`，IM 尽力发送 `Unregister`；关闭 WebSocket、唤醒所有 pending（抛 `WSClosed`）和阻塞的 `events()`；`join(timeout)` 等待读取/分发线程退出。
- **线程**：读取线程只做协议处理/入队，不执行用户代码。`events()` 由调用线程消费；若传入 `on_event`，由独立 dispatcher 线程消费并调用；`on_event` 与 `events()` 二选一（同时使用抛 `ValueError`）。回调异常捕获并记录，不杀死 dispatcher。
- **队列**：默认无界（`max_queue_size=0`）；可配置正数上限，满时丢弃最旧事件、递增 `dropped_events` 并产生（限频）`WSBackpressure` 状态事件，不阻塞读取线程。`log_path` 由会话内部日志队列处理，可与 `events()`/`on_event` 并用。
- **推送 Ack（P0，按最新参考修正）**：每收到一个 `Push.ZtLiveInteractive.Message`（包括 status/ticket/unknown），由 `live.py` 负责恰好回一次空 `Push.ZtLiveInteractive.Message`，使用连接层的 `send_ack(received_seq_id, ...)`；`PacketHeader.seqId` 回显收到的 seqId，`UpstreamPayload.seqId` 保持当前值、不分配新 seqId、不递增连接 seqId（与最新 `PushMessageResponse` 一致）。解析失败也保留 raw_data 并尽量回 Ack；心跳 Ack 不触发 Push Ack；非直播推送不误 Ack。
- **心跳**：EnterRoomAck 读取 `heartbeatIntervalMs`（缺失/<=0 回退 10 秒）；按定时器发送心跳；`HeartbeatSeqId % 5 == 4` 时发送 KeepAlive（使用新 seqId）；心跳 Ack 只更新健康状态/安排下一次；若连续超时（如 `heartbeatIntervalMs * 2 + 5s`，可配置）无 Ack，判定连接不健康并触发重连。关闭 WebSocket 层 ping（最新参考 `KeepAliveInterval=0`，协议心跳为主）；不在接收回调里 sleep。
- **重连**：直播自动重连是计划新增能力（最新参考未实现），指数退避（基准 1s、上限 30s、带抖动），端点按 `ws1/ws2/ws3.kuaishouzt.com` 顺序轮换；网络断线重连后通过 `RoomProvider.refresh()` 刷新 `liveId/tickets/enterRoomAttach`，失败则用现有票重试；`ZtLiveScTicketInvalid` 先轮换 `availableTickets` 下一张（循环）并重新 EnterRoom，连续失败后 `refresh()`/终止；`reconnectCount` 递增并带上 `lastErrorCode`；`LIVE_CLOSED`/`LIVE_BANNED` 停止重连。IM 按最新参考：重连延迟 2/4/8/16/32 秒、最多 5 次；`LoginRequired`/`Disabled` 不重连；重连后重新注册，pending 请求按失败处理。
- **Ack 与错误**：`DownstreamPayload.errorCode/errorMsg`、`ZtLiveCsCmdAck.errorCode/errorMsg` 映射为 `WSRemoteError`（保留 code/message/command/seq）；只有 `seqId` 与期望 `command` 同时匹配才完成 pending，同 seqId 不同 command 记录协议异常；超时抛 `WSTimeoutError`；`Message.Send` 超时**不自动重发**（避免重复消息）。IM 按最新参考分类错误：无效 token/过期/异地登录 → `LoginRequired`（不重连）；ServiceUnavailable/InvalidCommand → `Disabled`（不重连）；其他 → `Failed`。

### 4.5 状态隔离与线程安全

- 所有可变状态改为实例属性；删除 `AcWebSocket`、`AcLiveReader` 等类级可变默认值。
- 每个连接独立 `seqId`、`instanceId`、`appId`、`sessKey`；不复用模块级计数器。
- `sessKey` 只存在连接/协议对象内，不写入 `acer.tokens`；重连通过 `CredentialProvider` 获取最新凭据快照。
- `AcLiveRoom` / `AcIM` 同一实例的公开方法不要求用户加锁；内部锁保护 `pending`、发送队列和状态切换。

## 5. 公共 API 设计

### 5.1 直播入口

```python
from acfunsdk import Acer

with Acer() as acer:
    live = acer.acfun.AcLiveUp(uid)
    with live.watch() as room:
        for event in room.events():
            if event.signal == "CommonActionSignalComment":
                print(event.payload["content"])
```

- `AcLiveUp.watch(*, on_event=None, filters=None, auto_reconnect=True, log_path=None, gift_provider=None, request_timeout=10.0, max_queue_size=0, origin=None, ws_links=None)`：方法内部懒加载 WS；若 `self.live` 为空先调用 `loading()`；仍未开播抛明确异常；复用已有 `liveId/availableTickets/enterRoomAttach`。`log_path` 为目录，沿用 `{uid}_{createTime}.log` 命名，只写评论；`on_event` 与 `events()` 二选一。
- `AcLiveRoom`：`start(timeout=None)`、`events()`、`close()`、`join(timeout=None)`、`connected`、`is_open`、`dropped_events`；上下文进入调用 `start()`，退出调用 `close()`。
- `LiveEvent`：`kind`（action/state/notify/status/error/backpressure）、`signal`、`payload`（解析后的 dict/原始 payload）、`raw_data`（原始解码结果，沿用 SDK 的 `raw_data` 命名）、`received_at`；兼容原 Reader 需要的字段。
- `watch(log_path=...)` 只写评论日志；`watch(on_event=...)` 不默认打印；`AcLiveScreen`/`AcLiveDanmaku` 保留旧行为作为显式包装；`watch(log_path)` 与 `AcLiveDanmaku` 共用同一评论过滤/落盘实现（`time_tans=False, userid_only=True, type_name=False`，模板 `{time}\t{user}\t{content}`）。
- `AcLiveReader` 保持原配置项，输出字符串；`filters` 只给 `mtype` 或只给 `signal` 时不再“全过滤”，按已提供维度过滤；`RichText` 仅作为原始事件保留。

### 5.2 IM 入口

```python
from acfunsdk import Acer

with Acer(loading="username") as acer:
    with acer.acfun.AcIM() as im:
        sessions = im.get_sessions()
        created = im.open_session(uid)
        history = im.pull_messages(uid, min_seq, max_seq, count=10)
        sent = im.send_text(uid, "你好")
        for event in im.events():
            if event.command == "Push.Message":
                print(event.payload)
```

- `AcFun.AcIM(*, request_timeout=10.0, auto_reconnect=True, max_queue_size=0, origin=None, ws_links=None)` 返回 `AcIM`；要求 `acer.is_logined`，访客抛 `NotInCar`；方法内部懒加载，参数透传给 `AcIM`。`AcIM` 的公开方法（含旧 `im_*` 别名）未启动时自动 `start()`，等待注册完成；注册后自动发 `ClientConfigGet + Message.Session` 并缓存会话，`ready` 表示首次会话列表已到达；失败抛 WS 异常。
- 保留旧方法名：`im_get_sessions()`、`im_session_start(uid)`、`im_session_close(uid)`、`im_pull_message(uid, minSeq, maxSeq, count=10)`、`im_send(uid, content)`、`im_send_image(uid, image_data)`；新增无前缀别名 `get_sessions/open_session/close_session/pull_messages/send_text/send_image`。文档与示例优先使用无前缀别名，旧 `im_*` 名称保留兼容。
- 返回值：`im_get_sessions` / `im_session_start` / `im_pull_message` / `im_send` / `im_send_image` 返回解析后的 dict；`im_session_close` 返回 bool；失败抛 WS 异常（`AcExploded`/`TingBuDong` 子类）。请求/响应映射：`Message.Session -> SessionListResponse`、`Session.Create -> SessionCreateResponse`、`Message.PullOld -> PullOldResponse`、`Message.Send -> Message`、`Message.SessionRemove -> 空响应/ack`、`Push.Message -> Message`（进入事件队列）。阶段 0/3 前用真实登录态确认响应命令/类型；确认前按现有映射实现并保留原始 payload。`im_pull_message` 保留旧默认 `count=10` 以兼容；新增别名/参数可按最新参考使用 20，不改变旧方法默认值。
- `AcIM.events()` 消费 `Push.Message`；`IMEvent` 至少含 `command`、`seq_id`、`payload`、`raw_data`、`received_at`；文本内容（contentType=0，field 1 字符串）和图片内容（contentType=1，Image 结构）按 contentType 解码，无法解码时保留原始 bytes 的 base64/hex 表示；`PlaceHolder` 跳过；未知 contentType 触发 `UnknownContentType`/事件；未处理推送（含服务端拼写 `Push.Sesssion`、`Push.SyncSession`、`Push.DataUpdate`、`Push.Message.PassThrough`、`Push.Channel.*`、`Push.Group.*`）以 `PushUnhandled` 事件暴露；拉取消息归属 `fromUid == self ? toUid : fromUid`。
- `im_send_image` 使用注入的 `ImageUploader`（默认走 `AcSource.apis['im_image_upload']`、`acer.client.post` + `update_token`、`filetype` 推断 MIME/扩展名、MD5 头）；保留原 300×300 兼容行为，图片尺寸后续可改进；上传失败抛 `WSRemoteError`（继承 `TingBuDong`）。
- `clientSeqId` 使用唯一单调值（时间戳 + 进程内计数），避免同一秒冲突；`Message.Send` 超时不自动重发。
- `AcIM` 支持 `request_timeout`、`auto_reconnect`、`reconnect_delay`（默认 2s）、`max_reconnect_attempts`（默认 5）参数；`close()` 清理连接和 pending；`ready` 表示首次会话列表已到达；最新参考的 IM 只实现接收/会话/拉取，未实现发送，目标项目的 `im_send`/`im_send_image` 需按旧协议实现并单独验证。

### 5.3 底层兼容 API

- `acfunsdk.ws.AcWebSocket(acer, ws_links=None, origin=None, ...)`：保留 `run()`（阻塞运行）、`close()`、`restart()`、`reader` 回调、`task()`/`ans_task()`（内部/高级）；类级状态改为实例属性；`run()` 仍为兼容阻塞入口。
- `acfunsdk.ws.AcLiveRoom`：直播主入口，`watch()` 返回已配置实例（内部用房间快照构造，不改变 `AcLiveRoom(acer, ws_links=None)` 与 `enter_room(uid)` 的兼容构造/入口）；保留旧 `enter_room(uid)` 阻塞语义；`AcLiveScreen.enter_room(uid, msg_temp=None, filters=None)`、`AcLiveDanmaku.enter_room(uid, log_path)` 保留旧签名/属性。
- `acfunsdk.ws.AcLiveReader`、`ProtosMaker`：均可从 `acfunsdk.ws` 导入；`ProtosMaker` 保留 2.1/3.1 列出的全部 Request 方法；`AcLiveReader` 不再共享类级状态。
- 旧 `acfunsdk-ws` 包另发过渡版本（建议 `0.2.0`）：`acfunsdk>=0.10.0`，re-export 顶层名字与 `acws/aclive/acim/reader/models.utils` 子模块别名，标 deprecated；发布说明要求先卸载旧 ws 再升级核心，或安装 shim。

### 5.4 公共 API 描述式清单（文档/docstring 约定）

公共成员的 docstring 与 `docs/api.md` 表格按以下口径编写（示例为拟新增内容，不是现状）：

| 公开成员 | 描述式 docstring（示例） | 返回/异常 |
| --- | --- | --- |
| `AcLiveUp.watch(...)` | 观看直播：创建 AcLiveRoom 会话，供 with/start 进入直播间。 | `AcLiveRoom`；未开播 `RuntimeError`；连接/协议异常 |
| `AcLiveRoom.events()` | 逐条产出直播事件；关闭或进入终态时正常结束。 | `Iterator[LiveEvent]`；不可恢复错误抛 WS 异常 |
| `AcLiveRoom.close()` | 关闭直播会话，尽力发送退出/注销并释放连接。 | `None` |
| `AcLiveReader.recv(data)` | 将原始直播信号格式化为旧版可读文本。 | `list[str]` |
| `AcFun.AcIM(...)` | 创建私信 WebSocket 客户端（需登录）。 | `AcIM`；未登录 `NotInCar` |
| `AcIM.get_sessions()` | 获取私信会话列表；未连接时自动注册并拉取。 | `dict` |
| `AcIM.pull_messages(uid, minSeq, maxSeq, count=10)` | 按目标用户拉取历史私信。 | `dict` |
| `AcIM.send_text(uid, content)` | 向指定用户发送文本私信，返回发送结果。 | `dict` |
| `AcIM.send_image(uid, image_data)` | 上传并向指定用户发送图片私信。 | `dict` |
| `AcIM.events()` | 逐条产出私信推送/事件。 | `Iterator[IMEvent]` |

## 6. 依赖、打包与兼容

### 6.1 运行时依赖

加入 `pyproject.toml` 的 `dependencies`（以及 `requirements.txt`）：

- `websocket-client>=1.9`
- `pycryptodome>=4.0`
- `protobuf>=7.37,<8`（候选基线：与 7.x 生成器同代；本机 7.37.1 可在 Python 3.10 导入，CI 3.10–3.14 复验后锁定；不再使用 `3.20.1`）
- `filetype>=1.2`（IM 图片上传需要）

移除/不再引入：`proto-plus`（`message_content_serialize`/`proto_user_serialize` 用生成的 pb2 替代）；`google.protobuf.pyext._message` 导入。`uv.lock` 同步更新；dev 依赖加入与 protobuf 7.x 同代的 `grpcio-tools`（固定版本并写入生成脚本说明）。

### 6.2 Protobuf 生成与许可门槛

- **许可核查是阶段 0 的 go/no-go 门槛**：旧 `acfunsdk-ws` 的 `LICENSE` 只覆盖其自身；最新 `AcFunDanmaku v3.0.0` 为 MIT，但 proto 文件仍无逐文件版权头；`blackboxprotobuf` 无许可头。先核对上游 proto/生成物/解析器许可与署名；未确认前不合并 `.proto` 源、生成 pb2 或 vendored 代码。
- `.proto` 源文件放仓库根目录 `protos/`（不进入 wheel）；生成代码放 `acfunsdk/ws/_proto/`。**使用最新 `AcFunDanmaku v3.0.0` 的 proto 树（493 个：411 IM + 82 Live），不沿用旧 ws 的 492 个**；包含 15 个更新文件（`RegisterResponse` 字段 9/10/11、`ImcMessageType` 新值、直播 `uint64/uint32`、`ZtLiveScStatusChanged` 枚举等）和新增 `OriginalImage.proto`。新增 `scripts/gen_ws_protos.py`，参考最新 `proto/gen.ps1` 的扁平编译/include 路径，并把生成的扁平 `import X_pb2` 改写为包内相对导入；生成后做全量 import 冒烟与 protobuf 运行时版本校验测试。
- 不把 `protos/`、`docs/ws.json` 原件打进 wheel；`pyproject.toml` 的 hatch 配置、ruff/mypy 配置排除生成代码（mypy 明确纳入 `acfunsdk/ws/*.py`，排除 `_proto`）。
- `blackboxprotobuf` 默认不 vendor；未知消息降级为原始 payload/base64。只有许可确认后才放到 `acfunsdk/ws/_vendor/blackboxprotobuf/`，修复硬编码模块路径并保留许可/署名。
- 旧 `acfunsdk-ws` 的 `protobuf==3.20.1` / `acfunsdk^0.9.7` 与新核心冲突；shim 必须声明 `acfunsdk>=0.10.0` 并升级依赖，发布清单加入“旧 ws 已安装时升级核心”的解析/安装迁移测试。

### 6.3 版本与发布

- 目标版本 `0.10.0`：新增 WS 子包与核心依赖，属于 additive 变更；不破坏 `0.9.x` 的 HTTP API。
- 发布前在干净环境验证：`pip install .` 后可 `import acfunsdk`、`import acfunsdk.ws`；`import acfunsdk` 不加载 protobuf/websocket-client；Python 3.10–3.14 均做 wheel 安装/导入冒烟（当前 build job 只测 3.10，需要扩展矩阵或增加检查）。
- 旧 `acfunsdk-ws` 兼容 shim 单独发布；README/开发文档说明迁移路径。

## 7. 文件级改动清单

### 7.1 新增

- `acfunsdk/ws/__init__.py`
- `acfunsdk/ws/_ports.py`
- `acfunsdk/ws/_adapters.py`
- `acfunsdk/ws/auth.py`
- `acfunsdk/ws/codec.py`
- `acfunsdk/ws/connection.py`
- `acfunsdk/ws/live.py`
- `acfunsdk/ws/im.py`
- `acfunsdk/ws/reader.py`
- `acfunsdk/ws/exceptions.py`
- `acfunsdk/ws/_proto/`（重新生成的 Im/Live pb2）
- `acfunsdk/ws/_vendor/blackboxprotobuf/`（仅在许可确认后；否则不创建）
- `protos/`（源 `.proto`，从最新 `AcFunDanmaku v3.0.0` 整理，493 个；许可确认后）
- `scripts/gen_ws_protos.py`
- `tests/test_ws_codec.py`、`tests/test_ws_live.py`、`tests/test_ws_im.py`、`tests/test_ws_api.py`、`tests/test_ws_integration.py`
- `docs/plans/20261229-ws-integration.md`（本文件）

### 7.2 修改

- `acfunsdk/page/live.py`：新增 `AcLiveUp.watch()`（懒加载）；房间快照由适配器读取 `AcLiveUp.raw_data['createTime']` 和 `LiveItem` 现有字段，不修改 `LiveItem`。
- `acfunsdk/page/__init__.py`：新增 `AcFun.AcIM()`（懒加载，参数透传）。
- `acfunsdk/base.py`：增加 WS 会话弱引用注册表，`close()`/`logout()` 时关闭；`_from_parts()` 也要初始化注册表；不改变 HTTP 行为。
- `acfunsdk/source.py`：将 `websocket_links` 更新为最新参考的 `wss://klink-newproduct-ws1/2/3.kuaishouzt.com/` 顺序（原 kwaizt 地址移入可选 fallback/配置）；新增/确认 WS origin `https://live.acfun.cn` 与 `User-Agent kuaishou 1.9.0.200` 常量；`im_image_upload` 继续复用；`AcWebSocket`/`AcIM` 支持构造参数覆盖。
- `pyproject.toml`、`requirements.txt`、`uv.lock`：依赖、构建排除、mypy/ruff、dev 依赖（含 protobuf 生成器）。
- `.github/workflows/ci.yml`：安装核心依赖（已包含 WS），运行新增离线测试；增加 3.10–3.14 构建/导入检查。
- `README.md`、`docs/guide.md`、`docs/api.md`、`docs/development.md`、`CHANGELOG.md`：WS 用法、架构、测试、迁移与依赖说明。
- `tests/test_live_offline.py` 等现有测试：补充 `watch()` 懒加载/错误路径用例；`tests/test_acer_visitor.py` 保留真实 uid 类型断言。

### 7.3 不修改

- `acfunsdk/async_api.py`：本期不增加 WS；文档说明。
- 现有 HTTP 直播/评论/弹幕/账号接口：行为保持不变。
- `acfunsdk/__init__.py`：保持只导出 `Acer`、`AsyncAcer`。

## 8. 实施阶段与验收

### 阶段 0：许可门槛、协议与依赖底座

- 完成许可核查（proto 来源、生成物、blackboxprotobuf）；未通过则不合并相关代码，先与用户确认替代方案。
- 按最新 `AcFunDanmaku v3.0.0` 的 493 个 proto 重新生成 pb2；改写相对导入；移除 `proto-plus`/`pyext`；实现 `codec.py` 与单元测试（含 `RegisterResponse` 字段 11、`ImcMessageType` 新值、直播无符号字段）。
- 真实访客直播最小握手 spike：旧 KPN 已完成（见 2.3 第 6 条）；阶段 0 再用最新参考的直播 KPN（`ACFUN_APP.LIVE_MATE`/`WINDOWS_PC`）与端点做 A/B 验证，选择服务端稳定接受的身份；IM 响应命令/类型用登录态做最小验证（无 Cookie 则记录未验证并继续按现有映射实现、保留原始 payload）。
- 验收：Python 3.10–3.14 可 import `acfunsdk.ws`；帧方向/长度校验、AES/帧/gzip 往返测试通过；`import acfunsdk` 不加载 WS 模块。

### 阶段 1：连接管理与直播会话

- 实现 `connection.py`、`live.py`、`_ports.py`、`_adapters.py`、`auth.py`；修复访客/字符串 `uid`、类级状态、阻塞/心跳问题；实现 `AcLiveUp.watch()`；按最新参考完成 Register -> KeepAlive -> EnterRoom、UserExit + Unregister、端点顺序回退、关闭 WS ping。
- 验收：假传输完成注册/进房/心跳/推送/关闭；每个推送 Ack 的 `PacketHeader.seqId` 回显且不递增；心跳间隔与 `%5==4` KeepAlive 用假时钟验证；未开播/ticket 为空/断线/重连有明确行为；最新参考身份 A/B 验证通过。

### 阶段 2：直播兼容层

- 实现 `reader.py`、`AcLiveRoom`、`AcLiveScreen`、`AcLiveDanmaku`；保留旧配置项/签名/阻塞语义；补齐 `watch(on_event/log_path)` 并与 Danmaku 共用落盘实现。
- 验收：评论/点赞/进房/关注/礼物/状态/通知格式化与旧行为一致；`RichText` 作为原始事件；评论落盘文件名/模板/过滤规则保持；无类级共享。

### 阶段 3：IM

- 实现 `im.py` 与 `AcFun.AcIM()`；实现 6 个方法、响应关联、Push.Message 事件、文本/图片编解码与上传；登录约束；唯一 `clientSeqId`；超时不重发；按最新参考补 Register 后 ClientConfigGet + Message.Session、空会话列表重试、未处理推送/未知 contentType 事件、2/4/8/16/32 秒最多 5 次重连、LoginRequired/Disabled 不重连。
- 验收：假服务端下 6 个方法返回解析结果；`seqId+command` 双匹配；`errorCode` 分类；`Push.Sesssion` 等未处理推送可消费；超时/断线/错误可感知；图片上传使用 `ImageUploader` 端口且失败可感知；发送/图片上传用真实登录态单独验证（最新参考未实现发送）。

### 阶段 4：文档、CI 与集成验证

- 更新文档/示例/CHANGELOG；CI 增加 WS 测试；真实访客直播集成测试（有界超时）；构建 wheel 并做 3.10–3.14 导入检查。
- 验收：全量离线测试通过；CI 3.10–3.14 通过；真实访客直播能收到 EnterRoomAck 与至少一条推送并干净关闭；`acfunsdk-ws` 迁移说明完成。

## 9. 测试计划

- **离线协议**：magic/header/payload 长度校验、`decodedPayloadLen`、截断/尾随字节、固定方向解析（收=Downstream/发=Upstream）、AES-CBC（模式 0/1/2）、PKCS7、gzip/非压缩与 8 MiB 上限、LZ4 不支持时的行为、最新 proto 树（`RegisterResponse` 字段 11、`ImcMessageType` 16/102、直播 `uint64/uint32`、`OriginalImage`）、`ZtLiveScTicketInvalid`、未知消息降级；使用 upb 后端验证 repeated 字段。
- **连接/Ack**：假 WebSocket 传输模拟握手、`(seqId, expected command)` 响应匹配、同 seqId 不同 command 的协议异常、超时、迟到响应、服务端断开、关闭/Unregister、并发请求、关闭时唤醒 pending。
- **推送 Ack**：每个 `Push.ZtLiveInteractive.Message`（含 status/ticket/unknown）恰好回一次空 Push Ack；`PacketHeader.seqId` 回显收到的 seqId；`UpstreamPayload.seqId` 不新增/不递增；心跳 Ack/非推送不触发；解析失败仍保留 raw_data 并尽量 Ack。
- **直播心跳/重连**：假时钟验证 `heartbeatIntervalMs`、`HeartbeatSeqId % 5 == 4` 时 KeepAlive、Ack 丢失超时；端点按 ws1/ws2/ws3 顺序回退；退避序列/上限/抖动；ticket 轮换/耗尽/refresh；`NEW_LIVE_OPENED`/`LIVE_URL_CHANGED`/`LIVE_CLOSED`/`LIVE_BANNED`；关闭发送 UserExit + Unregister；`events()` 在另一线程 `close()` 时被唤醒；`on_event` 异常不杀 dispatcher；队列溢出计数。
- **直播解析**：评论/点赞/进房/关注/礼物/状态/通知、`RichText` 原始事件、Reader 过滤与格式化、`log_path` 文件名/模板、未开播/ticket 为空；`AcLiveScreen` 礼物表经 fake `GiftProvider`。
- **IM**：`Message.Session`、`Session.Create`、`Message.SessionRemove`（空响应/ack）、`Message.PullOld`、`Message.Send`、`Push.Message`；空会话列表带显式空 SyncCookie 重试一次；`Push.Sesssion`（三 s）等未处理推送、未知 contentType 事件、`PlaceHolder` 跳过、会话归属；`errorCode/errorMsg` 分类（LoginRequired/Disabled/Failed）；`clientSeqId` 唯一；发送超时不重发；文本/图片内容及未知 contentType 的 base64/hex 降级；`im_send_image` 上传 mock 与失败；访客抛 `NotInCar`；IM 重连 2/4/8/16/32 秒、最多 5 次，LoginRequired/Disabled 不重连。
- **兼容/打包**：旧 `AcWebSocket`/`AcLiveRoom`/`AcLiveScreen`/`AcLiveDanmaku`/`AcLiveReader`/`ProtosMaker` 名字与关键签名可用；旧 `acfunsdk_ws` 顶层与子模块 shim 导入；`import acfunsdk` 不触发 WS 导入；wheel 包含 `_proto` 且不包含 `protos/`、`ws.json`；Python 3.10–3.14 安装/导入；`mypy` 覆盖 `acfunsdk/ws`（排除 `_proto`）。
- **集成**：标记 `integration` 的访客直播测试（通过 `AcLive().list()` 选当前开播房间，或用 `ACFUNSDK_TEST_LIVE_UID` 指定；找不到开播房间则 skip），断言 EnterRoomAck、至少一条推送、有界超时内干净关闭；`requires_cookies` 的 IM 测试（可选/跳过）；测试不能阻塞 CI。
- **回归**：现有 `pytest -m "not integration"` 全量通过；ruff、mypy 通过；旧 `acfunsdk-ws` 已安装场景的依赖解析/升级迁移测试。

## 10. 风险与应对

| 风险 | 影响 | 应对 |
| --- | --- | --- |
| 许可未确认 | 无法合法合入 proto/生成物/blackboxprotobuf | 阶段 0 先核查；未确认不合并相关代码，默认只保留未知 payload 降级；必要时与用户确认替代方案 |
| 真实服务端协议/字段与 2022 年代码有差异 | 直播/IM 无法握手或解析 | 已对照最新 `AcFunDanmaku v3.0.0` 并采用其 493 个 proto/流程；直播 spike 已通过；IM 阶段 0/3 用登录态验证；协议解析保留原始 payload；未知消息降级并记录 |
| 旧 proto 的 `RegisterResponse` 字段 9 被当成 WS 地址（字段 11 才是） | 注册后解析错误/端点配置错 | 使用最新 proto 树重新生成并加字段回归测试 |
| 最新参考的直播 KPN/端点与旧 KPN 行为不同 | 直播握手被拒或行为不稳定 | 身份/端点配置化；阶段 0 对旧 KPN 与 `ACFUN_APP.LIVE_MATE` 做真实 A/B 验证 |
| 最新参考的 IM 未实现发送/图片上传 | 目标 6 个方法中的发送路径无最新参考 | 保留旧协议实现；阶段 0/3 用真实登录态验证发送/图片上传，保留原始响应与错误 |
| IM 响应命令/类型不明确（如 `Message.SessionRemove`） | 请求超时或解析失败 | 用抓包/真实登录态验证；`seqId+command` 双匹配；空/未知响应按 ack 兜底；测试覆盖 |
| 重新生成 pb2 失败/相对导入改写错误/运行时版本校验 | 无法导入/编解码 | 按 `generate.bat` include 路径重组；生成脚本改写相对导入；全量 import 冒烟；锁定 protobuf 7.x 区间 |
| 回调/线程死锁、队列溢出 | 心跳停止、消息堆积/丢失 | 用户回调与读取线程隔离；发送/接收独立锁；超时与队列上限；关闭时唤醒 pending/events；溢出计数与限频事件 |
| 核心依赖变重 | 安装体积/导入时间 | 核心安装包含依赖；WS 模块懒加载；`import acfunsdk` 不加载 WS；文档说明 |
| 兼容性回归 | 现有 0.9.x 用户受影响 | 不改 HTTP API；`Acer.uid` 行为不变；新增测试；0.10.0 版本 |
| 旧 `acfunsdk-ws` 依赖冲突 | 升级后 resolver 失败或 protobuf 被降级 | shim 改依赖 `acfunsdk>=0.10.0`；迁移测试；发布说明要求卸载旧包/升级 shim |
| 集成测试不稳定 | CI 波动 | 仅离线测试进 CI；真实服务端测试标记 `integration` 并允许跳过；有界超时 |
| 实现与文档风格漂移 | 公共 API 像底层协议库，不符合现有 SDK 的描述式风格 | 先写 docstring/API 表格再实现；按 1.3/5.4 自检；补充公共 API docstring 覆盖检查 |

## 11. 计划复盘

已按独立评审、最新参考对照与代码风格自检修订以下问题：

1. **P0 推送 Ack 语义**：删除“心跳 Ack 后发空推送”的错误表述；明确每个 `Push.ZtLiveInteractive.Message` 由 `live.py` 恰好回一次空 Push，使用 `send_ack(received_seq_id)`；按最新参考，`PacketHeader.seqId` 回显收到的 seqId，`UpstreamPayload.seqId` 保持当前值、不递增；补充专门测试。
2. **端口契约**：新增 `_ports.py`/`_adapters.py`，明确 `CredentialProvider`、`RoomProvider`、`GiftProvider`、`ImageUploader` 的签名与唯一组装点，解决“WS 不依赖 Acer/page”与图片上传/礼物表/房间刷新需要 HTTP 的矛盾。
3. **兼容映射与数据来源**：补全旧类签名/属性/子模块路径；`RoomSnapshot.create_time` 明确取 `AcLiveUp.raw_data['createTime']`；`AcLiveDanmaku` 与 `watch(log_path)` 共用落盘实现；`RichText` 明确只保留原始事件；`ProtosMaker` 全部现有 Request 方法列入保留清单。
4. **生命周期契约**：明确 `watch()` 不连接、`start()` 等待 EnterRoomAck、`events()` 自动启动、正常/终态/异常结束语义、`close()` 唤醒阻塞、回调异常处理、`on_event` 与 `events()` 二选一、队列策略。
5. **心跳/重连/IM 规格**：明确 `HeartbeatSeqId % 5 == 4`、可注入时钟、Ack 超时、退避上限/抖动/端点轮换、ticket 轮换与刷新、`seqId+command` 双匹配、`errorCode` 映射、`Message.Send` 不自动重发、`clientSeqId` 唯一。
6. **依赖/许可**：protobuf 基线改为 7.x 候选区间；旧 ws shim 明确 `acfunsdk>=0.10.0` 与迁移测试；许可核查设为阶段 0 门槛；`blackboxprotobuf` 默认不 vendor；生成脚本明确相对导入改写；mypy/构建矩阵纳入检查。
7. **事实修正**：真实访客 `uid` 实测为 `int`，离线夹具存在字符串；计划改为“WS 边界统一 int，不改 `Acer.uid` 行为”。帧校验、`decodedPayloadLen`、LZ4 行为写入 codec 规格；不再用 `flags`/`seqId` 猜方向。
8. **验证结果**：真实访客直播 spike 已成功；IM 响应命令/类型仍需登录态验证，作为阶段 0/3 的验证项，不阻塞离线实现。
9. **最新参考复核（AcFunDanmaku v3.0.0，2026-12-14）**：已纳入最新端点/origin/UA、WS 直接 Register、关闭 WS ping、直播 Register -> KeepAlive -> EnterRoom、每个 Push 的 header seqId 回显、UserExit + Unregister、ticket 循环轮换、IM Register 后 ClientConfigGet + Message.Session、空会话重试、未处理推送/未知 contentType、IM 2/4/8/16/32 秒最多 5 次重连与 LoginRequired/Disabled 分类。
10. **协议树修正**：改用最新 493 个 proto（15 个更新 + `OriginalImage`），特别修复 `RegisterResponse` 字段 11、`ImcMessageType` 新值、直播 `uint64/uint32`；不再沿用旧 ws 的 492 个 proto。
11. **Ack 语义再修正**：最新 `PushMessageResponse` 仅将 `PacketHeader.seqId` 设为收到的 seqId，`UpstreamPayload.seqId` 保持当前值且不递增；计划与测试按此调整，不再要求 payload seq 回显。
12. **范围/验证边界**：最新参考的 IM 只做接收/会话/拉取，未实现发送/图片上传；目标项目的 `im_send`/`im_send_image` 仍需按旧协议实现并单独验证。直播自动重连是本计划新增能力，参考项目未实现。
13. **代码风格复盘**：主类名改回 `AcLiveRoom`（取消 `LiveSession` 主入口）；异常继承现有 `AcExploded`/`TingBuDong`/`NotInCar`；内部端口/适配器改为 `_ports.py`/`_adapters.py` 且不导出；事件原始字段统一 `raw_data`；公共 API 只保留用户会直接使用的类/事件/异常，符合现有 SDK 的描述式风格。
14. **文档风格复盘**：新增 1.3 代码风格约定与 5.4 公共 API 描述式清单；`docs/api.md` 沿用 `成员 | 类型/签名 | 说明` 表格，`docs/guide.md` 提供可运行示例；IM 文档/示例优先使用无前缀别名，旧 `im_*` 保留兼容。
15. **完整复盘结论**：协议/架构/依赖/测试/许可结论保持不变；公共 API 与文档风格已按现有 SDK 收敛。实施时先写 docstring 与 API 表格，再实现，避免“内部实现先跑、文档后补”导致风格漂移。

复盘结论：计划可以进入实施；阶段 0 的许可核查、最新 proto 生成、直播身份 A/B、IM 响应/发送验证是明确门槛。公共 API 与文档风格按现有 SDK 的描述式风格收敛后再进入实现。

## 12. 实施结果（2026-12-30）

- 已完成 `acfunsdk/ws/` 子包、最新 493 个 proto 与生成脚本、直播/IM/旧版兼容入口、`Acer`/`AcLiveUp`/`AcFun` 集成、文档与风格模板。
- 已新增 WS 离线测试（codec/live/IM/API/风格）并扩展到真实直播握手；最终离线测试 145 passed，ruff、mypy、wheel/sdist 构建均通过。
- 已完成三轮代码审查（首轮协议/风格双审查、次轮修复复审、最终 P0/P1 终审），修复了 Push Ack、端点回退、EnterRoom 错误唤醒、关闭/重连竞态、并发 start、ticket 重入、IM ready/reader/旧参数、背压、打包 notice 等问题。
- 关键提交：`0f1d372`（初版实现）、`065f2a9`（首轮审查修复）、`8d478fd`（次轮审查修复）、`46bc33b`（终审重连耗尽清理修复）。

