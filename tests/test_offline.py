# coding=utf-8
"""Offline unit tests: no network access (httpx.MockTransport / monkeypatch)."""

from __future__ import annotations

import asyncio
import json
import logging
from contextlib import contextmanager
from types import SimpleNamespace

import httpx
import pytest
from bs4 import BeautifulSoup as Bs

from acfunsdk.base import Acer
from acfunsdk.exceptions import TingBuDong
from acfunsdk.page import AcFun
from acfunsdk.page.album import AcAlbum
from acfunsdk.page.article import AcArticle, AcWen
from acfunsdk.page.bangumi import AcBangumi, AcBangumiList
from acfunsdk.page.channel import AcChannel
from acfunsdk.page.comment import AcComment, Comment
from acfunsdk.page.doodle import AcDoodle
from acfunsdk.page.extra import AcLab, AcReport
from acfunsdk.page.index import AcIndex, AcPagelet
from acfunsdk.page.live import AcLive, AcLiveUp
from acfunsdk.page.member import AcUp
from acfunsdk.page.message import Message, MyMessage, ReplyMsg
from acfunsdk.page.moment import AcMoment, MyMoment
from acfunsdk.page.search import AcSearch
from acfunsdk.page.utils import AcDetail
from acfunsdk.page.video import AcVideo


@contextmanager
def mock_client(handler):
    client = httpx.Client(transport=httpx.MockTransport(handler))
    try:
        yield client
    finally:
        client.close()


def make_acfun(acer):
    acfun = AcFun.__new__(AcFun)
    acfun.acer = acer
    acfun._nav_data = {}
    acfun._cdn_domain = ""
    return acfun


class _NoNetworkClient:
    def get(self, *args, **kwargs):
        raise AssertionError("should not request network")

    def post(self, *args, **kwargs):
        raise AssertionError("should not request network")

    def request(self, *args, **kwargs):
        raise AssertionError("should not request network")


class _FakeAcer(SimpleNamespace):
    """Fake acer whose _request delegates to the fake client (mirrors Acer._request)."""

    def _request(self, method, url, **kwargs):
        client = self.client
        if client is None:
            raise AssertionError("should not request network")
        return client.request(method, url, **kwargs)


@pytest.mark.parametrize(
    "url, expected_type, expected_id",
    [
        ("https://m.acfun.cn/v/?ac=37086357", "AcVideo", 37086357),
        ("https://www.acfun.cn/v/ac4741185_2", "AcVideo", 4741185),
        ("https://www.acfun.cn/v/ac4741185?p=2", "AcVideo", 4741185),
        ("https://www.acfun.cn/v/ac4741185#ncid=1", "AcVideo", 4741185),
        ("https://www.acfun.cn/bangumi/aa6147910_36188_123", "AcBangumi", 6147910),
    ],
)
def test_acfun_get_routing(monkeypatch, url, expected_type, expected_id):
    monkeypatch.setattr(AcDetail, "loading", lambda self: None)
    acer = _FakeAcer(client=None)
    acfun = make_acfun(acer)
    obj = acfun.get(url)
    assert obj is not None
    assert type(obj).__name__ == expected_type
    assert obj.resource_id == expected_id


def test_acfun_resource_no_nameerror(monkeypatch):
    monkeypatch.setattr(AcDetail, "loading", lambda self: None)
    acer = _FakeAcer(client=None)
    acfun = make_acfun(acer)
    video = acfun.resource(2, 4741185)
    assert type(video).__name__ == "AcVideo"
    assert video.resource_id == 4741185
    article = acfun.resource(3, 37416587)
    assert type(article).__name__ == "AcArticle"
    assert article.resource_id == 37416587


def test_acfun_get_async_wraps_sync_get(monkeypatch):
    acer = _FakeAcer(client=None)
    acfun = make_acfun(acer)
    sentinel = object()
    monkeypatch.setattr(acfun, "get", lambda url, title=None: sentinel)
    assert asyncio.run(acfun.get_async("https://www.acfun.cn/v/ac4741185")) is sentinel


