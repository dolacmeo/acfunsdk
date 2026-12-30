# coding=utf-8
"""Offline API tests: exercise personal-centre modules with a fake acer."""
from __future__ import annotations

import json

import pytest

from acfunsdk.exceptions import WabbyWabbo
from acfunsdk.source import AcSource
from acfunsdk.page.acer import (
    BananaMall, MyAlbum, MyContribute, MyDanmaku, MyFansClub, MyFavourite, MyFollow,
)


class _Resp:
    def __init__(self, data=None, status=200, text=None):
        self._data = data if data is not None else {}
        self.status_code = status
        self.text = text if text is not None else json.dumps(self._data)

    def json(self):
        return self._data


class _FakeAcer:
    def __init__(self, data=None):
        self.data = data if data is not None else {}
        self.calls = []
        self.requests = []
        self.is_logined = True
        self.uid = 1
        self.did = 'did'
        self.tokens = {'api_st': 'st', 'api_at': 'at', 'visitor_st': 'vs'}
        self.interval = 0
        self.config = {}

    def _request(self, method, url, **kwargs):
        self.calls.append((method, url))
        self.requests.append((method, url, kwargs))
        return _Resp(self.data)

    def update_token(self, data):
        data['acfun.midground.api_st'] = 'st'
        return data


def _ok(**extra):
    data = {'result': 0}
    data.update(extra)
    return _FakeAcer(data)


def test_my_fansclub_methods():
    acer = _ok(medalList=[{'a': 1}])
    fc = MyFansClub(acer)
    assert fc.referer.endswith('/medallist')
    assert fc.medal_list() == [{'a': 1}]
    assert fc.medal_info(1)['result'] == 0
    assert fc.medal_wear(1, True)['result'] == 0
    assert fc.medal_wear(1, False)['result'] == 0
    bad = _FakeAcer({'result': 1})
    with pytest.raises(WabbyWabbo):
        MyFansClub(bad).medal_list()


def test_myfollow_methods():
    acer = _ok(groupList=[], friendList=[])
    f = MyFollow(acer)
    assert f.referer.endswith('/member/feeds/following')
    assert f.groups() == []
    assert f.group_add('g') is True
    assert f.group_rename(1, 'g') is True
    assert f.group_remove(1) is True
    assert f.add(2) is True
    assert f.add(2, True) is True
    assert f.add(2, False) is True
    assert f.remove(2) is True
    assert f.my_fans(1, 10) == []
    bad = _FakeAcer({'result': 1})
    assert MyFollow(bad).groups() is None
    assert MyFollow(bad).my_fans() is None


def test_myfavourite_methods():
    acer = _ok(dataList=[{'folderId': 7}], favoriteList=[])
    fav = MyFavourite(acer)
    assert fav.folders == [{'folderId': 7}]
    assert fav.default_fid == 7
    assert fav.referer.endswith('/member/favourite')
    assert fav.add(2, 1) is True
    assert fav.add(3, 1, 'fid') is True
    assert fav.cancel(2, 1) is True
    assert fav.cancel(3, 1, 'fid') is True
    assert fav.video_groups() == [{'folderId': 7}]
    assert fav.video_group_add('n') is True
    assert fav.video_group_rename(7, 'n') is True
    assert fav.video_group_remove(7) is True
    assert fav.video_list(7) == []
    assert fav.article_list() == []
    assert fav.bangumi_list() == []
    assert fav.album_list() == []
    bad = _FakeAcer({'result': 1})
    fav_bad = MyFavourite(bad)
    assert fav_bad.default_fid is None
    assert fav_bad.video_list(7) is None
    assert fav_bad.article_list() is None
    assert fav_bad.bangumi_list() is None
    assert fav_bad.album_list() is None


def test_myalbum_methods():
    acer = _ok(arubamuId=9)
    album = MyAlbum(acer)
    assert album.referer.endswith('/member/album')
    assert album.list()['result'] == 0
    assert album.add('t', 2, 'c', 'i', 1) == 9
    assert album.remove(9) is True
    assert album.update(9, 't', 2, 'c', 'i', 1) is True
    assert album.get_contents(9)['result'] == 0
    assert album.contents_add(9, 2, '1,2') is True
    assert album.contents_add(9, 2, ['1', '2']) is True
    assert album.contents_del(9, '1,2') is True
    assert album.contents_del(9, ['1', '2']) is True
    bad = _FakeAcer({'result': 1})
    with pytest.raises(WabbyWabbo):
        MyAlbum(bad).list()
    with pytest.raises(WabbyWabbo):
        MyAlbum(bad).add('t', 2, 'c', 'i', 1)
    with pytest.raises(WabbyWabbo):
        MyAlbum(bad).get_contents(1)


