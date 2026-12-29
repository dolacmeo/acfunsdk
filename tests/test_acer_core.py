# coding=utf-8
"""Offline tests for Acer core: request layer, cookies, login/logout, helpers."""
from __future__ import annotations

import json

import httpx
import pytest

from acfunsdk import Acer
from acfunsdk.exceptions import AcExploded, TingBuDong
from acfunsdk.page.utils import B64s


class _R:
    def __init__(self, data=None, status=200, cookies=None, text='', headers=None):
        self._data = data if data is not None else {}
        self.status_code = status
        self.cookies = cookies or {}
        self.text = text
        self.headers = headers or {}

    def json(self):
        return self._data


def make_acer(handler=None, **config):
    if handler is None:
        handler = lambda request: httpx.Response(200, json={'result': 0})
    client = httpx.Client(transport=httpx.MockTransport(handler), trust_env=False)
    return Acer._from_parts(client, config=config)


def test_from_parts_properties_and_repr():
    acer = make_acer()
    assert acer.referer.endswith('/member/')
    assert acer.uid is None
    assert acer.username is None
    assert repr(acer) == 'Acer(#UNKNOWN)'
    acer.is_logined = True
    acer.data = {'userId': 1, 'userName': 'u'}
    assert acer.uid == 1
    assert acer.username == 'u'
    assert repr(acer) == 'Acer(#1@u)'


def test_context_manager_closes():
    with make_acer() as acer:
        client = acer.client
    assert client.is_closed is True


def test_request_429_retry_after(monkeypatch):
    calls = []
    sleeps = []

    def handler(request):
        calls.append(1)
        if len(calls) == 1:
            return httpx.Response(429, headers={'Retry-After': '0.2'}, text='')
        return httpx.Response(200, text='ok')

    monkeypatch.setattr('acfunsdk.base.time.sleep', lambda s: sleeps.append(s))
    acer = make_acer(handler, retries=1)
    try:
        resp = acer._request('GET', 'https://www.acfun.cn/x')
    finally:
        acer.close()
    assert resp.status_code == 200
    assert sleeps == [0.2]


def test_request_methods_and_post_not_retried(monkeypatch):
    monkeypatch.setattr('acfunsdk.base.time.sleep', lambda s: None)
    calls = []

    def handler(request):
        calls.append(request.method)
        return httpx.Response(500, text='err')

    acer = make_acer(handler, retries=1)
    try:
        r1 = acer._request('POST', 'https://www.acfun.cn/x')
        r2 = acer._request('PUT', 'https://www.acfun.cn/x')
    finally:
        acer.close()
    assert r1.status_code == 500 and r2.status_code == 500
    assert calls == ['POST', 'PUT']


def test_request_exception_mapping(monkeypatch):
    monkeypatch.setattr('acfunsdk.base.time.sleep', lambda s: None)

    def make_raiser(exc):
        def handler(request):
            raise exc
        return handler

    acer = make_acer(make_raiser(httpx.ConnectError('x')), retries=0)
    try:
        with pytest.raises(AcExploded):
            acer._request('GET', 'https://www.acfun.cn/x')
    finally:
        acer.close()
    acer = make_acer(make_raiser(httpx.ReadTimeout('x')), retries=0)
    try:
        with pytest.raises(AcExploded):
            acer._request('GET', 'https://www.acfun.cn/x')
    finally:
        acer.close()
    acer = make_acer(make_raiser(httpx.RemoteProtocolError('x')), retries=0)
    try:
        with pytest.raises(AcExploded):
            acer._request('GET', 'https://www.acfun.cn/x')
    finally:
        acer.close()


def test_update_token_and_sleep():
    acer = make_acer()
    acer.is_logined = True
    acer.tokens = {'api_st': 'st'}
    assert acer.update_token({'a': 1}) == {'a': 1, 'acfun.midground.api_st': 'st'}
    acer.is_logined = False
    acer.tokens = {'visitor_st': 'vs'}
    assert acer.update_token({}) == {'acfun.api.visitor_st': 'vs'}
    acer.tokens = {}
    with pytest.raises(TingBuDong):
        acer.update_token({})
    acer.interval = 0
    acer._sleep(1)
    acer.interval = 0.01
    acer._sleep(1)
    assert acer._backoff(0) == 0.5 and acer._backoff(10) == 2.0
    assert acer._retry_wait(_R(), 0) == 0.5
    assert acer._retry_wait(httpx.Response(429, headers={'Retry-After': '3'}), 0) == 3.0
    assert acer._retry_wait(httpx.Response(429, headers={'Retry-After': 'bad'}), 1) == 1.0