def test_acdetail_loading_parse_failure_raises_tingbudong():
    def handler(request):
        return httpx.Response(200, text="<html><body>no video info</body></html>")

    with mock_client(handler) as client:
        acer = _FakeAcer(client=client)
        with pytest.raises(TingBuDong):
            AcVideo(acer, 4741185)


def test_acvideo_parse_minimal_html():
    video_info = {
        "title": "测试视频",
        "user": {"id": 123, "name": "测试UP"},
        "videoList": [{"id": 1, "title": "P1"}],
    }
    html = f"<html><script>var videoInfo = {json.dumps(video_info, ensure_ascii=False)};</script></html>"

    def handler(request):
        return httpx.Response(200, text=html)

    with mock_client(handler) as client:
        acer = _FakeAcer(client=client)
        video = AcVideo(acer, 4741185)
    assert video.is_404 is False
    assert video.resource_id == 4741185
    assert video.title == "测试视频"
    assert video.up_uid == 123
    assert video.up_name == "测试UP"
    assert video.video_list == [{"id": 1, "title": "P1"}]


def test_acvideo_prefill_data_no_network():
    acer = _FakeAcer(client=_NoNetworkClient())
    data = {"title": "预填视频", "user": {"id": 1, "name": "UP"}}
    video = AcVideo(acer, 4741185, data)
    assert video.raw_data is data
    assert video.is_404 is False
    assert video.page_text is None
    assert video.page_obj is None
    assert video.pagelets == []
    assert video.title == "预填视频"
    assert video.up_uid == 1
    assert video.up_name == "UP"
    assert callable(video.up)


@pytest.mark.parametrize(
    "cls, rid, data, title",
    [
        (AcArticle, 37416587, {"title": "预填文章", "user": {"id": 2, "name": "作者"}}, "预填文章"),
        (AcAlbum, 6001205, {"albumInfo": {"title": "预填合辑", "authorId": 3, "authorName": "作者"}}, "预填合辑"),
        (AcBangumi, 6147910, {"data": {"bangumiTitle": "预填番剧"}, "list": {"items": []}}, "预填番剧"),
        (AcMoment, 2797962, {"replaceUbbText": "预填动态", "user": {"id": 4, "name": "作者"}}, "预填动态"),
    ],
)
def test_detail_subclasses_prefill_data_no_network(cls, rid, data, title):
    acer = _FakeAcer(client=_NoNetworkClient())
    obj = cls(acer, rid, data)
    assert obj.raw_data is data
    assert obj.is_404 is False
    assert obj.title == title


def test_acfun_factory_passes_data(monkeypatch):
    acer = _FakeAcer(client=_NoNetworkClient())
    acfun = make_acfun(acer)
    acer.acfun = acfun
    data = {"title": "工厂预填", "user": {"id": 1, "name": "u"}}
    video = acfun.AcVideo(4741185, data)
    assert video.raw_data is data
    article = acfun.AcArticle(37416587, {"title": "文章"})
    assert article.raw_data["title"] == "文章"
    album = acfun.AcAlbum(6001205, {"albumInfo": {"title": "合辑"}})
    assert album.title == "合辑"
    bangumi = acfun.AcBangumi(6147910, {"data": {"bangumiTitle": "番剧"}, "list": {"items": []}})
    assert bangumi.title == "番剧"
    moment = acfun.AcMoment(2797962, {"replaceUbbText": "动态"})
    assert moment.title == "动态"
    monkeypatch.setattr(AcFun, "AcUp", lambda self, uid: SimpleNamespace(is_404=False))
    live = acfun.AcLiveUp(123, {"title": "直播", "user": {"name": "主播"}})
    assert live.raw_data["title"] == "直播"


def test_acliveup_prefill_data_skips_loading():
    acfun = SimpleNamespace(AcUp=lambda uid: SimpleNamespace(is_404=False))
    acer = _FakeAcer(client=_NoNetworkClient(), acfun=acfun)
    data = {"title": "直播标题", "user": {"name": "主播"}}
    live = AcLiveUp(acer, 123, data)
    assert live.raw_data is data
    assert live.username == "主播"
    assert live.title == "直播标题"


