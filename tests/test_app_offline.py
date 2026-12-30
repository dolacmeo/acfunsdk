# coding=utf-8
"""Offline tests for the AcFun App read-only client."""
from __future__ import annotations

from urllib.parse import parse_qs

import httpx
import pytest

from acfunsdk import Acer
from acfunsdk.app import AcApp
from acfunsdk.exceptions import AcExploded, NotInCar, WabbyWabbo


def make_acer(handler=None, **config):
    calls = []

    def default_handler(request):
        calls.append(request)
        return httpx.Response(200, json={'result': 0, 'ok': True})

    client = httpx.Client(transport=httpx.MockTransport(handler or default_handler), trust_env=False)
    acer = Acer._from_parts(client, did='did-test', config=config)
    return acer, calls


def form_body(request):
    return {k: v[-1] for k, v in parse_qs(request.content.decode('utf-8')).items()}


def test_app_entry_and_common_headers():
    acer, calls = make_acer()
    try:
        assert isinstance(acer.app, AcApp)
        assert acer.app.base_url == 'https://api-new.app.acfun.cn'
        payload = acer.app.nav_bar()
        assert payload == {'result': 0, 'ok': True}
        req = calls[0]
        assert req.method == 'GET'
        assert str(req.url).startswith('https://api-new.app.acfun.cn/rest/app/configuration/navigationBar?')
        assert req.url.params['product'] == 'ACFUN_APP'
        assert req.url.params['app_version'] == '7.11.0.1334'
        assert req.url.params['sys_name'] == 'android'
        assert req.headers['User-Agent'].startswith('acvideo core/7.11.0.1334(')
        assert req.headers['udid'] == 'did-test'
        assert req.headers['appVersion'] == '7.11.0.1334'
        assert req.headers['acPlatform'] == 'ANDROID_PHONE'
        assert 'access_token' not in req.headers
    finally:
        acer.close()


def test_app_p0_get_and_form_requests():
    acer, calls = make_acer()
    try:
        acer.app.search_recommend()
        acer.app.selection(mkey='mk')
        acer.app.selection_feed(pcursor='p1', count=5, ext_params='ext')
        acer.app.discovery_tags(pcursor='', resource_count_per_tag=4)
        acer.app.douga_info(4741185, video_id=6430725)
        acer.app.search_video('猫', request_id='rid', sort_type=2, pcursor='p2')
        acer.app.new_danmaku_list(6430725, count=20, asc=True)
    finally:
        acer.close()

    assert calls[0].method == 'GET'
    assert calls[0].url.path == '/rest/app/search/recommend'
    assert calls[1].url.params['mkey'] == 'mk'
    assert calls[2].method == 'POST'
    assert calls[2].url.path == '/rest/app/selection/feed'
    assert calls[2].headers['Content-Type'].startswith('application/x-www-form-urlencoded')
    body = form_body(calls[2])
    assert body['pcursor'] == 'p1'
    assert body['count'] == '5'
    assert body['extParams'] == 'ext'
    assert 'mkey' not in body
    body = form_body(calls[3])
    assert body['resourceCountPerTag'] == '4'
    assert calls[4].url.path == '/rest/app/douga/info'
    assert calls[4].url.params['dougaId'] == '4741185'
    assert calls[4].url.params['videoId'] == '6430725'
    assert 'mkey' not in calls[4].url.params
    assert calls[5].url.params['keyword'] == '猫'
    assert calls[5].url.params['requestId'] == 'rid'
    assert calls[5].url.params['pCursor'] == 'p2'
    assert calls[5].url.params['sortType'] == '2'
    assert 'channelId' not in calls[5].url.params
    body = form_body(calls[6])
    assert body['resourceId'] == '6430725'
    assert body['resourceType'] == '9'
    assert body['enableAdvanced'] == 'true'
    assert body['asc'] == 'true'
    assert body['sortType'] == '1'


