# coding=utf-8
"""Regression tests for issues found during the 0.9.9 review."""
from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace

import httpx
import pytest

from acfunsdk import Acer, AsyncAcer
from acfunsdk.exceptions import AcExploded, NotInCar, WabbyWabbo
from acfunsdk.page import AcFun
from acfunsdk.page.album import AcAlbum
from acfunsdk.page.bangumi import AcBangumi
from acfunsdk.page.channel import AcChannel, BlockContent
from acfunsdk.page.comment import AcComment
from acfunsdk.page.danmaku import Danmaku
from acfunsdk.page.extra import AcHelp, AcReport
from acfunsdk.page.live import AcLiveUp
from acfunsdk.page.member import AcUp
from acfunsdk.page.message import MyMessage
from acfunsdk.page.utils import AcDetail, VideoItem
from acfunsdk.page.video import AcVideo


class _Resp:
    def __init__(self, data=None, status=200, text=''):
        self._data = data if data is not None else {}
        self.status_code = status
        self.text = text
        self.headers = {}
        self.cookies = {}

    def json(self):
        return self._data


def _make_client(handler=None, **kwargs):
    if handler is None:
        handler = lambda request: httpx.Response(200, json={'result': 0})
    return httpx.Client(transport=httpx.MockTransport(handler), trust_env=False, **kwargs)


def test_logout_preserves_client_config_and_resets_state():
    old_client = _make_client(timeout=httpx.Timeout(5.0), follow_redirects=False)
    acer = Acer._from_parts(old_client, config={})
    acer.is_logined = True
    acer.data = {'userId': 1}
    acer.tokens = {'api_st': 'st'}
    acer.message = object()
    assert acer.logout() is True
    try:
        assert old_client.is_closed is True
        assert acer.client is not old_client
        assert acer.client._trust_env is False
        assert acer.client.follow_redirects is False
        assert acer.client.timeout == httpx.Timeout(5.0)
        assert acer.is_logined is False
        assert acer.data == {} and acer.tokens == {}
        assert acer.message is None
        assert acer.acfun.acer is acer
    finally:
        acer.close()


def test_logout_resets_state_when_rebuild_fails(monkeypatch):
    old_client = _make_client()
    acer = Acer._from_parts(old_client, config={})
    acer.is_logined = True
    acer.data = {'userId': 1}
    acer.tokens = {'api_st': 'st'}
    acer.message = object()
    monkeypatch.setattr(acer, '_build_client', lambda: (_ for _ in ()).throw(RuntimeError('boom')))
    with pytest.raises(RuntimeError):
        acer.logout()
    assert old_client.is_closed is True
    assert acer.is_logined is False
    assert acer.data == {} and acer.tokens == {}
    assert acer.message is None
    assert acer.acfun.acer is acer


def _make_comment():
    main = SimpleNamespace(referer='https://www.acfun.cn/v/ac100')
    return AcComment(SimpleNamespace(interval=0), 2, 100, main=main)


def test_get_all_floors_max_pages_and_single_page():
    comment = _make_comment()
    pages = []

    def fake_get_data(page=1, api_name='comment'):
        pages.append(page)
        return {'result': 0, 'curPage': page, 'totalPage': 5,
                'commentIds': [page], 'commentsMap': {str(page): page}}

    comment._get_data = fake_get_data
    comment.get_all_floors(max_pages=1)
    assert pages == [1]
    assert comment.commentIds == [1]
    pages.clear()
    comment.get_all_floors(max_pages=2)
    assert pages == [1, 2]
    assert comment.commentIds == [1, 2]
    pages.clear()

    def one_page(page=1, api_name='comment'):
        pages.append(page)
        return {'result': 0, 'curPage': 1, 'totalPage': 1, 'commentIds': [1], 'commentsMap': {}}

    comment._get_data = one_page
    comment.get_all_floors()
    assert pages == [1]


def test_get_all_floors_first_page_error_raises():
    comment = _make_comment()
    comment._get_data = lambda page=1, api_name='comment': {'result': 5}
    with pytest.raises(WabbyWabbo):
        comment.get_all_floors()


