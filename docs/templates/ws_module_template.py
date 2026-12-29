# coding=utf-8
"""WS 模块模板：复制后替换 AcExample 与具体实现。"""
from __future__ import annotations

__author__ = 'dolacmeo'

__all__ = ('AcExample',)


class AcExample:
    """示例对象：一句话说明它代表什么、负责什么。"""

    def __init__(self, acer=None):
        self.acer = acer

    def watch(self, *, on_event=None):
        """观看直播：创建 AcLiveRoom 会话，供 with/start 进入直播间。"""
        raise NotImplementedError

    def close(self):
        """关闭会话：尽力发送退出/注销并释放连接。"""
        raise NotImplementedError