def test_app_p1_requests():
    acer, calls = make_acer()
    try:
        acer.app.channel_all()
        acer.app.channel_second_level(1)
        acer.app.channel_resources(1, sort_field='new', pcursor='')
        acer.app.play_m3u8_v2(6430725, 4741185, 2)
        acer.app.play_mp4(6430725, 4741185, 2)
        acer.app.new_bangumi_index(entries=[1, 2], page_size=10, page_no=2)
        acer.app.new_bangumi_list(page_no=2, page_size=10, week_day=3)
        acer.app.rank_young_star('WEEK')
        acer.app.live_info(123)
        acer.app.live_channel(count=5, pcursor='', filters='hot')
        acer.app.tag_resources(9, pcursor='p', sort='new')
        acer.app.article_info('ac37416587')
        acer.app.user_info(42)
    finally:
        acer.close()

    assert calls[0].method == 'POST' and calls[0].url.path == '/rest/app/channel/allChannels'
    assert form_body(calls[1])['channelId'] == '1'
    assert calls[2].url.path == '/rest/app/channel/secondLevel/resourceList'
    assert calls[3].url.path == '/rest/app/play/playInfo/m3u8V2'
    assert calls[3].url.params['videoId'] == '6430725'
    assert calls[4].url.params['resourceId'] == '4741185'
    assert calls[5].url.params.get_list('entries') == ['1', '2']
    assert form_body(calls[6])['weekDay'] == '3'
    assert calls[7].url.path == '/rest/app/rank/youngStar'
    assert form_body(calls[7])['rankPeriod'] == 'WEEK'
    assert calls[8].method == 'POST' and calls[8].url.params['authorId'] == '123'
    assert calls[9].url.path == '/rest/app/live/channel'
    assert calls[9].url.params['filters'] == 'hot'
    assert calls[10].url.params['tagId'] == '9'
    assert calls[11].url.params['articleId'] == '37416587'
    assert calls[12].url.params['userId'] == '42'


def test_app_logged_in_headers():
    acer, calls = make_acer()
    acer.is_logined = True
    acer.data = {'userId': 42, 'userName': 'u'}
    acer.tokens = {'api_at': 'at-token'}
    try:
        acer.app.nav_bar()
    finally:
        acer.close()
    assert calls[0].headers['uid'] == '42'
    assert calls[0].headers['access_token'] == 'at-token'


def test_app_error_handling():
    def handler(request):
        if request.url.path.endswith('/douga/info'):
            return httpx.Response(200, json={'result': 105001, 'error_msg': 'bad'})
        if request.url.path.endswith('/search/recommend'):
            return httpx.Response(200, text='not-json')
        return httpx.Response(502, text='bad gateway')

    acer, _ = make_acer(handler)
    try:
        with pytest.raises(WabbyWabbo, match='105001'):
            acer.app.douga_info(1)
        with pytest.raises(WabbyWabbo, match='不是 JSON'):
            acer.app.search_recommend()
        with pytest.raises(AcExploded):
            acer.app.nav_bar()
    finally:
        acer.close()


def test_app_raw_helper_validates_path():
    acer, calls = make_acer()
    try:
        acer.app.raw('GET', '/rest/app/custom', params={'a': 1})
        assert calls[0].url.path == '/rest/app/custom'
        assert calls[0].url.params['a'] == '1'
        with pytest.raises(ValueError):
            acer.app.raw('GET', 'rest/app/custom')
    finally:
        acer.close()


def test_app_video_prefilled_does_not_reload_web_page():
    paths = []

    def handler(request):
        paths.append(request.url.path)
        if request.url.path == '/rest/app/douga/info':
            return httpx.Response(200, json={
                'result': 0, 'dougaId': 4741185, 'title': 'App Video',
                'coverUrl': 'https://example.invalid/c.jpg', 'viewCount': 3,
                'videoList': [{'id': '6430725', 'title': 'P1'}],
                'user': {'id': '13215999', 'name': 'UP'},
            })
        raise AssertionError(f'unexpected request: {request.url}')

    acer, calls = make_acer(handler)
    try:
        v = acer.app.video(4741185)
        v.get_video = lambda vid, title, referer: {'vid': vid}
        item = v.video(0)
        assert item == {'vid': '6430725'}
        assert v.is_404 is False
        assert v.title == 'App Video' and paths == ['/rest/app/douga/info']
    finally:
        acer.close()


def test_app_module_export():
    import acfunsdk.app as app_module
    assert app_module.AcApp is AcApp
    assert app_module.APP_VERSION == '7.11.0.1334'

