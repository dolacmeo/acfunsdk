# coding=utf-8
"""WS 公共 API 风格、模块约定与懒加载测试。"""
from __future__ import annotations

import ast
import inspect
import re
import subprocess
import sys
from pathlib import Path
from typing import Iterator

import acfunsdk.ws as ws

WS_DIR = Path(__file__).resolve().parent.parent / 'acfunsdk' / 'ws'
CODING_RE = re.compile(r'^#.*coding[:=]\s*utf-8\b')
FORBIDDEN_IMPORT_PREFIXES = ('acfunsdk.base', 'acfunsdk.page')


def _ws_modules() -> list[Path]:
    """返回 acfunsdk/ws 下的顶层 Python 模块（不含 _proto 生成目录）。"""
    return sorted(
        path for path in WS_DIR.glob('*.py')
        if '_proto' not in path.parts
    )


def _has_author(tree: ast.Module) -> bool:
    for node in tree.body:
        if not isinstance(node, ast.Assign):
            continue
        if not any(isinstance(target, ast.Name) and target.id == '__author__' for target in node.targets):
            continue
        value = node.value
        if isinstance(value, ast.Constant) and isinstance(value.value, str) and value.value.strip():
            return True
    return False


def _has_future_annotations(tree: ast.Module) -> bool:
    for node in tree.body:
        if isinstance(node, ast.ImportFrom) and node.module == '__future__':
            if any(alias.name == 'annotations' for alias in node.names):
                return True
    return False


def _resolve_imports(tree: ast.Module, module_name: str) -> Iterator[str]:
    """展开 import/from-import（含相对导入）为完整模块名，便于检查依赖。"""
    package = module_name.split('.')[:-1]
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                yield alias.name
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                base = package[: len(package) - (node.level - 1)]
                prefix = '.'.join(base)
                module = f'{prefix}.{node.module}' if node.module else prefix
                yield module
                for alias in node.names:
                    yield f'{module}.{alias.name}'
            elif node.module:
                yield node.module
                for alias in node.names:
                    yield f'{node.module}.{alias.name}'


class _PrintFinder(ast.NodeVisitor):
    """查找不在 AcLiveScreen.display 内的 print() 调用。"""

    def __init__(self) -> None:
        self.scope: list[str] = []
        self.violations: list[int] = []

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        self.scope.append(node.name)
        self.generic_visit(node)
        self.scope.pop()

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self.scope.append(node.name)
        self.generic_visit(node)
        self.scope.pop()

    visit_AsyncFunctionDef = visit_FunctionDef

    def visit_Call(self, node: ast.Call) -> None:
        if isinstance(node.func, ast.Name) and node.func.id == 'print':
            if self.scope[-2:] != ['AcLiveScreen', 'display']:
                self.violations.append(node.lineno)
        self.generic_visit(node)


def test_ws_modules_follow_style_conventions():
    modules = _ws_modules()
    assert modules, '未找到 acfunsdk/ws 模块'
    for path in modules:
        source = path.read_text(encoding='utf-8')
        lines = source.splitlines()
        # 编码声明可选；若存在则必须声明 utf-8。
        for line in lines[:2]:
            if 'coding' in line:
                assert CODING_RE.match(line), f'{path.name}: 编码声明必须为 utf-8'
        tree = ast.parse(source, filename=str(path))
        assert ast.get_docstring(tree), f'{path.name}: 缺少模块 docstring'
        assert _has_author(tree), f'{path.name}: 缺少 __author__'
        assert _has_future_annotations(tree), f'{path.name}: 缺少 from __future__ import annotations'


def test_public_ws_classes_and_members_have_docstrings():
    public_classes = [name for name in ws.__all__ if inspect.isclass(getattr(ws, name))]
    assert public_classes, 'acfunsdk.ws.__all__ 中没有公开类'
    for class_name in public_classes:
        cls = getattr(ws, class_name)
        assert (cls.__doc__ or '').strip(), class_name
        for member_name, member in inspect.getmembers(cls):
            if member_name.startswith('_'):
                continue
            if inspect.isfunction(member) or inspect.ismethod(member) or isinstance(member, property):
                assert (member.__doc__ or '').strip(), f'{class_name}.{member_name}'


def test_ws_library_code_has_no_print():
    violations: list[str] = []
    for path in _ws_modules():
        tree = ast.parse(path.read_text(encoding='utf-8'), filename=str(path))
        finder = _PrintFinder()
        finder.visit(tree)
        violations.extend(f'{path.name}:{line}' for line in finder.violations)
    assert not violations, f'库代码禁止 print（仅 AcLiveScreen.display 允许）: {violations}'


def test_ws_modules_do_not_import_http_core():
    violations: list[str] = []
    for path in _ws_modules():
        tree = ast.parse(path.read_text(encoding='utf-8'), filename=str(path))
        module_name = f'acfunsdk.ws.{path.stem}'
        for imported in _resolve_imports(tree, module_name):
            for forbidden in FORBIDDEN_IMPORT_PREFIXES:
                if imported == forbidden or imported.startswith(forbidden + '.'):
                    violations.append(f'{path.name}: {imported}')
    assert not violations, f'ws 模块不应依赖 acfunsdk.base/page（AcSource 例外）: {violations}'


def test_import_acfunsdk_does_not_load_ws_dependencies():
    code = (
        "import sys, acfunsdk; "
        "assert 'acfunsdk.ws' not in sys.modules; "
        "assert 'google.protobuf' not in sys.modules; "
        "assert 'websocket' not in sys.modules"
    )
    result = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


class _ClassMutableFinder(ast.NodeVisitor):
    """查找类体中的可变默认值字面量（dict/list/set）。"""

    def __init__(self) -> None:
        self.violations: list[str] = []

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        for stmt in node.body:
            if isinstance(stmt, ast.Assign) and isinstance(stmt.value, (ast.Dict, ast.List, ast.Set)):
                self.violations.append(f'{node.name}:{stmt.lineno}')
        self.generic_visit(node)


def test_ws_modules_have_no_class_level_mutable_defaults():
    violations: list[str] = []
    for path in _ws_modules():
        tree = ast.parse(path.read_text(encoding='utf-8'), filename=str(path))
        finder = _ClassMutableFinder()
        finder.visit(tree)
        violations.extend(f'{path.name}:{item}' for item in finder.violations)
    assert not violations, f'类级可变默认值应改为模块级只读常量: {violations}'
