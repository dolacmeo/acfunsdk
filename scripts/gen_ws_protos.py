#!/usr/bin/env python3
"""把 ``protos/`` 下的全部 .proto 编译为 ``acfunsdk/ws/_proto/`` 下的 Python 模块。

背景：
    ``protos/`` 保留了上游的目录结构，但 .proto 中的 import 都是扁平的文件名
    （例如 ``import "AccessPointsConfig.proto";``）。因此生成前必须先把所有
    .proto 收集到同一个临时目录，再一次性交给 grpc_tools.protoc 编译。

流程：
    1. 递归收集 ``protos/**/*.proto``，并检查 basename（忽略大小写）是否唯一；
    2. 复制到临时扁平目录，用 ``--python_out`` 一次编译到临时输出目录；
    3. 把生成代码中的 ``import X_pb2 as Y`` 改写为包内相对导入
       ``from . import X_pb2 as Y``（只处理 import 语句，不改写字符串字面量）；
    4. 写入 ``acfunsdk/ws/_proto/`` 并生成 ``__init__.py``。

注意：protoc 会把带点号的 proto 文件名（``acfun.live.proto``）当成嵌套路径，
生成 ``acfun/live_pb2.py``；脚本会将其扁平化为 ``acfun_live_pb2.py`` 并同步
模块名，保证 493 个模块全部位于 ``_proto/`` 顶层。

用法（在仓库根目录执行，使用项目自带的虚拟环境）::

    .venv\\Scripts\\python.exe scripts\\gen_ws_protos.py

脚本可重复运行：每次都会以最新编译结果覆盖旧的生成模块，并清理已不存在的旧模块。
"""

from __future__ import annotations

import importlib.util
import io
import re
import shutil
import subprocess
import sys
import tempfile
import tokenize
from collections import defaultdict
from pathlib import Path

# 所有路径都以脚本所在位置为基准，保证从任意工作目录运行都指向同一个仓库。
REPO_ROOT = Path(__file__).resolve().parent.parent
PROTO_ROOT = REPO_ROOT / "protos"
OUTPUT_DIR = REPO_ROOT / "acfunsdk" / "ws" / "_proto"
INIT_FILE = OUTPUT_DIR / "__init__.py"

# protoc 为 proto import 生成的扁平导入，例如：
#   import AccessPointsConfig_pb2 as AccessPointsConfig__pb2
FLAT_ALIAS_IMPORT_RE = re.compile(
    r"^import[ \t]+([A-Za-z_][A-Za-z0-9_]*_pb2)[ \t]+as[ \t]+([A-Za-z_][A-Za-z0-9_]*)[ \t]*$",
    re.MULTILINE,
)
# 兼容没有 as 别名的扁平导入：import X_pb2
FLAT_PLAIN_IMPORT_RE = re.compile(
    r"^import[ \t]+([A-Za-z_][A-Za-z0-9_]*_pb2)[ \t]*$",
    re.MULTILINE,
)
# 带点号的 proto 文件名会被 protoc 当成包路径，生成嵌套导入，例如：
#   from acfun import live_pb2 as acfun_dot_live__pb2
NESTED_FROM_IMPORT_RE = re.compile(
    r"^from[ \t]+([A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*)[ \t]+import[ \t]+"
    r"([A-Za-z_][A-Za-z0-9_]*_pb2)[ \t]+as[ \t]+([A-Za-z_][A-Za-z0-9_]*)[ \t]*$",
    re.MULTILINE,
)
# 改写后用于自检：不允许残留任何指向本地模块的扁平 *_pb2 导入。
REMAINING_FLAT_IMPORT_RE = re.compile(
    r"^import[ \t]+([A-Za-z_][A-Za-z0-9_]*_pb2)\b",
    re.MULTILINE,
)
# 改写后用于自检：不允许残留任何未处理的嵌套本地导入。
REMAINING_NESTED_IMPORT_RE = re.compile(
    r"^from[ \t]+([A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*)[ \t]+import[ \t]+"
    r"([A-Za-z_][A-Za-z0-9_]*_pb2)\b",
    re.MULTILINE,
)

INIT_CONTENT = (
    '"""由 scripts/gen_ws_protos.py 自动生成的 protobuf 模块包。\n'
    "\n"
    "本目录下的 *_pb2.py 均由 protos/ 中的 .proto 编译而来，请不要手动编辑；\n"
    "修改 proto 后请重新运行 scripts/gen_ws_protos.py。\n"
    '"""\n'
)


