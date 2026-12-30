# acfunsdk Saver 数据契约（schema 1）

> 本文件是 `docs/plans/20261230-saver-integration.md` §3.2 的落地版；JSON Schema 在 `docs/saver-contract/schemas/`，fixture 在 `tests/fixtures/saver_contract/`。acsaver-ui 前端仓库 `contract/` 需 vendor 同一份 schema/fixture 并在 CI 校验。

## 通用规则

- JSON 为 UTF-8、`ensure_ascii=False`；时间戳为 Unix 秒（整数），时长为毫秒（整数）；ID 一律字符串。
- 所有路径相对 `<save_root>`，使用 POSIX `/`，无前导 `/`、无 `..`、无盘符/UNC；前端按路径段做 URL 编码。
- 媒体文件必须带真实扩展名；旧库 `cover._`、`member/<uid>_avatar` 等在迁移/保存时按内容探测重命名。
- JSON 通过 `/data/<path>` 访问；媒体通过 `/media/<path>` 访问（`<path>` 即契约中的相对路径）。
- 可空字段写 `null`；数组不省略（空数组）；未知字段前端必须忽略（schema 1 内只允许新增可选字段）。
- `schema` 不匹配时前端必须显示明确错误，不得猜测渲染。
- 状态字段 `status`: `"ok" | "partial"`（分 P/场次可为 `"failed"`）；失败原因写 `error: string | null`。
- `html` 字段是 SDK 按白名单消毒后的 HTML；其中 `<img src>` 使用 `/media/<相对路径>`。`text` 为纯文本兜底。

## 索引

`data/index.json`：`schema`、`updated_at`、`counts`（六类型计数）、`shards`（六类型分片路径）。六个分片文件始终存在（空类型 `items: []`）。

`data/index/<type>.json`：`schema`、`type`、`updated_at`、`items[]`。条目字段：`type`、`id`、`title`、`up`（`{uid,name}` 或 `null`）、`cover`、`saved_at`、`status`、`detail`（`data/<type>/<id>.json`）、`summary`（按类型计数的整数对象）。`items` 按 `saved_at` 降序。

## 详情 JSON

公共字段：`schema`、`type`、`id`、`saved_at`、`title`、`url`、`status`、`raw`、`comments`、`up`、`cover`、`members`。

| 类型 | 额外字段 |
| --- | --- |
| `video` / `bangumi` | `meta`（description/tags/publish_time/duration_ms/view_count/like_count/comment_count；bangumi 可含 bangumi_id）、`parts[]`（index/id/title/duration_ms/status/error/video/danmaku/scenes） |
| `article` / `moment` | `meta`（publish_time/tags/view_count/…）、`content`（format=html/html/text）、`images[]` |
| `live` | `live`（uid/name/avatar/sessions[]；场次含 id/title/start_time/end_time/status/error/recording/danmaku） |
| `member` | `member`（uid/name/avatar/signature/profile）、`contributions`（video/article/album/complete） |

分 P 的 `video`：`{path, mime, size, quality, width, height}`（可为 `null`）；`scenes`：`{sprite, vtt, interval_ms}`（可为 `null`）。

## 评论 / 弹幕

- 评论文件 `data/<type>/<id>.comments.json`：`schema/type/id/total/hot[]/root[]/sub{parentId: []}`；单条评论 `{id,parent_id,user{uid,name,avatar},content,html,time,like_count,reply_count}`。
- 弹幕文件 `data/<type>/<id>.<part>.danmaku.json`：`schema/type/id/part/items[]`；条目 `{time_ms,mode,color,size,text,type?}`；`type` 可选，`0`=普通弹幕（默认）、`1`=高级弹幕；高级弹幕可带 `advanced` 对象（来自 `advancedDanmakuExtData`，含 `content/contentType/startTime/durationTime/zIndex/anchor/wordStyle/animationFrames/rotate/scale`）。live 弹幕 `part` 为 session_id 字符串。

## HTML 消毒

- 允许标签：`p, br, a[href], img[src,alt], strong, em, b, i, u, s, blockquote, code, pre, ul, ol, li, h1-h6, span, table, thead, tbody, tr, td, th, hr`；禁止 `script/style/iframe/object/embed/form/input`、`on*` 属性、`javascript:`/`data:` URL。
- 图片先下载到本地媒体目录，`src` 改写为 `/media/<相对路径>`；远程图片移除；`a[href]` 仅允许 `http/https`。

## 示例与校验

完整示例见 `tests/fixtures/saver_contract/`：`index.json`、`shard-video.json`、`detail-{video,bangumi,article,moment,live,member}.json`、`comments.json`、`danmaku.json`、`scenes.json`；非法样例 `invalid-detail-video.json`、`invalid-comment.json` 必须被 Schema 拒绝。

测试命令：`python -m pytest tests/test_saver_contract.py -q`。