def test_accomment_init():
    main = SimpleNamespace(referer="https://www.acfun.cn/v/ac4741185")
    acfun = SimpleNamespace(resource=lambda rtype, rid: main)
    acer = SimpleNamespace(acfun=acfun)
    comment = AcComment(acer, 2, 4741185)
    assert comment.sourceId == "4741185"
    assert comment.sourceType == 3
    assert comment.main is main
    assert comment.hot_comments == []
    assert comment.root_comments == []
    assert comment.sub_comments == {}
    assert comment.commentIds == []
    assert comment.commentsMap == {}
    assert "4741185" in repr(comment)


def test_acup_uid_and_referer():
    def handler(request):
        assert request.url.path.endswith("/rest/pc-direct/user/userInfo")
        assert request.url.params["userId"] == "123"
        return httpx.Response(200, json={"result": 0, "profile": {"userName": "测试UP", "headUrl": "https://example.com/a.png"}})

    with mock_client(handler) as client:
        acer = _FakeAcer(client=client)
        up = AcUp(acer, "123")
    assert up.uid == 123
    assert up.name == "测试UP"
    assert up.referer == "https://www.acfun.cn/u/123"


def test_acchannel_main_channel_name():
    state = {"channel": {"hotWordList": [], "blockList": []}}
    html = f"<html><script>window.__INITIAL_STATE__ = {json.dumps(state)};</script></html>"

    def handler(request):
        return httpx.Response(200, text=html)

    with mock_client(handler) as client:
        acer = _FakeAcer(client=client)
        channel = AcChannel(acer, 1)
    assert channel.is_404 is False
    assert channel.is_main is True
    assert channel.name == "动画"
    assert channel.nav_data["channelId"] == "1"


def test_acchannel_unknown_is_404_without_request():
    acer = _FakeAcer(client=_NoNetworkClient())
    channel = AcChannel(acer, 999999)
    assert channel.is_404 is True
    assert channel.name is None


@pytest.mark.parametrize("sortby, expected", [(0, "1"), (6, "1"), (3, "3")])
def test_acsearch_sortby_out_of_range_clamped(sortby, expected):
    captured = {}

    def handler(request):
        if request.url.path.endswith("/rest/pc-direct/homePage/searchDefault"):
            return httpx.Response(200, json={"result": 0, "searchKeywords": [{"keyword": "默认"}]})
        captured["params"] = dict(request.url.params)
        body = json.dumps({"html": ""}) + "/*<!-- fetch-stream -->*/"
        return httpx.Response(200, text=body)

    with mock_client(handler) as client:
        acer = _FakeAcer(client=client)
        search = AcSearch(acer, keyword="测试")
        result = search.page(num=1, sortby=sortby)
    assert result == []
    assert captured["params"]["sortType"] == expected


def test_acreport_submit_accepts_int_uid(monkeypatch):
    captured = {}

    class _Resp:
        def json(self):
            return {"result": 0}

    def fake_post(url, **kwargs):
        captured["url"] = url
        captured.update(kwargs)
        return _Resp()

    monkeypatch.setattr("acfunsdk.page.extra.httpx.post", fake_post)
    ok = AcReport.submit(
        url="https://www.acfun.cn/v/ac4741185",
        rtype=2,
        rid=4741185,
        uid=12345,
        crime=1,
        proof="proof-text",
        description="description-text",
    )
    assert ok is True
    assert captured["data"]["defendantUserId"] == "12345"
    assert captured["timeout"] == 10


def test_acreport_submit_rejects_non_numeric_uid():
    with pytest.raises(ValueError):
        AcReport.submit(
            url="https://www.acfun.cn/v/ac4741185",
            rtype=2,
            rid=4741185,
            uid="abc",
            crime=1,
            proof="proof-text",
            description="description-text",
        )


def test_message_user_passes_uid():
    calls = []

    class _AcFun:
        def AcUp(self, uid):
            calls.append(uid)
            return "up-sentinel"

    acer = SimpleNamespace(acfun=_AcFun())
    msg = Message(acer, uid=123, username="测试")
    assert msg.user() == "up-sentinel"
    assert calls == [123]


