# coding=utf-8
"""Offline tests for page/live.py (AcLive, LiveItem, AcLiveUp)."""
from __future__ import annotations

import json

import httpx
import pytest

from acfunsdk import Acer
from acfunsdk.page.live import AcLive, AcLiveUp, LiveItem


PLAY_RES = json.dumps({
    'liveAdaptiveManifest': [{
        'adaptationSet': {'representation': [
            {'defaultSelect': True, 'url': 'https://cdn/1.m3u8', 'name': '高清'},
            {'defaultSelect': False, 'url': 'https://cdn/2.m3u8', 'name': '标清'},
        ]},
    }]
})


def make_acer(handler):
    client = httpx.Client(transport=httpx.MockTransport(handler), trust_env=False)
    acer = Acer._from_parts(client, tokens={'visitor_st': 'v', 'userId': '1'})
    acer.did = 'did'
    acer.interval = 0
    return acer


def make_handler():
    def handler(request):
        u = request.url.path
        if u.endswith('/api/channel/list'):
            return httpx.Response(200, json={'liveList': [
                {'authorId': 1, 'title': 'T1', 'user': {'name': '主播'}, 'createTime': 1700000000000}]})
        if u.endswith('/api/live/info'):
            return httpx.Response(200, json={'createTime': 1700000000000, 'title': '房间', 'user': {'name': '主播'}})
        if u.endswith('/live/web/startPlay'):
            return httpx.Response(200, json={'result': 1, 'data': {
                'liveId': 5, 'availableTickets': [], 'enterRoomAttach': 'x', 'caption': '直播标题', 'videoPlayRes': PLAY_RES}})
        if u.endswith('/api/liveExtra/info'):
            return httpx.Response(200, json={'contributeList': {'feed': []}})
        if '/pay/wallet/balance' in u:
            return httpx.Response(200, json={'data': {'payWalletTypeToBalance': {'1': 100, '2': 200}}})
        if 'medalInfo' in u:
            return httpx.Response(200, json={'result': 0, 'data': []})
        if u.endswith('/rest/pc-direct/user/userInfo'):
            return httpx.Response(200, json={'result': 0, 'profile': {'userName': '主播'}})
        if '/audience/action/like' in u:
            return httpx.Response(200, json={'result': 1, 'data': {'count': 1}})
        if '/audience/action/comment' in u:
            return httpx.Response(200, json={'result': 1})
        if u.endswith('/gift/list'):
            return httpx.Response(200, json={'data': {'giftList': [{'giftId': 1, 'giftPrice': 1}], "externalDisplayGift": {'giftList': []}}})
        raise AssertionError(u)
    return handler


def test_aclive_list_and_liveup_loading():
    acer = make_acer(make_handler())
    live = AcLive(acer)
    assert live.referer.endswith('live.acfun.cn')
    assert live.list(obj=False)[0]['title'] == 'T1'
    objs = live.list(obj=True)
    assert objs[0].title == 'T1' and objs[0].username == '主播'
    assert repr(live)
    up = live.get(2)
    assert up.title == '房间'
    assert isinstance(up.live, LiveItem)
    assert up.live.is_open is True
    assert up.live.m3u8_url() == 'https://cdn/1.m3u8'
    assert up.live.m3u8_url(1) == 'https://cdn/2.m3u8'
    assert up.live.m3u8_url(0, only_url=False)['name'] == '高清'
    assert up.live.start_time
    assert up.live.title == '直播标题'
    assert up.contents()['contributeList'] == {'feed': []}
    assert up.qrcode and up.mobile_url and up.mobile_qrcode
    assert up.past_time > 0


def test_liveup_actions():
    acer = make_acer(make_handler())
    up = AcLiveUp(acer, 2)
    assert up.push_danmaku('hi') is True
    assert up.my_balance() == {'acb': 100, 'banana': 200}
    assert up.medal_info()['result'] == 0
    assert up.like(1) is True
    gifts = up.gift_list()
    assert '1' in gifts
    assert up.is_404 is False
    assert up.up().uid == 2


def test_liveup_not_open_title():
    def handler(request):
        u = request.url.path
        if u.endswith('/api/live/info'):
            return httpx.Response(200, json={'title': 't'})
        raise AssertionError(u)

    acer = make_acer(handler)
    up = AcLiveUp(acer, 3)
    assert up.live is None
    assert up.title == '未开播'
    assert up.cover is None
    assert up.push_danmaku('x') is False
    assert up.like(1) is False
    assert up.gift_list() is False
    assert up.send_gift(1, 1) is False


def test_live_cache_window():
    acer = make_acer(make_handler())
    live = AcLive(acer)
    calls = []
    orig = acer._request

    def counted(method, url, **kw):
        calls.append(url)
        return orig(method, url, **kw)

    acer._request = counted
    live.list()
    assert calls == []
    live.last_update = 0
    live.list()
    assert len(calls) == 1

def test_live_play_default_and_custom(monkeypatch, tmp_path):
    import acfunsdk.page.live as live_mod

    acer = make_acer(make_handler())
    up = AcLiveUp(acer, 2)
    live = up.live
    assert live is not None
    calls = []
    monkeypatch.setattr(live_mod, 'open_with_default_player', lambda url: calls.append(url) or 'default-proc')
    assert live.play() == 'default-proc'
    assert calls == ['https://cdn/1.m3u8']
    with pytest.raises(FileNotFoundError):
        live.play(str(tmp_path / 'missing.exe'))
    with pytest.raises(ValueError):
        live.play(quality=99)
    exe = tmp_path / 'PotPlayerMini64.exe'
    exe.write_bytes(b'')
    popens = []
    monkeypatch.setattr(live_mod.subprocess, 'Popen', lambda cmds, **kw: popens.append(cmds) or 'popen')
    assert live.play(str(exe)) == 'popen'
    assert popens[-1][0] == str(exe)
    assert popens[-1][1] == 'https://cdn/1.m3u8'
    assert '/title' in popens[-1]
    vlc = tmp_path / 'vlc.exe'
    vlc.write_bytes(b'')
    live.play(str(vlc), quality=1)
    assert popens[-1][1] == 'https://cdn/2.m3u8'
    assert '/title' not in popens[-1]