def test_get_all_comments_progress_with_invalid_cur_page():
    comment = _make_comment()
    pages = []

    def fake_get_data(page=1, api_name='comment'):
        pages.append(page)
        return {'result': 0, 'totalPage': 3, 'curPage': 1, 'rootComments': [],
                'hotComments': [], 'subCommentsMap': {}}

    comment._get_data = fake_get_data
    comment.get_all_comments()
    assert pages == [1, 2, 3]


def test_favorite_requires_login():
    acer = SimpleNamespace(is_logined=False, acfun=None)
    video = AcVideo(acer, 100, {'title': 't', 'user': {'id': 1, 'name': 'u'}})
    with pytest.raises(NotInCar):
        video.favorite(True)


def test_up_follow_requires_login():
    acer = SimpleNamespace(is_logined=False)
    up = AcUp(acer, 100, up_data={'userName': 'u'})
    with pytest.raises(NotInCar):
        up.follow_add()
    with pytest.raises(NotInCar):
        up.follow_remove()


def test_parse_page_text_rejects_non_dict_json():
    with pytest.raises(WabbyWabbo):
        AcDetail.parse_page_text('AcVideo', '<script>var videoInfo = [];</script>')
    with pytest.raises(WabbyWabbo):
        AcDetail.parse_page_text('AcBangumi', '<script>bangumiData = []; bangumiList = {};</script>')


def test_bangumi_report_falls_back_to_zero_uid(monkeypatch):
    calls = []

    def fake_submit(*args):
        calls.append(args)
        return True

    monkeypatch.setattr(AcReport, 'submit', staticmethod(fake_submit))
    acer = SimpleNamespace(acfun=SimpleNamespace(AcReport=AcReport))
    bangumi = AcBangumi(acer, 100, {'data': {'bangumiTitle': 't'}, 'list': {'items': []}})
    assert bangumi.report('1', 'proof-text', 'description-text') is True
    assert calls[0][3] == 0


def test_block_content_media_types_and_empty_web_contents():
    acfun = SimpleNamespace(
        AcVideo=lambda x: ('video', x),
        AcArticle=lambda x: ('article', x),
        AcBangumi=lambda x: ('bangumi', x),
        AcUp=lambda x: ('up', x),
        AcImage=lambda *x: ('image',) + x,
    )
    acer = SimpleNamespace(acfun=acfun)
    data = {'webContents': [
        {'mediaType': 0, 'mediaId': 1},
        {'mediaType': 4, 'userId': 12},
        {'mediaType': 4, 'mediaId': 13},
        {'mediaType': 8, 'image': 'i', 'link': 'l', 'title': 't'},
    ]}
    assert BlockContent(acer, data).list() == [
        ('video', 1), ('up', 12), ('up', 13), ('image', 'i', 'l', 't')
    ]
    assert BlockContent(acer, {}).list() == []


def test_async_danmaku_lab_fallback():
    seen = []

    def handler(request):
        path = request.url.path
        host = request.url.host
        if path == '/app/':
            return httpx.Response(200, text='<html></html>', headers={'set-cookie': '_did=abc; Path=/'})
        if path.endswith('/rest/app/visitor/login'):
            return httpx.Response(200, json={'result': 0, 'userId': '9', 'acSecurity': 's',
                                             'acfun.api.visitor_st': 'v'})
        if path.endswith('/rest/pc-direct/new-danmaku/list'):
            seen.append(host)
            if host == 'lab.acfun.cn':
                return httpx.Response(200, json={'danmakus': [{'danmakuId': 1}], 'totalCount': 1})
            return httpx.Response(200, json={'result': 11})
        raise AssertionError(f'unexpected request: {request.method} {request.url}')

    async def main():
        async with AsyncAcer(transport=httpx.MockTransport(handler), trust_env=False) as aa:
            return await aa.danmaku(10, SimpleNamespace(resource_id=100, raw_data={}))

    danmaku = asyncio.run(main())
    assert len(danmaku.danmaku_data) == 1
    assert seen == ['www.acfun.cn', 'lab.acfun.cn']


def test_async_init_token_http_error():
    def handler(request):
        if request.url.path == '/app/':
            return httpx.Response(200, text='<html></html>')
        return httpx.Response(500, text='err')

    async def main():
        aa = AsyncAcer(transport=httpx.MockTransport(handler), trust_env=False)
        try:
            with pytest.raises(AcExploded):
                await aa._ensure_init()
        finally:
            await aa.close()

    asyncio.run(main())


