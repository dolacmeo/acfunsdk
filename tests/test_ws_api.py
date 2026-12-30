# coding=utf-8
"""WS 与现有 SDK 公共入口的集成测试（离线）。"""
from __future__ import annotations

import httpx
import pytest

from acfunsdk import Acer
from acfunsdk.page.live import AcLiveUp
from acfunsdk.ws.im import AcIM
from acfunsdk.ws.live import AcLiveRoom
from tests.test_live_offline import make_handler


def make_acer(handler=None):
    client = httpx.Client(transport=httpx.MockTransport(handler or make_handler()), trust_env=False)
    acer = Acer._from_parts(client, tokens={'visitor_st': 'v', 'userId': '1'})
    acer.did = 'web_did'
    acer.interval = 0
    return acer


def test_liveup_watch_returns_configured_room():
    acer = make_acer()
    up = AcLiveUp(acer, 2)
    room = up.watch()
    assert isinstance(room, AcLiveRoom)
    assert room.auth_provider is not None and room.room_provider is not None
    assert room.room_provider.snapshot().live_id == '5'
    room.close()


def test_liveup_watch_offline_raises():
    def handler(request):
        if request.url.path.endswith('/api/live/info'):
            return httpx.Response(200, json={'title': 't'})
        raise AssertionError(request.url.path)
    acer = make_acer(handler)
    up = AcLiveUp(acer, 3)
    with pytest.raises(RuntimeError):
        up.watch()


def test_acfun_acim_factory_requires_login():
    acer = make_acer()
    with pytest.raises(PermissionError):
        acer.acfun.AcIM()
    acer.is_logined = True
    acer.tokens = {'api_st': 'api', 'ssecurity': 's', 'userId': '1'}
    im = acer.acfun.AcIM()
    assert isinstance(im, AcIM)
    im.close()


def test_acer_close_closes_registered_ws_sessions():
    acer = make_acer()
    closed = []

    class Session:
        def close(self):
            closed.append(True)

    session = Session()
    acer._register_ws_session(session)
    acer.close()
    assert closed == [True]

def test_acwebsocket_compat_run_and_close():
    import base64
    import threading
    import time
    from types import SimpleNamespace
    from acfunsdk.ws.acws import AcWebSocket
    from acfunsdk.ws.auth import WsAuth
    from tests.ws_helpers import FakeServer

    key = base64.standard_b64encode(b'0' * 16).decode('ascii')
    auth = WsAuth(uid=1, did='web_test', is_logined=False, ssecurity=key, visitor_st='visitor')
    acer = SimpleNamespace(uid=1, did='web_test', is_logined=False,
                           tokens={'ssecurity': key, 'visitor_st': 'visitor'})
    server = FakeServer(auth, role='live')
    ws = AcWebSocket(acer, transport_factory=server.factory)
    thread = threading.Thread(target=ws.run, daemon=True)
    thread.start()
    deadline = time.time() + 2
    while time.time() < deadline and not ws.is_register_done:
        time.sleep(0.01)
    assert ws.is_register_done
    ws.close()
    thread.join(2)
    assert ws.is_close and not thread.is_alive()

