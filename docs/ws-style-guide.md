# acfunsdk WebSocket 代码风格与模板

> 适用版本：`0.10.0`。本文件是 `acfunsdk/ws/` 及后续 WS 扩展的风格基线，沿用现有 SDK 的描述式 API 风格。

## 1. 命名与文件

- 模块文件头保留 `# coding=utf-8`、模块 docstring 与 `__author__`；使用 `from __future__ import annotations`。
- 公共类使用 `Ac` 前缀：`AcLiveRoom`、`AcLiveScreen`、`AcLiveDanmaku`、`AcLiveReader`、`AcIM`、`AcWebSocket`；事件/数据对象使用 `LiveEvent`、`IMEvent`。
- 方法/属性使用 `snake_case`；内部辅助使用 `_` 前缀；内部端口/适配器使用 `_ports.py`、`_adapters.py`，不对外导出。
- 类型使用 Python 3.10 风格（`int | str | None`）；可空属性显式标注。

## 2. 描述式 docstring 模板

每个公共类、方法、属性都要有一句中文描述；有参数/返回/异常时补充说明。

```python
class AcExample:
    """示例对象：用一句话说明它代表什么、负责什么。"""

    def watch(self, *, on_event=None):
        """观看直播：创建 AcLiveRoom 会话，供 with/start 进入直播间。"""
        ...

    def close(self):
        """关闭会话：尽力发送退出/注销并释放连接。"""
        ...
```

## 3. 返回值与异常

- 原始 JSON 用 `dict`/`list`，成功用 `bool`，原始响应放 `raw_data`；公共 API 不暴露 protobuf 对象。
- 连接/超时异常继承 `AcExploded`；协议/数据异常继承 `TingBuDong`；未登录用 `NotInCar`；未开播用 `RuntimeError`。
- 库代码不 `print`，统一 `logging`；打印只在 `AcLiveScreen` 或示例中出现。
- 不使用类级可变默认值；所有状态放在实例/连接对象内。

## 4. `docs/api.md` 表格模板

```markdown
### `AcExample`

`acfunsdk.ws.AcExample`（一句话说明）。

| 成员 | 类型/签名 | 说明 |
| --- | --- | --- |
| `watch(...)` | `AcLiveRoom` | 创建会话；未开播抛 `RuntimeError` |
| `close()` | `None` | 释放连接 |
```

## 5. `docs/guide.md` 示例模板

```python
from acfunsdk import Acer

with Acer() as acer:
    live = acer.acfun.AcLiveUp(uid)
    with live.watch() as room:
        for event in room.events():
            print(event.signal, event.payload)
```

## 6. 提交前检查清单

- [ ] 公共类/方法/属性都有中文 docstring。
- [ ] 返回值/异常符合现有 SDK 约定，未暴露 protobuf 对象。
- [ ] 没有类级可变状态，没有库内 `print`。
- [ ] 新入口是懒加载，`import acfunsdk` 不加载 WS 重依赖。
- [ ] `docs/api.md` 表格、`docs/guide.md` 示例、`README.md` 摘要同步。
- [ ] 离线测试覆盖新行为；`ruff`、`mypy`、`pytest -m "not integration"` 通过。