def collect_protos() -> list[Path]:
    """递归收集 protos/ 下的全部 .proto，并检查 basename（忽略大小写）是否唯一。"""
    if not PROTO_ROOT.is_dir():
        raise SystemExit(f"[错误] 找不到 proto 目录：{PROTO_ROOT}")

    protos = sorted(
        PROTO_ROOT.rglob("*.proto"),
        key=lambda path: path.relative_to(PROTO_ROOT).as_posix(),
    )
    if not protos:
        raise SystemExit(f"[错误] {PROTO_ROOT} 下没有找到任何 .proto 文件")

    # 扁平目录中同名文件会互相覆盖，因此必须在复制前明确报错。
    # 使用 casefold 比较，避免在大小写不敏感的文件系统上出现冲突。
    by_basename: dict[str, list[Path]] = defaultdict(list)
    for proto in protos:
        by_basename[proto.name.casefold()].append(proto)
    duplicates = {
        name: paths for name, paths in by_basename.items() if len(paths) > 1
    }
    if duplicates:
        lines = ["[错误] 存在同名（忽略大小写）的 .proto 文件，无法扁平编译："]
        for name in sorted(duplicates):
            paths = duplicates[name]
            names = ", ".join(sorted({path.name for path in paths}))
            lines.append(f"  - {names}:")
            for path in paths:
                lines.append(f"      {path.relative_to(REPO_ROOT).as_posix()}")
        raise SystemExit("\n".join(lines))

    return protos


def configure_console_encoding() -> None:
    """让中文日志在 Windows 管道或 UTF-8 终端中都能正常显示。"""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is None:
            continue
        try:
            reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, OSError, ValueError):
            pass


def ensure_grpc_tools() -> None:
    """确认当前解释器安装了 grpc_tools，避免子进程报难以理解的错误。"""
    if importlib.util.find_spec("grpc_tools") is None:
        raise SystemExit(
            f"[错误] 当前 Python 环境没有安装 grpc_tools：{sys.executable}\n"
            "请使用项目虚拟环境运行，例如："
            ".venv\\Scripts\\python.exe scripts\\gen_ws_protos.py"
        )


