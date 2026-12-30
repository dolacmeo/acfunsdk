# coding=utf-8
"""Offline tests for unified Web/App login and App v2 cookie persistence."""
from __future__ import annotations

import json

import httpx
import pytest

from acfunsdk import Acer
from acfunsdk.exceptions import WabbyWabbo
from acfunsdk.page.utils import B64s


def make_acer(handler, **config):
    client = httpx.Client(transport=httpx.MockTransport(handler), trust_env=False)
    return Acer._from_parts(client, config=config)


def read_cookie_file(path):
    raw = B64s(path.read_bytes(), len('u')).b64decode()
    return json.loads(raw.decode())


def test_web_login_keeps_legacy_cookie_format_and_sets_access_token(tmp_path):
    calls = []

    def handler(request):
        calls.append((request.method, request.url.path))
        if request.url.path == '/app/':
            return httpx.Response(200, text='<html>', headers={'set-cookie': '_did=web-did; Path=/'})
        if request.url.path == '/rest/web/login/signin':
            return httpx.Response(200, json={'result': 0}, headers={'set-cookie': 'old_token=web-token; Path=/'})
        if request.url.path == '/rest/web/token/get':
            return httpx.Response(200, json={'result': 0, 'ssecurity': 's', 'acfun.midground.api_st': 'st', 'acfun.midground.api.at': 'at-token'})
        if request.url.path.endswith('/personalInfo'):
            return httpx.Response(200, json={'result': 0, 'info': {'userId': 7, 'userName': 'webuser'}})
        if request.url.path.endswith('/favorite/folder/list'):
            return httpx.Response(200, json={'result': 1})
        raise AssertionError(request.url)

    acer = make_acer(handler, cookie_dir=str(tmp_path))
    try:
        assert acer.login('u', 'p') is True
        assert acer.login_mode == 'web'
        assert acer.is_logined is True
        assert acer.tokens['api_at'] == 'at-token'
        assert acer.tokens['access_token'] == 'at-token'
        assert acer.data['userId'] == 7
        payload = read_cookie_file(tmp_path / 'u.cookies')
        assert 'version' not in payload and 'cookies' not in payload
        assert isinstance(payload, dict)
        assert ('POST', '/rest/web/login/signin') in calls
        assert ('POST', '/rest/web/token/get') in calls
        assert not any('/rest/app/login/signin' in path for _, path in calls)
    finally:
        acer.close()


def test_app_login_normalizes_session_and_saves_v2_cookie(tmp_path):
    calls = []

    def handler(request):
        calls.append((request.method, request.url.path))
        if request.url.path == '/app/':
            return httpx.Response(200, text='<html>', headers={'set-cookie': '_did=app-did; Path=/'})
        if request.url.path == '/rest/app/login/signin':
            assert request.url.params.get('product') == 'ACFUN_APP'
            assert request.headers.get('appVersion') == '7.11.0.1334'
            return httpx.Response(200, json={
                'result': 0,
                'token': 'app-token',
                'acPasstoken': 'demo-pass',
                'acSecurity': 'ac-sec',
                'userid': 42,
                'username': 'appuser',
                'avatar': 'avatar.png',
                'first_login': False,
            })
        if request.url.path == '/rest/app/token/get':
            return httpx.Response(200, json={
                'acfun.midground.api_st': 'st',
                'ssecurity': 's',
                'userId': '42',
            })
        if request.url.path.endswith('/favorite/folder/list'):
            return httpx.Response(200, json={'result': 1})
        raise AssertionError(request.url)

    acer = make_acer(handler, cookie_dir=str(tmp_path))
    try:
        assert acer.login('u', 'p', mode='app') is True
        assert acer.login_mode == 'app'
        assert acer.is_logined is True
        assert acer.did == 'app-did'
        assert acer.uid == 42 and acer.username == 'appuser'
        assert acer.tokens['access_token'] == 'app-token'
        assert acer.tokens['api_at'] == 'app-token'
        assert acer.tokens['api_st'] == 'st'
        assert acer.tokens['ssecurity'] == 's'
        assert acer.tokens['userId'] == '42'
        assert 'token' not in acer.data and 'acPasstoken' not in acer.data
        assert acer.client.cookies.get('auth_key') == '42'
        assert acer.client.cookies.get('userId') == '42'
        assert acer.client.cookies.get('acPasstoken') == 'demo-pass'
        assert acer.client.cookies.get('old_token') == 'app-token'
        assert acer.client.cookies.get('acfun.midground.api_st') == 'st'
        assert ('POST', '/rest/app/login/signin') in calls
        assert ('POST', '/rest/app/token/get') in calls
        assert not any('/rest/web/login/signin' in path for _, path in calls)
        assert not any('/personalInfo' in path for _, path in calls)
        payload = read_cookie_file(tmp_path / 'u.cookies')
        assert payload['version'] == 2 and payload['mode'] == 'app'
        assert payload['tokens']['access_token'] == 'app-token'
        assert payload['data']['userId'] == 42
        assert payload['did'] == 'app-did'
        assert payload['cookies']['old_token'] == 'app-token'
    finally:
        acer.close()

    acer2 = make_acer(handler, cookie_dir=str(tmp_path))
    try:
        acer2.loading('u')
        assert acer2.is_logined is True and acer2.login_mode == 'app'
        assert acer2.tokens['access_token'] == 'app-token'
        assert acer2.uid == 42 and acer2.username == 'appuser'
    finally:
        acer2.close()


