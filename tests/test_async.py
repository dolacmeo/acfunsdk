# coding=utf-8
"""Offline async tests: no network access (httpx.MockTransport)."""

from __future__ import annotations

import asyncio
import json
import time
from types import SimpleNamespace

import httpx

from acfunsdk import Acer, AsyncAcer
from acfunsdk.page.comment import AcComment
from acfunsdk.page.danmaku import AcDanmaku
from acfunsdk.page.video import AcVideo


VIDEO_INFO = {
    "title": "测试视频",
    "user": {"id": 123, "name": "测试UP"},
    "videoList": [{"id": 1, "title": "P1"}],
    "staffContribute": False,
}
VIDEO_HTML = f"<html><script>var videoInfo = {json.dumps(VIDEO_INFO, ensure_ascii=False)};</script></html>"


def make_sync_acer(handler):
    client = httpx.Client(transport=httpx.MockTransport(handler), trust_env=False)
    return Acer._from_parts(client, config={})


def make_handler():
    def handler(request):
        path = request.url.path
        if path == "/app/":
            return httpx.Response(200, text="<html></html>", headers={"set-cookie": "_did=web_test; Path=/"})
        if path.endswith("/rest/app/visitor/login"):
            return httpx.Response(200, json={
                "result": 0,
                "userId": "123",
                "acSecurity": "sec",
                "acfun.api.visitor_st": "st",
            })
        if path.startswith("/v/ac"):
            return httpx.Response(200, text=VIDEO_HTML)
        if path.endswith("/rest/pc-direct/comment/list"):
            return httpx.Response(200, json={
                "result": 0,
                "hotComments": [],
                "rootComments": [],
                "subCommentsMap": {},
                "totalPage": 1,
                "curPage": 1,
            })
        if path.endswith("/rest/pc-direct/new-danmaku/list"):
            return httpx.Response(200, json={
                "danmakus": [{"danmakuId": 1, "body": "弹幕", "position": 1000, "userId": 1}],
                "totalCount": 1,
            })
        raise AssertionError(f"unexpected request: {request.method} {request.url}")
    return handler


def test_get_async_does_not_block_event_loop():
    def handler(request):
        time.sleep(0.2)
        return httpx.Response(200, text=VIDEO_HTML)

    acer = make_sync_acer(handler)
    ticks = 0
    done = False

    async def ticker():
        nonlocal ticks
        while not done:
            await asyncio.sleep(0.01)
            ticks += 1

    async def runner():
        nonlocal done
        try:
            return await acer.get_async("https://www.acfun.cn/v/ac4741185")
        finally:
            done = True

    async def main():
        return await asyncio.gather(runner(), ticker())

    try:
        video, _ = asyncio.run(main())
    finally:
        acer.close()
    assert ticks >= 3
    assert isinstance(video, AcVideo)
    assert video.title == "测试视频"


def test_async_acer_get_video():
    handler = make_handler()
    sync_acer = make_sync_acer(handler)

    async def main():
        async with AsyncAcer(transport=httpx.MockTransport(handler), sync_acer=sync_acer, trust_env=False) as aa:
            video = await aa.get("https://www.acfun.cn/v/ac4741185")
            assert aa.did == "web_test"
            assert aa.tokens["userId"] == "123"
            assert aa.tokens["ssecurity"] == "sec"
            assert aa.tokens["visitor_st"] == "st"
            return video

    video = asyncio.run(main())
    assert isinstance(video, AcVideo)
    assert video.title == "测试视频"


def test_async_acer_video():
    handler = make_handler()
    sync_acer = make_sync_acer(handler)

    async def main():
        async with AsyncAcer(transport=httpx.MockTransport(handler), sync_acer=sync_acer, trust_env=False) as aa:
            return await aa.video(4741185)

    video = asyncio.run(main())
    assert isinstance(video, AcVideo)
    assert video.resource_id == 4741185
    assert video.title == "测试视频"


def test_async_acer_comment():
    handler = make_handler()
    sync_acer = make_sync_acer(handler)

    async def main():
        async with AsyncAcer(transport=httpx.MockTransport(handler), sync_acer=sync_acer, trust_env=False) as aa:
            comment = await aa.comment(2, 4741185)
            comment.get_all_comments()
            return comment

    comment = asyncio.run(main())
    assert isinstance(comment, AcComment)
    assert comment.sourceId == "4741185"
    assert comment.sourceType == 3
    assert isinstance(comment.main, AcVideo)
    assert comment.root_comments == []