def test_replymsg_replay():
    sentinel = object()

    class _Comments:
        def find(self, ncid):
            assert ncid == "42"
            return sentinel

    class _Content:
        def comment(self):
            return _Comments()

    class _Acer:
        def get(self, url):
            assert url == "https://www.acfun.cn/v/ac4741185"
            return _Content()

    reply = ReplyMsg(_Acer(), content_url="https://www.acfun.cn/v/ac4741185", ncid="42", content="hi")
    assert reply.replay() is sentinel


def test_mymessage_reply_obj_true_uses_acer():
    acer = SimpleNamespace()
    mm = MyMessage(acer)
    raw = [{
        "content_url": "https://www.acfun.cn/v/ac4741185",
        "content_title": "标题",
        "replied": "回复",
        "uid": "1",
        "username": "用户",
        "ncid": "42",
        "content": "内容",
        "intro": "简介",
    }]
    mm._get_msg_api = lambda vid="", page=1: (raw, "1")
    result = mm.reply(obj=True)
    assert len(result) == 1
    assert isinstance(result[0], ReplyMsg)
    assert result[0].acer is acer
    assert result[0].content_title == "标题"


def test_class_level_defaults_not_shared(monkeypatch):
    acer = SimpleNamespace()
    monkeypatch.setattr(AcBangumiList, "loading", lambda self: None)
    b1, b2 = AcBangumiList(acer), AcBangumiList(acer)
    b1.menu_filter.append({"x": 1})
    assert b2.menu_filter == []

    w1, w2 = AcWen(acer), AcWen(acer)
    w1.article_data.append({"x": 1})
    assert w2.article_data == []

    monkeypatch.setattr(AcDoodle, "loading", lambda self: None)
    d1, d2 = AcDoodle(acer, "abc"), AcDoodle(acer, "abc")
    d1.doodle_video.append({"x": 1})
    d1.doodle_bg.append("bg")
    d1.doodle_image.append("img")
    d1.doodle_text.append("txt")
    d1.doodle_button.append("btn")
    assert d2.doodle_video == []
    assert d2.doodle_bg == []
    assert d2.doodle_image == []
    assert d2.doodle_text == []
    assert d2.doodle_button == []

    monkeypatch.setattr(AcLab, "loading", lambda self: None)
    l1, l2 = AcLab(acer), AcLab(acer)
    l1.subjects["a"] = "b"
    l1.history.append({"x": 1})
    assert l2.subjects == {}
    assert l2.history == []

    m1, m2 = MyMoment(acer), MyMoment(acer)
    m1.moment_data.append({"x": 1})
    assert m2.moment_data == []


def test_acdoodle_missing_schema_raises_tingbudong():
    def handler(request):
        return httpx.Response(200, text="<html><title>涂鸦</title></html>")

    with mock_client(handler) as client:
        acer = _FakeAcer(client=client)
        with pytest.raises(TingBuDong):
            AcDoodle(acer, "abc")


def test_acdoodle_invalid_schema_raises_tingbudong():
    html = "<html><title>涂鸦</title><script>__schema__ = '{bad json}';</script></html>"

    def handler(request):
        return httpx.Response(200, text=html)

    with mock_client(handler) as client:
        acer = _FakeAcer(client=client)
        with pytest.raises(TingBuDong):
            AcDoodle(acer, "abc")


def test_pagelet_to_dict_logs_warning(caplog):
    acer = SimpleNamespace(acfun=SimpleNamespace(), get=lambda *a, **k: None)
    raw = {
        "id": "pagelet_banner",
        "html": "<div class='wrong'></div>",
        "styles": [".page-top-banner .banner-pic {background-image: url('x');}"],
    }
    pagelet = AcPagelet(acer, raw)
    with caplog.at_level(logging.WARNING):
        assert pagelet.to_dict(obj=False) is None
    assert "pagelet_banner" in caplog.text


def test_acindex_get_pagelet_inner_skips_missing_footer():
    idx = AcIndex.__new__(AcIndex)
    idx.index_obj = Bs("<html><body></body></html>", "lxml")
    datas = idx._get_pagelet_inner()
    assert "footer" not in datas