def test_app_login_uses_token_for_app_requests(tmp_path):
    def handler(request):
        if request.url.path == '/app/':
            return httpx.Response(200, text='<html>', headers={'set-cookie': '_did=app-did; Path=/'})
        if request.url.path == '/rest/app/login/signin':
            return httpx.Response(200, json={'result': 0, 'token': 'app-token', 'acPasstoken': 'demo-pass', 'userid': 42, 'username': 'appuser'})
        if request.url.path == '/rest/app/token/get':
            return httpx.Response(200, json={'acfun.midground.api_st': 'st', 'ssecurity': 's', 'userId': '42'})
        if request.url.path.endswith('/favorite/folder/list'):
            return httpx.Response(200, json={'result': 1})
        if request.url.path == '/rest/app/configuration/navigationBar':
            return httpx.Response(200, json={'result': 0, 'tabs': []})
        raise AssertionError(request.url)

    acer = make_acer(handler, cookie_dir=str(tmp_path))
    try:
        assert acer.login('u', 'p', mode='app') is True
        assert acer.app.nav_bar()['result'] == 0
        # nav_bar 请求是最后一个请求，验证 App headers
        assert acer.app._headers()['uid'] == '42'
        assert acer.app._headers()['access_token'] == 'app-token'
    finally:
        acer.close()


def test_app_login_failure_and_invalid_mode(tmp_path):
    def handler(request):
        if request.url.path == '/rest/app/login/signin':
            return httpx.Response(200, json={'result': 100001004, 'error_msg': '该用户未注册'})
        raise AssertionError(request.url)

    acer = make_acer(handler, cookie_dir=str(tmp_path))
    try:
        assert acer.login('u', 'bad', mode='app') is False
        assert acer.is_logined is False
        assert not (tmp_path / 'u.cookies').exists()
        with pytest.raises(ValueError):
            acer.login('u', 'p', mode='invalid')
    finally:
        acer.close()






def test_login_failure_rolls_back_partial_state(tmp_path):
    def handler(request):
        if request.url.path == '/app/':
            return httpx.Response(403, text='forbidden')
        if request.url.path == '/rest/app/login/signin':
            return httpx.Response(200, json={'result': 0, 'token': 'app-token', 'acPasstoken': 'demo-pass', 'userid': 42, 'username': 'appuser'})
        if request.url.path == '/rest/app/token/get':
            return httpx.Response(200, json={'result': 105001, 'error_msg': 'sign required'})
        raise AssertionError(request.url)

    acer = make_acer(handler, cookie_dir=str(tmp_path))
    try:
        with pytest.raises(WabbyWabbo):
            acer.login('u', 'p', mode='app')
        assert acer.is_logined is False
        assert acer.login_mode == 'web'
        assert acer.tokens == {} and acer.data == {}
        assert acer.client.cookies.get('old_token') is None
        assert not (tmp_path / 'u.cookies').exists()
    finally:
        acer.close()


