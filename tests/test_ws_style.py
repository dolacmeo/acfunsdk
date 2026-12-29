# coding=utf-8
"""WS 公共 API 风格与懒加载测试。"""
from __future__ import annotations

import inspect
import subprocess
import sys

import acfunsdk.ws as ws


def test_public_ws_classes_and_members_have_docstrings():
    names = ('AcLiveRoom', 'AcLiveScreen', 'AcLiveDanmaku', 'AcLiveReader', 'AcIM', 'AcWebSocket', 'ProtosMaker')
    for class_name in names:
        cls = getattr(ws, class_name)
        assert (cls.__doc__ or '').strip(), class_name
        for member_name, member in inspect.getmembers(cls):
            if member_name.startswith('_'):
                continue
            if inspect.isfunction(member) or isinstance(member, property):
                assert (member.__doc__ or '').strip(), f'{class_name}.{member_name}'


def test_import_acfunsdk_does_not_load_ws_dependencies():
    code = (
        "import sys, acfunsdk; "
        "assert 'acfunsdk.ws' not in sys.modules; "
        "assert 'google.protobuf' not in sys.modules; "
        "assert 'websocket' not in sys.modules"
    )
    result = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