def test_mycontribute_methods():
    acer = _ok(feed=[])
    c = MyContribute(acer)
    assert c.referer == AcSource.routes['up_index']
    assert c.my_articles() == []
    assert c.my_videos() == []
    assert c.data_center(1)['result'] == 0
    assert c.data_center_detail('video', 1, 'viewCount')['result'] == 0
    assert c.data_center_detail('live', 1)['result'] == 0
    assert c.get_live_config()['result'] == 0
    assert c.post_article() is None and c.post_video() is None
    with pytest.raises(ValueError):
        c.data_center_detail('bad')
    with pytest.raises(ValueError):
        c.data_center_detail('video', sortby='bad')
    bad = _FakeAcer({'result': 1})
    assert MyContribute(bad).my_articles() is None
    assert MyContribute(bad).data_center() is None
    assert MyContribute(bad).data_center_detail('video') is None


def test_mydanmaku_methods():
    acer = _ok(data=[])
    d = MyDanmaku(acer)
    assert d.referer
    assert d.advance_config()['result'] == 0
    assert d.advance_setup(1) is True
    assert d.forbidden_words() == []
    assert d.forbidden_add('w') is True
    assert d.forbidden_del('w') is True
    assert d.advance_list()['result'] == 0
    assert d.danmaku_list()['result'] == 0
    assert d.danmaku_protect(1, 2, True)['result'] == 0
    assert d.danmaku_protect(1, 2, False)['result'] == 0
    assert d.danmaku_del(1)['result'] == 0
    bad = _FakeAcer({'result': 1})
    with pytest.raises(WabbyWabbo):
        MyDanmaku(bad).advance_config()
    with pytest.raises(WabbyWabbo):
        MyDanmaku(bad).forbidden_words()
    with pytest.raises(WabbyWabbo):
        MyDanmaku(bad).advance_list()
    with pytest.raises(WabbyWabbo):
        MyDanmaku(bad).danmaku_list()
    with pytest.raises(WabbyWabbo):
        MyDanmaku(bad).danmaku_protect(1, 2)
    with pytest.raises(WabbyWabbo):
        MyDanmaku(bad).danmaku_del(1)


def test_bananamall_methods():
    acer = _ok()
    b = BananaMall(acer)
    assert b.referer
    assert b.shop_list()['result'] == 0
    assert b.my_items()['result'] == 0
    assert b.set_item(1, True) is True
    assert b.set_item(1, False) is True
    with pytest.raises(PermissionError):
        b.my_orders()
    bad = _FakeAcer({'result': 1})
    with pytest.raises(WabbyWabbo):
        BananaMall(bad).shop_list()
    with pytest.raises(WabbyWabbo):
        BananaMall(bad).my_items()


def test_favorite_list_endpoints():
    acer = _ok(dataList=[{'folderId': 7}], favoriteList=[])
    fav = MyFavourite(acer)
    assert fav.article_list() == []
    assert fav.bangumi_list() == []
    assert fav.album_list() == []
    urls = [url for _, url in acer.calls]
    assert any(u.endswith('/rest/pc-direct/favorite/articleList') for u in urls)
    assert any(u.endswith('/rest/pc-direct/favorite/bangumiList') for u in urls)
    assert any(u.endswith('/rest/pc-direct/favorite/albumList') for u in urls)
    assert not any('/favorite/resource/' in u for u in urls)


def test_favourite_cancel_endpoints():
    acer = _ok(dataList=[{'folderId': 7}], favoriteList=[])
    fav = MyFavourite(acer)
    assert fav.cancel(2, 123, '9') is True
    assert fav.cancel(3, 'abc') is True
    assert fav.cancel(1, '6147910') is True
    assert fav.cancel(4, '6001205') is True
    reqs = acer.requests[-4:]
    _, url, kw = reqs[0]
    assert url.endswith('/rest/pc-direct/favorite/resource/remove')
    assert kw['data'] == {'resourceId': 123, 'resourceType': 9, 'delFolderIds': '9'}
    for (_, url, kw), rtype, rid in zip(reqs[1:], [3, 1, 4], ['abc', '6147910', '6001205'], strict=True):
        assert url.endswith('/rest/pc-direct/unFavorite')
        assert kw['data'] == {'resourceIds': rid, 'resourceType': rtype}


def test_mydanmaku_manage_headers_and_errmsg():
    acer = _ok(data=[])
    d = MyDanmaku(acer)
    assert d.advance_setup(1) is True
    assert d.forbidden_add('w') is True
    assert d.forbidden_del('w') is True
    assert d.danmaku_protect(1, 2, True)['result'] == 0
    assert d.danmaku_del(2)['result'] == 0
    manage = [(u, kw) for _, u, kw in acer.requests if 'member.acfun.cn' in u]
    assert len(manage) == 5
    for _url, kw in manage:
        assert kw['headers']['referer'] == 'https://member.acfun.cn/inter-active/danmaku-setting'
        assert kw['headers']['origin'] == 'https://member.acfun.cn'
    err_acer = _FakeAcer({'errMsg': {'result': 128014, 'error_msg': '无权限调整弹幕级别'}, 'isError': True})
    with pytest.raises(WabbyWabbo) as ei:
        MyDanmaku(err_acer).danmaku_protect(1, 2, True)
    assert '128014' in str(ei.value)
    with pytest.raises(WabbyWabbo) as ei2:
        MyDanmaku(err_acer).danmaku_del(2)
    assert '128014' in str(ei2.value)