def test_async_app_uses_sync_transport_and_refreshes_state():
    import asyncio
    from acfunsdk import AsyncAcer

    def handler(request):
        if request.url.path == '/app/':
            return httpx.Response(200, text='<html>', headers={'set-cookie': '_did=test-did; Path=/'})
        if request.url.path == '/rest/app/visitor/login':
            return httpx.Response(200, json={'result': 0, 'userId': '9', 'acSecurity': 's', 'acfun.api.visitor_st': 'v'})
        if request.url.path == '/rest/app/configuration/navigationBar':
            return httpx.Response(200, json={'result': 0, 'tabs': []})
        raise AssertionError(request.url)

    async def run():
        acer = AsyncAcer(transport=httpx.MockTransport(handler), trust_env=False)
        try:
            await acer._ensure_init()
            app = acer.app
            assert app.acer.did == 'test-did'
            assert app.acer.tokens['userId'] == '9'
            assert isinstance(app.acer.client._transport, httpx.MockTransport)
            assert app.nav_bar()['result'] == 0
        finally:
            await acer.close()

    asyncio.run(run())

def test_app_remaining_account_queries():
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(200, json={'result': 0})

    acer, _ = make_acer(handler)
    acer.is_logined = True
    acer.data = {'userId': 42, 'userName': 'u'}
    acer.tokens = {'access_token': 'tok'}
    try:
        acer.app.relation_groups()
        acer.app.relation_follows(to_user_id=7, action=1)
        acer.app.relation_is_following([7, 8])
        acer.app.relation_followings_with_groups()
        acer.app.relation_specify_group(7)
        acer.app.fansclub_medal_list(7)
        acer.app.fansclub_medal_detail(7)
        acer.app.fansclub_medal_extra_info(7)
        acer.app.fansclub_user_info(7)
        acer.app.fansclub_live_medal_info(7)
        acer.app.favorite_folders()
        acer.app.favorite_folder_info('f1')
        acer.app.favorite_douga_list(cursor='c', count=5)
        acer.app.favorite_article_list(cursor='c', count=5)
        acer.app.favorite_album_list(cursor='c', count=5)
        acer.app.favorite_bangumi_list(cursor='c', count=5)
        acer.app.favorite_is_favorite('1,2', 2)
        acer.app.arubamu_get_by_id(6001205)
        acer.app.arubamu_content_list(6001205, page=2, size=5)
        acer.app.arubamu_my_list(page=1, size=5)
        acer.app.manage_video_list('4741185')
        acer.app.manage_douga_list()
    finally:
        acer.close()

    by_path = {req.url.path: req for req in calls}
    assert by_path['/rest/app/relation/getFollows'].url.params['toUserId'] == '7'
    assert by_path['/rest/app/relation/isFollowing'].url.params['toUserIds'] == '7,8'
    assert by_path['/rest/app/fansClub/fans/medal/list'].method == 'POST'
    assert form_body(by_path['/rest/app/fansClub/fans/medal/list'])['uperId'] == '7'
    assert by_path['/rest/app/favorite/folder/list'].method == 'POST'
    assert form_body(by_path['/rest/app/favorite/folder/list']) == {}
    assert form_body(by_path['/rest/app/favorite/dougaList'])['count'] == '5'
    assert form_body(by_path['/rest/app/favorite/isFavorite'])['resourceIds'] == '1,2'
    assert by_path['/rest/app/arubamu/getById'].url.params['arubamuId'] == '6001205'
    assert by_path['/rest/app/arubamu/content/list'].url.params['page'] == '2'
    assert by_path['/rest/app/manage/getDougaList'].method == 'POST'

def test_app_danmaku_adapter_paginates():
    from acfunsdk.page.danmaku import AcDanmaku, Danmaku

    pages = []

    def handler(request):
        pages.append(form_body(request))
        if len(pages) == 1:
            return httpx.Response(200, json={'result': 0, 'pcursor': 'p2', 'totalCount': 3, 'danmakus': [
                {'danmakuId': 1, 'body': 'a', 'position': 10, 'userId': 9},
                {'danmakuId': 2, 'body': 'b', 'position': 20, 'userId': 9},
            ]})
        return httpx.Response(200, json={'result': 0, 'pcursor': '', 'totalCount': 3, 'danmakus': [
            {'danmakuId': 3, 'body': 'c', 'position': 30, 'userId': 9},
        ]})

    acer, _ = make_acer(handler)
    try:
        obj = acer.app.danmaku(6430725)
        assert isinstance(obj, AcDanmaku)
        assert len(obj.danmaku_data) == 3
        items = obj.list()
        assert isinstance(items[0], Danmaku)
        assert [x.body for x in items] == ['a', 'b', 'c']
        assert pages[0]['resourceId'] == '6430725' and pages[0]['resourceType'] == '9'
        assert pages[1]['pcursor'] == 'p2'
    finally:
        acer.close()