def test_doodle_short_link_not_followed():
    video_info = {
        "title": "涂鸦视频",
        "user": {"id": 123, "name": "测试UP"},
        "videoList": [{"id": 1, "title": "P1"}],
        "staffContribute": False,
    }
    video_html = f"<html><script>var videoInfo = {json.dumps(video_info, ensure_ascii=False)};</script></html>"
    requested = []
    doodle_url = "https://hd.acfun.cn/doodle/abc.html?wLink=https%3A%2F%2Fwww.acfun.cn%2Fv%2Fac4741185"

    def handler(request):
        url = str(request.url)
        requested.append(url)
        if url == "https://hd.acfun.cn/s/xxx":
            return httpx.Response(302, headers={"Location": doodle_url})
        if url == "https://www.acfun.cn/v/ac4741185":
            return httpx.Response(200, text=video_html)
        raise AssertionError(f"unexpected request: {url}")

    client = httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=True, trust_env=False)
    try:
        acer = _FakeAcer(client=client)
        acfun = make_acfun(acer)
        video = acfun.get("https://hd.acfun.cn/s/xxx")
    finally:
        client.close()
    assert isinstance(video, AcVideo)
    assert video.resource_id == 4741185
    assert video.title == "涂鸦视频"
    assert "https://hd.acfun.cn/s/xxx" in requested
    assert "https://www.acfun.cn/v/ac4741185" in requested
    assert not any("/doodle/" in url for url in requested)


def test_request_retry_backoff(monkeypatch):
    calls = []

    def handler(request):
        calls.append(str(request.url))
        if len(calls) < 3:
            return httpx.Response(500, text="error")
        return httpx.Response(200, text="ok")

    sleeps = []
    monkeypatch.setattr("acfunsdk.base.time.sleep", lambda seconds: sleeps.append(seconds))
    client = httpx.Client(transport=httpx.MockTransport(handler), trust_env=False)
    try:
        acer = Acer._from_parts(client, config={"retries": 2})
        resp = acer._request("GET", "https://www.acfun.cn/test")
    finally:
        client.close()
    assert len(calls) == 3
    assert resp.status_code == 200
    assert sleeps == [0.5, 1.0]


def test_parse_page_text_invalid_json_raises_tingbudong():
    with pytest.raises(TingBuDong):
        AcDetail.parse_page_text("AcVideo", "<script>var videoInfo = {bad json};</script>")


def test_parse_page_text_bangumi_invalid_json_raises_tingbudong():
    text = "<script>bangumiData = {bad json}; bangumiList = {};</script>"
    with pytest.raises(TingBuDong):
        AcDetail.parse_page_text("AcBangumi", text)


def test_acfun_get_search_route(monkeypatch):
    monkeypatch.setattr(AcSearch, "_get_keywords", lambda self: None)
    acer = _FakeAcer(client=_NoNetworkClient())
    acfun = make_acfun(acer)
    s = acfun.get("https://www.acfun.cn/search?keyword=acfun&type=video")
    assert isinstance(s, AcSearch)
    assert s.keyword == "acfun"
    assert s.search_type == "video"
    s2 = acfun.get("https://www.acfun.cn/search?keyword=acfun&type=bad")
    assert s2.search_type == "complex"
    assert acfun.get("https://www.acfun.cn/search") is not None


def test_bangumi_and_album_count_overrides():
    acer = _FakeAcer(client=_NoNetworkClient())
    b = AcBangumi(acer, 6147910, {"data": {
        "bangumiTitle": "x", "playCount": 10, "bangumiLikeCount": 2,
        "stowCount": 3, "bananaCount": 4, "commentCount": 5}, "list": {"items": []}})
    assert b.view_count == 10 and b.like_count == 2 and b.stow_count == 3
    assert b.banana_count == 4 and b.comment_count == 5
    al = AcAlbum(acer, 6001205, {"albumInfo": {"title": "t", "viewsCount": 7, "stowCount": 8}})
    assert al.view_count == 7 and al.stow_count == 8


def test_acdetail_up_is_cached():
    acer = _FakeAcer(client=_NoNetworkClient())
    calls = []
    acer.acfun = SimpleNamespace(AcUp=lambda uid: (calls.append(uid) or SimpleNamespace(uid=uid)))
    v = AcVideo(acer, 4741185, {"title": "t", "user": {"id": 5, "name": "u"}})
    assert v.up() is v.up()
    assert calls == [5]


