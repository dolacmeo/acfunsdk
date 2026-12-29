# 第三方组件声明（Third-Party Notices）

本仓库包含以下第三方组件的源码或由其生成的文件。

## AcFunDanmaku protobuf 定义

- 来源项目：[wpscott/AcFunDanmaku](https://github.com/wpscott/AcFunDanmaku)
- 版本：v3.0.0
- 许可证：[MIT](https://github.com/wpscott/AcFunDanmaku/blob/master/LICENSE)
- 版权：Copyright (c) 2020 wpscott

### 使用范围

- `protos/` 目录下的 493 个 `.proto` 文件（保留上游 `AcFunDanmu/protos/` 的目录结构）复制自上述项目。
- `acfunsdk/ws/_proto/` 目录下的 Python protobuf 模块由 `scripts/gen_ws_protos.py` 使用 `grpc_tools.protoc` 从上述 `.proto` 文件生成，同样适用本声明及 MIT 许可证。

## acfunsdk-ws 参考实现

- 来源项目：[dolaCmeo/acfunsdk-ws](https://github.com/dolaCmeo/acfunsdk-ws)
- 版本：v0.1.4
- 许可证：MIT（Copyright (c) 2022 哆啦酱）
- 使用范围：`acfunsdk/ws/` 的直播 Reader、旧版兼容类与部分协议映射参考了该项目的公开实现；本项目已重写连接/编解码/线程与状态管理。

## MIT 许可证文本

```text
MIT License

Copyright (c) 2020 wpscott

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

### MIT 许可证文本（dolaCmeo/acfunsdk-ws）

```text
MIT License

Copyright (c) 2022 哆啦酱

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```