def test_cookie_path_and_loading(tmp_path, monkeypatch):
    acer = make_acer()
    assert acer._cookie_path('u').endswith('u.cookies')
    acer.cookie_dir = str(tmp_path)
    path = tmp_path / 'u.cookies'
    with pytest.raises(FileNotFoundError):
        acer.loading('u')
    raw = json.dumps({'a': 'b'}).encode()
    path.write_bytes(B64s(raw, 1).b64encode())
    acer._get_personal = lambda: None
    acer.loading('u')
    assert acer.is_logined is True
    path.write_bytes(b'not-a-cookie')
    bad_acer = make_acer()
    bad_acer.cookie_dir = str(tmp_path)
    with pytest.raises(TingBuDong):
        bad_acer.loading('u')


def test_login_and_logout(tmp_path):
    acer = make_acer()
    acer.cookie_dir = str(tmp_path)
    acer._get_personal = lambda: None
    acer._request = lambda *a, **k: _R({'result': 0})
    assert acer.login('u', 'p') is True
    assert (tmp_path / 'u.cookies').is_file()
    acer2 = make_acer()
    acer2._request = lambda *a, **k: _R({'result': 1})
    assert acer2.login('u', 'bad') is False
    acer3 = make_acer()
    acer3.is_logined = True
    acer3.data = {'x': 1}
    acer3.tokens = {'a': 1}
    acer3._request = lambda *a, **k: _R({})
    assert acer3.logout() is True
    assert acer3.is_logined is False and acer3.data == {} and acer3.tokens == {}
    assert isinstance(acer3.acfun, object)


def test_get_personal_logged_and_visitor():
    acer = make_acer()
    acer.is_logined = True

    def req(method, url, **kw):
        if url.endswith('/app/'):
            return _R(cookies={'_did': 'web_did'}, text='<html>')
        if url.endswith('/rest/web/token/get'):
            return _R({'result': 0, 'ssecurity': 's', 'acfun.midground.api_st': 'st', 'acfun.midground.api.at': 'at'})
        if url.endswith('/personalInfo'):
            return _R({'result': 0, 'info': {'userId': 1, 'userName': 'u'}})
        if url.endswith('/favorite/folder/list'):
            return _R({'result': 1})
        raise AssertionError(url)

    acer._request = req
    acer._get_personal()
    assert acer.did == 'web_did' and acer.tokens['api_st'] == 'st' and acer.data['userId'] == 1
    assert acer.message is not None and acer.bananamall is not None
    visitor = make_acer()

    def freq(method, url, **kw):
        if url.endswith('/app/'):
            return _R(cookies={'_did': 'web_v'}, text='<html>')
        if url.endswith('/visitor/login'):
            return _R({'result': 0, 'userId': '9', 'acSecurity': 's', 'acfun.api.visitor_st': 'v'})
        raise AssertionError(url)

    visitor._request = freq
    visitor._get_personal()
    assert visitor.tokens == {'userId': '9', 'ssecurity': 's', 'visitor_st': 'v'}


def test_personal_error_paths():
    acer = make_acer()
    acer._request = lambda *a, **k: _R(status=500)
    with pytest.raises(AcExploded):
        acer._get_personal()
    acer2 = make_acer()
    acer2._request = lambda *a, **k: _R(_JsonErr())
    with pytest.raises(TingBuDong):
        acer2._get_personal()


class _JsonErr(dict):
    def get(self, k, default=None):
        if k == 'result':
            return 1
        return default


def test_account_helpers():
    acer = make_acer()
    acer.is_logined = True
    acer.tokens = {'api_st': 'st'}
    acer._request = lambda *a, **k: _R({'result': 0, 'data': {'aCoinAmount': 1}})
    assert acer.acoin() == {'aCoinAmount': 1}
    acer._request = lambda *a, **k: _R({'result': 0})
    assert acer.setup_signature('sig') is True
    acer.data = {'signIn': True}
    assert acer.signin() is True
    acer.data = {}
    assert acer.signin() is True
    assert acer.throw_banana(2, 1, 3) is True
    acer._request = lambda *a, **k: _R({'result': 1})
    assert acer.like_add(2, 1) is True
    assert acer.like_delete('1', 1) is True
    acer._request = lambda *a, **k: _R({'result': 0, 'histories': [{'resourceType': 2, 'resourceId': 1}]})
    assert acer.history()['histories'] == [{'resourceType': 2, 'resourceId': 1}]
    acer.acfun.resource = lambda rtype, rid: (rtype, rid)
    assert acer.history(obj=True)['histories'] == [(2, 1)]
    assert acer.history_del_all() is True
    acer._request = lambda *a, **k: _R({'result': 5})
    with pytest.raises(TingBuDong):
        acer.history()