def compile_protos(protos: list[Path], flat_dir: Path, generated_dir: Path) -> None:
    """把 .proto 复制到临时扁平目录，并一次性调用 grpc_tools.protoc 编译。"""
    for proto in protos:
        shutil.copy2(proto, flat_dir / proto.name)

    # 以 flat_dir 为工作目录，传入相对文件名，满足 protoc 对 --proto_path 的要求。
    command = [
        sys.executable,
        "-m",
        "grpc_tools.protoc",
        f"-I{flat_dir}",
        f"--python_out={generated_dir}",
        *[proto.name for proto in sorted(protos, key=lambda item: item.name)],
    ]
    completed = subprocess.run(
        command,
        cwd=flat_dir,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if completed.returncode != 0:
        detail = "\n".join(
            part.strip()
            for part in (completed.stdout, completed.stderr)
            if part.strip()
        )
        raise SystemExit(
            f"[错误] grpc_tools.protoc 编译失败（退出码 {completed.returncode}）：\n{detail}"
        )
    if completed.stderr.strip():
        # protoc 成功时也可能输出警告，保留到 stderr 供排查。
        print(completed.stderr.strip(), file=sys.stderr)


def generated_output_name(generated: Path, generated_dir: Path) -> str:
    """返回生成模块在扁平输出目录中的文件名。

    protoc 会把文件名里的点号当成目录分隔符，例如 acfun.live.proto 会生成
    acfun/live_pb2.py。为了让全部模块平铺在 _proto/ 下，这里把相对路径
    用下划线连接为 acfun_live_pb2.py（与旧版 protoc 的命名方式一致）。
    """
    relative = generated.relative_to(generated_dir)
    if len(relative.parts) == 1:
        return relative.name
    return "_".join(relative.parts)


def import_statement_lines(source: str) -> set[int]:
    """用 tokenize 返回所有 import 语句占用的物理行号（跳过字符串与注释）。"""
    lines: set[int] = set()
    at_statement_start = True
    statement_start: int | None = None
    for token in tokenize.generate_tokens(io.StringIO(source).readline):
        if token.type in (tokenize.ENCODING, tokenize.NL, tokenize.COMMENT):
            continue
        if token.type in (tokenize.NEWLINE, tokenize.INDENT, tokenize.DEDENT):
            if statement_start is not None and token.type == tokenize.NEWLINE:
                lines.update(range(statement_start, token.end[0] + 1))
                statement_start = None
            at_statement_start = True
            continue
        if token.type == tokenize.ENDMARKER:
            if statement_start is not None:
                lines.update(range(statement_start, token.end[0] + 1))
            break
        if statement_start is not None:
            continue
        if (
            at_statement_start
            and token.type == tokenize.NAME
            and token.string in ("import", "from")
        ):
            statement_start = token.start[0]
        at_statement_start = False
    return lines


def rewrite_imports(source: str, module_renames: dict[str, str]) -> tuple[str, int]:
    """把生成代码中的本地 *_pb2 导入改写为包内相对导入。

    只改写 tokenize 识别出的 import 语句所在行，字符串字面量与注释中的同名文本
    保持原样；自检也只针对本地模块集合，不会误报 google.protobuf 等外部导入。
    """
    import_lines = import_statement_lines(source)
    lines = source.splitlines(keepends=True)
    total = 0

    def replace_nested(match: re.Match[str]) -> str:
        package, module, alias = match.group(1), match.group(2), match.group(3)
        old_module = f"{package}.{module}"
        if old_module not in module_renames:
            return match.group(0)
        return f"from . import {module_renames[old_module]} as {alias}"

    for index, line in enumerate(lines):
        if index + 1 not in import_lines:
            continue
        # 先处理带点号文件名产生的嵌套导入，再处理常见的扁平导入。
        rewritten_line, nested_count = NESTED_FROM_IMPORT_RE.subn(replace_nested, line)
        rewritten_line, alias_count = FLAT_ALIAS_IMPORT_RE.subn(
            r"from . import \1 as \2", rewritten_line
        )
        rewritten_line, plain_count = FLAT_PLAIN_IMPORT_RE.subn(
            r"from . import \1", rewritten_line
        )
        lines[index] = rewritten_line
        total += nested_count + alias_count + plain_count

    rewritten = "".join(lines)
    local_modules = set(module_renames.values())
    import_text = "".join(
        lines[index] for index in range(len(lines)) if index + 1 in import_lines
    )
    remaining_flat = [
        name for name in REMAINING_FLAT_IMPORT_RE.findall(import_text)
        if name in local_modules
    ]
    remaining_nested = [
        f"{package}.{module}"
        for package, module in REMAINING_NESTED_IMPORT_RE.findall(import_text)
        if f"{package}.{module}" in module_renames
    ]
    if remaining_flat or remaining_nested:
        raise SystemExit(
            f"[错误] 改写后仍残留未处理的本地导入：{remaining_flat[:5] or remaining_nested[:5]}"
        )
    return rewritten, total


def fix_builder_module_name(
    source: str, old_module: str, new_module: str
) -> tuple[str, int]:
    """把 BuildTopDescriptorsAndMessages 中的模块名同步为扁平后的名称。"""
    if old_module == new_module:
        return source, 0
    pattern = re.compile(
        r"(BuildTopDescriptorsAndMessages\(\s*DESCRIPTOR\s*,\s*)(['\"])"
        + re.escape(old_module)
        + r"\2"
    )
    return pattern.subn(rf"\1\2{new_module}\2", source)


def main() -> int:
    """执行完整生成流程，返回进程退出码。"""
    configure_console_encoding()
    ensure_grpc_tools()
    protos = collect_protos()
    print(f"[1/4] 收集到 {len(protos)} 个 .proto 文件")

    with tempfile.TemporaryDirectory(prefix="acfun_ws_protos_") as temp_root:
        temp_path = Path(temp_root)
        flat_dir = temp_path / "flat"
        generated_dir = temp_path / "generated"
        flat_dir.mkdir()
        generated_dir.mkdir()

        compile_protos(protos, flat_dir, generated_dir)
        generated_files = sorted(
            generated_dir.rglob("*_pb2.py"),
            key=lambda path: path.relative_to(generated_dir).as_posix(),
        )
        if len(generated_files) != len(protos):
            raise SystemExit(
                f"[错误] 期望生成 {len(protos)} 个模块，实际生成 {len(generated_files)} 个"
            )

        # 记录“原始模块名 -> 扁平模块名”，并检查扁平化后是否重名。
        output_names: dict[str, Path] = {}
        module_renames: dict[str, str] = {}
        for generated in generated_files:
            relative = generated.relative_to(generated_dir)
            flat_name = generated_output_name(generated, generated_dir)
            if flat_name in output_names:
                raise SystemExit(
                    f"[错误] 生成模块扁平化后重名：{flat_name}"
                    f"（{output_names[flat_name]} 与 {relative}）"
                )
            output_names[flat_name] = relative
            old_module = ".".join(relative.with_suffix("").parts)
            module_renames[old_module] = Path(flat_name).stem
        print(f"[2/4] protoc 编译完成，生成 {len(generated_files)} 个 _pb2.py 模块")

        OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
        rewritten_total = 0
        for generated in generated_files:
            relative = generated.relative_to(generated_dir)
            flat_name = generated_output_name(generated, generated_dir)
            old_module = ".".join(relative.with_suffix("").parts)
            new_module = Path(flat_name).stem
            # 用字节读写，避免 Windows 文本模式把生成代码的换行符改掉。
            source = generated.read_bytes().decode("utf-8")
            rewritten, count = rewrite_imports(source, module_renames)
            rewritten_total += count
            rewritten, rename_count = fix_builder_module_name(
                rewritten, old_module, new_module
            )
            expected_renames = 1 if old_module != new_module else 0
            if rename_count != expected_renames:
                raise SystemExit(
                    f"[错误] 无法同步 {relative} 的模块名：{old_module} -> {new_module}"
                )
            (OUTPUT_DIR / flat_name).write_bytes(rewritten.encode("utf-8"))

        # 清理上次生成、但本次已不存在的旧模块，保证重复运行结果一致。
        expected_names = set(output_names)
        for stale in list(OUTPUT_DIR.rglob("*_pb2.py")):
            if stale.parent != OUTPUT_DIR or stale.name not in expected_names:
                stale.unlink()

        INIT_FILE.write_bytes(INIT_CONTENT.encode("utf-8"))

    print(f"[3/4] 已改写 {rewritten_total} 处本地导入为包内相对导入")
    print(f"[4/4] 已写入 {OUTPUT_DIR.relative_to(REPO_ROOT).as_posix()}/（{len(generated_files)} 个模块 + __init__.py）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
