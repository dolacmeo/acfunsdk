# coding=utf-8
"""真实直播 WS 集成测试（默认跳过，需显式开启网络）。"""
from __future__ import annotations

import os
import queue
import time

import pytest

from acfunsdk import Acer


@pytest.mark.integration
def test_real_live_ws_receives_event_and_closes():
    if os.environ.get('ACFUNSDK_TEST_WS_INTEGRATION', '').strip().lower() not in ('1', 'true', 'yes'):
        pytest.skip('set ACFUNSDK_TEST_WS_INTEGRATION=1 to run real WS integration')
    uid_env = os.environ.get('ACFUNSDK_TEST_LIVE_UID')
    with Acer(trust_env=False, timeout=20) as acer:
        room = None
        if uid_env:
            live = acer.acfun.AcLiveUp(int(uid_env))
            room = live.watch(auto_reconnect=False, request_timeout=15)
        else:
            page = acer.acfun.AcLive()
            for up in page.list(obj=True) or []:
                try:
                    room = up.watch(auto_reconnect=False, request_timeout=15)
                    break
                except RuntimeError:
                    continue
        if room is None:
            pytest.skip('no live room available')
        room.start(timeout=15)
        try:
            seen = None
            deadline = time.time() + 15
            while time.time() < deadline:
                try:
                    event = room._events.get(timeout=0.5)
                except queue.Empty:
                    continue
                if event.kind in ('action', 'state'):
                    seen = event
                    break
            assert seen is not None
        finally:
            room.close()