def test_app_login_queries_and_list_encoding():
    def handler(request):
        calls.append(request)
        return httpx.Response(200, json={'result': 0, 'ok': True})

    calls = []
    acer, _ = make_acer(handler)
    acer.is_logined = True
    acer.data = {'userId': 42, 'userName': 'u'}
    acer.tokens = {'access_token': 'tok'}
    try:
        anon, _ = make_acer()
        try:
            with pytest.raises(NotInCar):
                anon.app.message_load()
        finally:
            anon.close()
        assert acer.app.personal_info()['result'] == 0
        assert acer.app.message_load(type=2, pcursor='p')['result'] == 0
        assert acer.app.message_clear()['result'] == 0
        assert acer.app.message_config(mkey='mk')['result'] == 0
        assert acer.app.clock()['result'] == 0
        assert acer.app.history_list(pcursor='p', resource_types=[1, 2])['result'] == 0
        assert acer.app.later_list(pcursor='p', count=5)['result'] == 0
        assert acer.app.task_panel()['result'] == 0
        assert acer.app.task_completion()['result'] == 0
        assert acer.app.tag_stow_list(pcursor='p', count=5)['result'] == 0
        assert acer.app.wallet_balance()['result'] == 0
        assert acer.app.wallet_coupons()['result'] == 0
        assert acer.app.wallet_coupon_records(status=1, pcursor='p')['result'] == 0
        assert acer.app.wallet_pay_records(type=1, pcursor='p')['result'] == 0
        assert acer.app.wallet_deposit_products()['result'] == 0
        assert acer.app.wallet_deposit_gifts()['result'] == 0
        assert acer.app.wallet_reward_card_info(4741185, position='p')['result'] == 0
        assert acer.app.favorite_bangumi_feed(pcursor='p', count=5)['result'] == 0
        assert acer.app.follow_feed(pcursor='p', count=5, resource_types=[2, 3], follow_types=[1])['result'] == 0
        assert acer.app.follow_douga_feed(pcursor='p', count=5)['result'] == 0
    finally:
        acer.close()

    by_path = {req.url.path: req for req in calls}
    assert by_path['/rest/app/user/personalInfo'].method == 'GET'
    req = by_path['/rest/app/notify/load']
    assert req.url.params['type'] == '2' and req.url.params['pCursor'] == 'p'
    assert by_path['/rest/app/notify/getMessageConfig'].url.params['mkey'] == 'mk'
    hist = by_path['/rest/app/browse/history/list']
    assert hist.method == 'POST'
    assert parse_qs(hist.content.decode('utf-8'))['resourceTypes'] == ['1', '2']
    later = by_path['/rest/app/waitingList']
    assert later.method == 'POST' and later.url.params['count'] == '5'
    assert by_path['/rest/app/pay/wallet/balance'].method == 'POST'
    assert by_path['/rest/app/pay/coupon/userCoupons'].method == 'GET'
    assert by_path['/rest/app/pay/reward/resource/cardInfo'].method == 'POST'
    follow = by_path['/rest/app/feed/followFeedV2']
    assert follow.url.params.get_list('resourceTypes') == ['2', '3']
    assert follow.url.params.get_list('followTypes') == ['1']


def test_app_video_adapter_and_article_id():
    from acfunsdk.page.video import AcVideo

    def handler(request):
        calls.append(request)
        if request.url.path == '/rest/app/douga/info':
            return httpx.Response(200, json={
                'result': 0,
                'title': 'App Video',
                'coverUrl': 'https://example.invalid/cover.jpg',
                'viewCount': 12,
                'videoList': [{'id': '6430725', 'title': 'Part1'}],
                'user': {'id': '13215999', 'name': 'UP'},
            })
        if request.url.path == '/rest/app/article/info':
            return httpx.Response(200, json={'result': 0, 'title': 'Article', 'articleId': 37416587})
        raise AssertionError(request.url)

    acer, calls = make_acer(handler)
    try:
        video = acer.app.video(4741185)
        assert isinstance(video, AcVideo)
        assert video.title == 'App Video'
        assert video.cover == 'https://example.invalid/cover.jpg'
        assert video.view_count == 12
        assert video.video_list[0]['id'] == '6430725'
        assert video.up_uid == '13215999' and video.up_name == 'UP'
        assert len(calls) == 1
        assert acer.app.article_info('ac37416587')['result'] == 0
        assert calls[-1].url.params['articleId'] == '37416587'
    finally:
        acer.close()