def test_web_login_personalinfo_missing_userid_keeps_token_userid(tmp_path):
    def handler(request):
        if request.url.path == '/rest/web/login/signin':
            return httpx.Response(200, json={'result': 0, 'userId': 7, 'username': 'webuser'})
        if request.url.path == '/app/':
            return httpx.Response(200, text='<html>', headers={'set-cookie': '_did=web-did; Path=/'})
        if request.url.path == '/rest/web/token/get':
            return httpx.Response(200, json={'result': 0, 'ssecurity': 's', 'userId': 7, 'acfun.midground.api_st': 'st', 'acfun.midground.api.at': 'at-token'})
        if request.url.path.endswith('/personalInfo'):
            return httpx.Response(200, json={'result': 0, 'info': {'userName': 'webuser'}})
        if request.url.path.endswith('/favorite/folder/list'):
            return httpx.Response(200, json={'result': 1})
        raise AssertionError(request.url)

    acer = make_acer(handler, cookie_dir=str(tmp_path))
    try:
        assert acer.login('u', 'p') is True
        assert acer.data['userId'] == 7 and acer.data['userName'] == 'webuser'
        assert acer.uid == 7
        assert acer.app._headers()['uid'] == '7'
    finally:
        acer.close()


def test_web_login_personalinfo_403_falls_back_to_app(tmp_path):
    calls = []

    def handler(request):
        calls.append(request.url.path)
        if request.url.path == '/rest/web/login/signin':
            return httpx.Response(200, json={'result': 0, 'userId': 7, 'username': 'webuser'})
        if request.url.path == '/app/':
            return httpx.Response(403, text='forbidden')
        if request.url.path == '/rest/web/token/get':
            return httpx.Response(200, json={'result': 0, 'ssecurity': 's', 'userId': 7, 'acfun.midground.api_st': 'st', 'acfun.midground.api.at': 'at-token'})
        if request.url.path.endswith('/personalInfo'):
            return httpx.Response(403, text='forbidden')
        if request.url.path == '/rest/app/user/personalInfo':
            return httpx.Response(200, json={'result': 0, 'info': {'userId': 7, 'userName': 'webuser', 'avatar': 'a.png'}})
        if request.url.path.endswith('/favorite/folder/list'):
            return httpx.Response(200, json={'result': 1})
        raise AssertionError(request.url)

    acer = make_acer(handler, cookie_dir=str(tmp_path))
    try:
        assert acer.login('u', 'p') is True
        assert acer.login_mode == 'web'
        assert acer.data['userId'] == 7 and acer.data['userName'] == 'webuser'
        assert acer.tokens['access_token'] == 'at-token'
        assert acer.tokens['userId'] == 7
        assert acer.client.cookies.get('acfun.midground.api_st') == 'st'
        assert '/rest/app/user/personalInfo' in calls
    finally:
        acer.close()




def test_failed_relogin_preserves_existing_session(tmp_path):
    def handler(request):
        if request.url.path == '/rest/app/login/signin':
            return httpx.Response(200, json={'result': 100001004, 'error_msg': 'bad credentials'})
        if request.url.path == '/rest/web/login/signin':
            return httpx.Response(200, json={'result': 100001004, 'error_msg': 'bad credentials'})
        raise AssertionError(request.url)

    acer = make_acer(handler, cookie_dir=str(tmp_path))
    acer.is_logined = True
    acer.login_mode = 'web'
    acer.tokens = {'access_token': 'keep-token', 'api_st': 'keep-st'}
    acer.data = {'userId': 42, 'userName': 'keepuser'}
    acer.client.cookies.set('auth_key', '42')
    try:
        assert acer.login('u', 'bad', mode='app') is False
        assert acer.is_logined is True
        assert acer.login_mode == 'web'
        assert acer.tokens == {'access_token': 'keep-token', 'api_st': 'keep-st'}
        assert acer.data == {'userId': 42, 'userName': 'keepuser'}
        assert acer.client.cookies.get('auth_key') == '42'
        assert acer.login('u', 'bad', mode='web') is False
        assert acer.is_logined is True and acer.tokens['access_token'] == 'keep-token'
    finally:
        acer.close()