def test_comment_like_unlike_unknown_isliked_sends_request():
    calls = []
    acer = SimpleNamespace(is_logined=True, _request=lambda *a, **k: (calls.append(a) or SimpleNamespace(json=lambda: {"result": 0})))
    main = SimpleNamespace(referer="https://www.acfun.cn/v/ac1")
    c = Comment(acer, {"commentId": 1, "isLiked": None}, main)
    assert c.like() is True and len(calls) == 1
    assert c.unlike() is True and len(calls) == 2
    c2 = Comment(acer, {"commentId": 2, "isLiked": True}, main)
    assert c2.like() is True and len(calls) == 2
    assert c2.unlike() is True and len(calls) == 3
    c3 = Comment(acer, {"commentId": 3, "isLiked": False}, main)
    assert c3.unlike() is True and len(calls) == 3
    assert c3.like() is True and len(calls) == 4


def test_get_all_comments_max_pages():
    acer = SimpleNamespace(acfun=SimpleNamespace(resource=lambda rtype, rid: SimpleNamespace(referer="r")))
    c = AcComment(acer, 2, 4741185, main=SimpleNamespace(referer="r"))
    pages = []

    def fake_get_data(page=1, api_name="comment"):
        pages.append(page)
        return {"result": 0, "totalPage": 5, "curPage": page,
                "rootComments": [], "hotComments": [], "subCommentsMap": {}}

    c._get_data = fake_get_data
    c.get_all_comments(max_pages=2)
    assert pages == [1, 2]
    assert c.get_all_comments(limit=1) is None
    assert pages == [1, 2, 1]


def test_rate_sleep_respects_interval(monkeypatch):
    from acfunsdk.page.utils import rate_sleep
    slept = []
    monkeypatch.setattr("acfunsdk.page.utils.time.sleep", lambda s: slept.append(s))
    rate_sleep(SimpleNamespace(interval=0), 5)
    rate_sleep(SimpleNamespace(interval=0.01), 5)
    rate_sleep(SimpleNamespace(), 0.02)
    assert slept == [0.01, 0.02]


def test_parse_page_text_ssr_context_non_dict_raises_tingbudong():
    raw = {"ssrContext": {}, "video": None}
    html = f"<script>var videoInfo = {json.dumps(raw)};</script>"
    with pytest.raises(TingBuDong):
        AcDetail.parse_page_text("AcVideo", html)


def test_acup_report_passes_rtype_rid_uid(monkeypatch):
    calls = []

    def fake_submit(*args):
        calls.append(args)
        return True

    monkeypatch.setattr(AcReport, "submit", staticmethod(fake_submit))
    acer = _FakeAcer(client=_NoNetworkClient())
    acer.acfun = SimpleNamespace(AcReport=AcReport)
    up = AcUp.__new__(AcUp)
    up.acer = acer
    up.uid = 39088
    assert up.report("1", "proof-text", "description-text") is True
    args = calls[0]
    assert args[1] == AcUp.resource_type
    assert args[2] == 39088
    assert args[3] == 39088


def test_comment_report_passes_rtype_rid_uid(monkeypatch):
    calls = []

    def fake_submit(*args):
        calls.append(args)
        return True

    monkeypatch.setattr(AcReport, "submit", staticmethod(fake_submit))
    main = SimpleNamespace(referer="https://www.acfun.cn/v/ac4741185")
    acer = SimpleNamespace(acfun=SimpleNamespace(AcReport=AcReport))
    ac = AcComment(acer, 2, 4741185, main=main)
    comment = Comment(acer, {"commentId": 123, "sourceId": "4741185", "userId": 777, "floor": 1, "content": "hi"}, ac)
    assert comment.report("1", "proof-text", "description-text") is True
    args = calls[0]
    assert args[1] == 6
    assert args[2] == 123
    assert args[3] == 777


def test_resource_comment_raises_valueerror():
    acer = _FakeAcer(client=_NoNetworkClient())
    acfun = make_acfun(acer)
    with pytest.raises(ValueError):
        acfun.resource(6, 123)