def test_live_like_returns_false_when_retries_exhausted():
    acer = SimpleNamespace(interval=0, uid=1, did='d', tokens={'visitor_st': 'v'},
                           _request=lambda *a, **k: _Resp({'result': 0}))
    acer.update_token = lambda data: data
    up = AcLiveUp.__new__(AcLiveUp)
    up.acer = acer
    up.uid = 1
    up.live = SimpleNamespace(is_open=True, liveId=5)
    up.raw_data = {}
    assert up.like(1, max_retry=1) is False


def test_danmaku_report_type_for_bangumi():
    captured = {}

    def fake_request(method, url, **kwargs):
        captured.update(kwargs.get('params', {}))
        return _Resp({'result': 0})

    acer = SimpleNamespace(is_logined=True, _request=fake_request)
    parent = SimpleNamespace(_objname='AcBangumi', resource_id=100, raw_data={'channel': {'id': 1, 'name': 'c'}})
    dm = Danmaku(acer, 10, {'userId': 2, 'danmakuId': 3, 'body': 'hi', 'position': 0}, parent)
    assert dm.report() is True
    assert captured['type'] == 'bangumi'


def test_help_tab_without_category_returns_none():
    help_obj = AcHelp.__new__(AcHelp)
    help_obj.category = None
    assert help_obj.tab('1') is None


def test_channel_guards_after_404():
    channel = AcChannel(SimpleNamespace(), 999999)
    assert channel.is_404 is True
    assert channel.hot_words() is None
    assert channel.blocks() is None


def test_message_malformed_response_raises_wabbywabbo():
    acer = SimpleNamespace(_request=lambda *a, **k: _Resp(text='<html></html>'))
    with pytest.raises(WabbyWabbo):
        MyMessage(acer).reply()


def test_album_info_none_is_safe():
    album = AcAlbum(SimpleNamespace(), 100, {'albumInfo': None})
    assert album.info == {}
    assert album.title is None


def test_acfun_get_unchanged_for_known_routes(monkeypatch):
    monkeypatch.setattr(AcDetail, 'loading', lambda self: None)
    acer = SimpleNamespace(acfun=None)
    acfun = AcFun.__new__(AcFun)
    acfun.acer = acer
    acfun._nav_data = {}
    acfun._cdn_domain = []
    obj = acfun.get('https://www.acfun.cn/v/ac123_2?p=2')
    assert isinstance(obj, AcVideo) and obj.resource_id == 123


def test_message_notice_item_without_link():
    html = (
        '<div id="listview" totalcount="1">'
        '<div class="main-block-msg-item">'
        '<div>【公告】无链接公告</div><div>公告正文内容</div>'
        '<div class="msg-item-time">2026-12-30</div></div></div>'
    )
    text = json.dumps({'html': html}) + '/*<!-- fetch-stream -->*/'
    acer = SimpleNamespace(_request=lambda *a, **k: _Resp(text=text))
    data = MyMessage(acer).notice()
    assert len(data) == 1
    assert data[0]['content_title'] == '【公告】无链接公告'
    assert data[0]['content_url'] == ''
    assert data[0]['intro'] == '公告正文内容'


def test_message_notice_item_with_link():
    html = (
        '<div id="listview" totalcount="1">'
        '<div class="main-block-msg-item">'
        '<div>公告标题</div><div>内容 <a href="https://www.acfun.cn/a/ac1">查看</a></div>'
        '<div class="msg-item-time">2026-12-30</div></div></div>'
    )
    text = json.dumps({'html': html}) + '/*<!-- fetch-stream -->*/'
    acer = SimpleNamespace(_request=lambda *a, **k: _Resp(text=text))
    data = MyMessage(acer).notice()
    assert data[0]['content_url'] == 'https://www.acfun.cn/a/ac1'