def test_loading_token_failure_rolls_back_state(tmp_path):
    state = {'fail_token': False}

    def handler(request):
        if request.url.path == '/app/':
            return httpx.Response(403, text='forbidden')
        if request.url.path == '/rest/web/login/signin':
            return httpx.Response(200, json={'result': 0, 'userId': 42, 'username': 'origuser'})
        if request.url.path == '/rest/web/token/get':
            if state['fail_token']:
                return httpx.Response(200, json={'result': 105001, 'error_msg': 'token fail'})
            return httpx.Response(200, json={'result': 0, 'ssecurity': 's1', 'userId': 42, 'acfun.midground.api_st': 'st1', 'acfun.midground.api.at': 'at1'})
        if request.url.path.endswith('/personalInfo'):
            return httpx.Response(403, text='forbidden')
        if request.url.path == '/rest/app/user/personalInfo':
            return httpx.Response(200, json={'result': 0, 'info': {'userId': 42, 'userName': 'origuser'}})
        if request.url.path.endswith('/favorite/folder/list'):
            return httpx.Response(200, json={'result': 1})
        raise AssertionError(request.url)

    acer = make_acer(handler, cookie_dir=str(tmp_path))
    try:
        assert acer.login('orig', 'p', mode='web') is True
        before_tokens = dict(acer.tokens)
        before_data = dict(acer.data)
        state['fail_token'] = True
        with pytest.raises(WabbyWabbo):
            acer.loading('orig')
        assert acer.is_logined is True
        assert acer.login_mode == 'web'
        assert acer.tokens == before_tokens
        assert acer.data == before_data
    finally:
        acer.close()




def test_app_login_cookies_scoped_to_acfun_and_rollback_keeps_domains(tmp_path):
    seen_cookies = []

    def handler(request):
        if str(request.url).startswith('https://example.com/'):
            seen_cookies.append(request.headers.get('cookie') or '')
            return httpx.Response(200, json={'ok': True})
        if request.url.path == '/app/':
            return httpx.Response(200, text='<html>', headers={'set-cookie': '_did=app-did; Path=/; Domain=.acfun.cn'})
        if request.url.path == '/rest/app/login/signin':
            return httpx.Response(200, json={
                'result': 0, 'token': 'app-token',
                'acPasstoken': 'demo-pass-value', 'userid': 42, 'username': 'appuser',
            })
        if request.url.path == '/rest/app/token/get':
            return httpx.Response(200, json={'result': 0, 'ssecurity': 's', 'userId': 42, 'acfun.midground.api_st': 'st'})
        if request.url.path.endswith('/favorite/folder/list'):
            return httpx.Response(200, json={'result': 1})
        raise AssertionError(request.url)

    acer = make_acer(handler, cookie_dir=str(tmp_path))
    try:
        assert acer.login('u', 'p', mode='app') is True
        acer.client.get('https://example.com/probe')
        assert seen_cookies and 'acPasstoken' not in seen_cookies[0] and 'old_token' not in seen_cookies[0]
        for c in acer.client.cookies.jar:
            if c.name in ('auth_key', 'userId', 'acPasstoken', 'old_token', 'acfun.midground.api_st'):
                assert c.domain == '.acfun.cn'

        # Same-name cookies on two domains must not trigger CookieConflict anywhere
        acer.client.cookies.set('old_token', 'domain-specific', domain='id.app.acfun.cn', path='/')
        assert acer.app._access_token()
        snap = acer._snapshot_login_state()
        acer._restore_login_state(snap)
        domains = {c.domain for c in acer.client.cookies.jar if c.name == 'old_token'}
        assert domains == {'.acfun.cn', 'id.app.acfun.cn'}
    finally:
        acer.close()