def test_acliveup_prefill_without_title_falls_back():
    acfun = SimpleNamespace(AcUp=lambda uid: SimpleNamespace(is_404=False))
    acer = _FakeAcer(client=_NoNetworkClient(), acfun=acfun)
    live = AcLiveUp(acer, 123, {"user": {"name": "主播"}})
    assert live.title == "未开播"


def test_aclive_list_obj_true_uses_prefilled_title_without_acup_request():
    calls = []

    def handler(request):
        calls.append(str(request.url))
        return httpx.Response(200, json={"liveList": [
            {"authorId": 111, "title": "直播A", "user": {"name": "主播A"}},
            {"authorId": 222, "title": "直播B", "user": {"name": "主播B"}},
        ]})

    with mock_client(handler) as client:
        acer = _FakeAcer(client=client)
        lives = AcLive(acer).list(obj=True)
    assert [o.title for o in lives] == ["直播A", "直播B"]
    assert [o.username for o in lives] == ["主播A", "主播B"]
    assert len(calls) == 1


def test_acliveup_acup_is_lazy():
    acfun = SimpleNamespace(AcUp=lambda uid: SimpleNamespace(is_404=True))
    acer = _FakeAcer(client=_NoNetworkClient(), acfun=acfun)
    live = AcLiveUp(acer, 123, {"title": "x"})
    assert live.is_404 is False
    assert live.AcUp.is_404 is True
    assert live.is_404 is True
    assert live.up() is live.AcUp


def test_acup_with_up_data_skips_request():
    acer = _FakeAcer(client=_NoNetworkClient())
    up = AcUp(acer, 123, up_data={"userName": "测试UP", "headUrl": "https://example.com/a.png"})
    assert up.name == "测试UP"
    assert up.avatar == "https://example.com/a.png"
    assert up.is_404 is False


def test_video_comment_reuses_self_as_main():
    acer = _FakeAcer(client=_NoNetworkClient())
    acfun = make_acfun(acer)
    acer.acfun = acfun
    video = AcVideo(acer, 4741185, {"title": "预填视频", "user": {"id": 1, "name": "UP"}})
    comment = video.comment()
    assert isinstance(comment, AcComment)
    assert comment.main is video
    assert comment.referer == "https://www.acfun.cn/v/ac4741185"


def test_acvideo_prefill_video_loads_page_on_demand():
    video_info = {
        "title": "加载后视频",
        "user": {"id": 1, "name": "UP"},
        "videoList": [{"id": 11, "title": "P1"}],
        "staffContribute": False,
    }
    html = f"<html><script>var videoInfo = {json.dumps(video_info, ensure_ascii=False)};</script></html>"

    def handler(request):
        if "ksPlayJson" in str(request.url):
            return httpx.Response(200, json={"result": 0, "playInfo": {}})
        return httpx.Response(200, text=html)

    with mock_client(handler) as client:
        acer = _FakeAcer(client=client)
        video = AcVideo(acer, 4741185, {"title": "预填"})
        part = video.video(0)
    assert part.vid == 11


def test_acarticle_prefill_recommends_loads_page_on_demand():
    article_info = {"contentTitle": "预填文章", "user": {"id": 1, "name": "UP"}}
    html = (
        "<html><body><div id=\"main\"><section class=\"area\"><div class=\"content\"><div class=\"fr\">"
        "<div class=\"contribution weblog-item\"><div class=\"contb-title\"><a href=\"/a/ac12345\">标题</a></div>"
        "<div class=\"contb-count\"><span class=\"view-count\"><span class=\"count\">10</span></span>"
        "<span class=\"comm-count\"><span class=\"count\">2</span></span></div></div>"
        "</div></div></section></div>"
        f"<script>var articleInfo = {json.dumps(article_info, ensure_ascii=False)};</script></body></html>"
    )

    def handler(request):
        return httpx.Response(200, text=html)

    with mock_client(handler) as client:
        acer = _FakeAcer(client=client)
        article = AcArticle(acer, 37416587, {"title": "预填"})
        recs = article.recommends()
    assert isinstance(recs, list)
    assert recs and recs[0]["title"] == "标题"
    assert recs[0]["shareUrl"].endswith("12345")
