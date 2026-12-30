# coding=utf-8
"""真实直播 WS 集成测试（默认跳过，需显式开启网络）。"""
from __future__ import annotations

import os
import threading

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
            found = []
            events = room.events()

            def _consume():
                try:
                    for event in events:
                        if event.kind in ('action', 'state'):
                            found.append(event)
                            break
                except Exception:
                    pass

            consumer = threading.Thread(target=_consume, daemon=True)
            consumer.start()
            consumer.join(15.0)
            seen = found[0] if found else None
            assert seen is not None
        finally:
            room.close()