def test_async_acer_danmaku():
    handler = make_handler()
    sync_acer = make_sync_acer(handler)
    parent = SimpleNamespace(resource_id=4741185, raw_data={})

    async def main():
        async with AsyncAcer(transport=httpx.MockTransport(handler), sync_acer=sync_acer, trust_env=False) as aa:
            return await aa.danmaku(123, parent)

    danmaku = asyncio.run(main())
    assert isinstance(danmaku, AcDanmaku)
    assert len(danmaku.danmaku_data) == 1
    assert danmaku.danmaku_data[0]["body"] == "弹幕"


def test_async_acer_close():
    async def main():
        aa = AsyncAcer(transport=httpx.MockTransport(make_handler()), trust_env=False)
        await aa.close()
        return aa.client.is_closed

    assert asyncio.run(main()) is True


def test_async_acer_get_sets_page_fields():
    handler = make_handler()
    sync_acer = make_sync_acer(handler)

    async def main():
        async with AsyncAcer(transport=httpx.MockTransport(handler), sync_acer=sync_acer, trust_env=False) as aa:
            return await aa.get("https://www.acfun.cn/v/ac4741185")

    video = asyncio.run(main())
    assert isinstance(video, AcVideo)
    assert video.page_obj is not None
    assert "videoInfo" in video.page_text
    assert isinstance(video.pagelets, list)


def test_async_acer_danmaku_paginates():
    pages = []

    def handler(request):
        path = request.url.path
        if path == "/app/":
            return httpx.Response(200, text="<html></html>", headers={"set-cookie": "_did=web_test; Path=/"})
        if path.endswith("/rest/app/visitor/login"):
            return httpx.Response(200, json={
                "result": 0,
                "userId": "123",
                "acSecurity": "sec",
                "acfun.api.visitor_st": "st",
            })
        if path.endswith("/rest/pc-direct/new-danmaku/list"):
            pcursor = request.url.params.get("pcursor")
            pages.append(pcursor)
            if pcursor == "1":
                return httpx.Response(200, json={
                    "danmakus": [
                        {"danmakuId": i, "body": f"dm{i}", "position": i * 100, "userId": 1}
                        for i in range(200)
                    ],
                    "totalCount": 201,
                })
            if pcursor == "2":
                return httpx.Response(200, json={
                    "danmakus": [{"danmakuId": 200, "body": "dm200", "position": 20000, "userId": 1}],
                    "totalCount": 201,
                })
            raise AssertionError(f"unexpected pcursor: {pcursor}")
        raise AssertionError(f"unexpected request: {request.method} {request.url}")

    sync_acer = make_sync_acer(handler)
    parent = SimpleNamespace(resource_id=4741185, raw_data={})

    async def main():
        async with AsyncAcer(transport=httpx.MockTransport(handler), sync_acer=sync_acer, trust_env=False) as aa:
            return await aa.danmaku(123, parent)

    danmaku = asyncio.run(main())
    assert isinstance(danmaku, AcDanmaku)
    assert len(danmaku.danmaku_data) == 201
    assert pages == ["1", "2"]


def test_async_acer_get_mobile_share_link():
    handler = make_handler()
    sync_calls = []

    def sync_handler(request):
        sync_calls.append(str(request.url))
        raise AssertionError(f"sync acer should not request: {request.url}")

    sync_client = httpx.Client(transport=httpx.MockTransport(sync_handler), trust_env=False)
    sync_acer = Acer._from_parts(sync_client, config={})
    requested = []

    def async_handler(request):
        requested.append(str(request.url))
        return handler(request)

    async def main():
        async with AsyncAcer(transport=httpx.MockTransport(async_handler), sync_acer=sync_acer, trust_env=False) as aa:
            return await aa.get("https://m.acfun.cn/v/?ac=4741185_2")

    video = asyncio.run(main())
    assert isinstance(video, AcVideo)
    assert video.resource_id == 4741185
    assert sync_calls == []
    assert any(url == "https://www.acfun.cn/v/ac4741185" for url in requested)
    assert not any("m.acfun.cn" in url for url in requested)