def test_acfun_get_rank_without_trailing_slash(monkeypatch):
    class _FakeRank:
        def __init__(self, acer, cid=None, sub_cid=None, limit=50, date_range=None):
            self.kwargs = {'cid': cid, 'sub_cid': sub_cid, 'limit': limit, 'date_range': date_range}

    monkeypatch.setattr('acfunsdk.page.AcRank', _FakeRank)
    acfun = AcFun.__new__(AcFun)
    acfun.acer = SimpleNamespace()
    obj = acfun.get('https://www.acfun.cn/rank/list?pcid=-1&cid=-1&range=DAY')
    assert isinstance(obj, _FakeRank)
    assert obj.kwargs == {'cid': None, 'sub_cid': None, 'limit': 50, 'date_range': 'DAY'}
    obj2 = acfun.get('https://www.acfun.cn/rank/list/?pcid=1&cid=2&range=WEEK')
    assert obj2.kwargs == {'cid': 1, 'sub_cid': 2, 'limit': 50, 'date_range': 'WEEK'}


def test_open_with_default_player_command_and_fallback(monkeypatch):
    import acfunsdk.page.utils as utils_mod

    calls = []
    monkeypatch.setattr(utils_mod.sys, 'platform', 'win32')
    monkeypatch.setattr(utils_mod, '_windows_default_player_command',
                        lambda url: f'"C:\\fake\\player.exe" "{url}"')
    monkeypatch.setattr(utils_mod.subprocess, 'Popen', lambda cmd, *a, **k: calls.append(cmd) or 'proc')
    assert utils_mod.open_with_default_player('https://x/y.m3u8') == 'proc'
    assert calls == ['"C:\\fake\\player.exe" "https://x/y.m3u8"']
    started = []
    monkeypatch.setattr(utils_mod, '_windows_default_player_command', lambda url: None)
    monkeypatch.setattr(utils_mod.os, 'startfile', lambda url: started.append(url), raising=False)
    assert utils_mod.open_with_default_player('https://x/y.m3u8') is None
    assert started == ['https://x/y.m3u8']
    posix_calls = []
    monkeypatch.setattr(utils_mod.sys, 'platform', 'darwin')
    monkeypatch.setattr(utils_mod.subprocess, 'Popen', lambda cmds, *a, **k: posix_calls.append(cmds) or 'proc2')
    assert utils_mod.open_with_default_player('https://x/y.m3u8') == 'proc2'
    assert posix_calls == [['open', 'https://x/y.m3u8']]


def test_video_play_default_and_custom(monkeypatch, tmp_path):
    import acfunsdk.page.utils as utils_mod

    vi = VideoItem.__new__(VideoItem)
    vi.raw_data = {
        'transcodeInfos': [{'qualityType': '1080p'}],
        'ksPlayJsonHevc': json.dumps({'adaptationSet': [{'representation': [{'qualityType': '1080p', 'url': 'https://cdn/v.m3u8', 'backupUrl': []}]}]}),
        'ksPlayJson': json.dumps({'adaptationSet': [{'representation': [{'qualityType': '1080p', 'url': 'https://cdn/v2.m3u8', 'backupUrl': []}]}]}),
        'domainInfos': [],
    }
    vi.sub_title = 'P1'
    vi.parent = 'AcVideo([#1]T)'
    urls = []
    monkeypatch.setattr(utils_mod, 'open_with_default_player', lambda url: urls.append(url) or 'default-proc')
    assert vi.play() == 'default-proc'
    assert urls == ['https://cdn/v.m3u8']
    with pytest.raises(FileNotFoundError):
        vi.play(str(tmp_path / 'missing.exe'))
    with pytest.raises(ValueError):
        vi.play(quality=9)
    exe = tmp_path / 'PotPlayerMini64.exe'
    exe.write_bytes(b'')
    popens = []
    monkeypatch.setattr(utils_mod.subprocess, 'Popen', lambda cmds, **kw: popens.append(cmds) or 'popen')
    assert vi.play(str(exe), quality=0) == 'popen'
    assert popens[-1][0] == str(exe)
    assert popens[-1][1] == 'https://cdn/v.m3u8'
    assert '/title' in popens[-1]
    vlc = tmp_path / 'vlc.exe'
    vlc.write_bytes(b'')
    vi.play(str(vlc), quality=0, hevc=False)
    assert popens[-1][1] == 'https://cdn/v2.m3u8'
    assert '/title' not in popens[-1]