def test_login_bad_json_rolls_back_set_cookie(tmp_path):
    def handler(request):
        if request.url.path == '/app/':
            return httpx.Response(200, text='<html>')
        if request.url.path == '/rest/app/login/signin':
            return httpx.Response(200, text='<html>bad gateway</html>', headers={'set-cookie': 'acPasstoken=leaked; Domain=id.app.acfun.cn; Path=/'})
        raise AssertionError(request.url)

    acer = make_acer(handler, cookie_dir=str(tmp_path))
    acer.client.cookies.set('keep_me', 'yes', domain='.acfun.cn', path='/')
    try:
        with pytest.raises(json.JSONDecodeError):
            acer.login('u', 'p', mode='app')
        names = [c.name for c in acer.client.cookies.jar]
        assert 'acPasstoken' not in names
        keep = [c for c in acer.client.cookies.jar if c.name == 'keep_me']
        assert keep and keep[0].domain == '.acfun.cn'
        assert acer.is_logined is False
    finally:
        acer.close()


def test_v2_cookie_reload_preserves_cookie_domain(tmp_path):
    state = {'count': 0}

    def handler(request):
        if request.url.path == '/app/':
            return httpx.Response(200, text='<html>', headers={'set-cookie': '_did=app-did; Domain=.acfun.cn; Path=/'})
        if request.url.path == '/rest/app/login/signin':
            return httpx.Response(200, json={'result': 0, 'token': 'app-token', 'acPasstoken': 'demo-pass-value', 'userid': 42, 'username': 'appuser'}, headers={'set-cookie': 'host_only=1; Path=/'})
        if request.url.path == '/rest/app/token/get':
            state['count'] += 1
            return httpx.Response(200, json={'result': 0, 'ssecurity': 's', 'userId': 42, 'acfun.midground.api_st': 'st'})
        if request.url.path.endswith('/favorite/folder/list'):
            return httpx.Response(200, json={'result': 1})
        raise AssertionError(request.url)

    acer = make_acer(handler, cookie_dir=str(tmp_path))
    try:
        assert acer.login('u', 'p', mode='app') is True
        assert state['count'] == 1
        assert acer.loading('u') is None
        assert acer.is_logined is True and acer.login_mode == 'app'
        assert state['count'] == 2
        old_tokens = [c for c in acer.client.cookies.jar if c.name == 'old_token']
        assert old_tokens and all(c.domain == '.acfun.cn' for c in old_tokens)
    finally:
        acer.close()


def test_app_logout_uses_app_endpoint_and_clears_state(tmp_path):
    calls = []

    def handler(request):
        calls.append(request.url.path)
        if request.url.path == '/app/':
            return httpx.Response(200, text='<html>', headers={'set-cookie': '_did=app-did; Path=/'})
        if request.url.path == '/rest/app/login/signin':
            return httpx.Response(200, json={'result': 0, 'token': 'app-token', 'acPasstoken': 'demo-pass', 'userid': 42, 'username': 'appuser'})
        if request.url.path == '/rest/app/token/get':
            return httpx.Response(200, json={'acfun.midground.api_st': 'st', 'ssecurity': 's', 'userId': '42'})
        if request.url.path.endswith('/favorite/folder/list'):
            return httpx.Response(200, json={'result': 1})
        if request.url.path == '/rest/app/login/logout':
            return httpx.Response(200, json={'result': 0})
        raise AssertionError(request.url)

    acer = make_acer(handler, cookie_dir=str(tmp_path))
    try:
        assert acer.login('u', 'p', mode='app') is True
        assert acer.logout() is True
        assert '/rest/app/login/logout' in calls
        assert acer.is_logined is False and acer.login_mode == 'visitor'
        assert acer.tokens == {} and acer.data == {}
    finally:
        acer.close()
