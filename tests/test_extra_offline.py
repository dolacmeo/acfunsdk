# coding=utf-8
"""Offline tests for page/extra.py (AcDownload, AcHelp, AcReport, AcLab, ...)."""
from __future__ import annotations

import httpx
import pytest

from acfunsdk import Acer
from acfunsdk.page import extra as extra_mod
from acfunsdk.page.extra import AcAcademy, AcDownload, AcHelp, AcImage, AcLab, AcLink, AcReport


APP_HTML = (
    "<html><div class='app-info'><div class='download'><a class='ios' href='https://ios'>iOS</a></div></div>"
    "<div class='zbbl-info'><div class='download'><a class='win' href='https://live-mate'>win</a></div></div>"
    "<div class='mbzs-info'><div class='download'><a class='win' href='https://vv'>win</a></div>"
    "<div class='dis'><a class='download-psd' href='https://psd'>psd</a></div></div></html>"
)
EMOT_HTML = (
    "<html><div class='emot-download'><span class='emot-name'>包</span>"
    "<a class='download-btn' href='//cdn/x.zip'></a>"
    "<div class='emot-detail-top'><img src='//cdn/a.png'></div></div></html>"
)
LAB_HTML = (
    "<html><div class='main'><div class='list'><a href='/x'>主题</a></div>"
    "<div class='his'><div><span class='his-date'>2024</span><span class='his-title'>t</span>"
    "<span class='his-des'>d</span></div></div></div>"
    "<div class='main'><script>window.dataMap = []</script><div class='sublist'></div></div></html>"
)


def make_acer(handler):
    client = httpx.Client(transport=httpx.MockTransport(handler), trust_env=False)
    return Acer._from_parts(client, config={})


def test_aclink_and_acimage(monkeypatch):
    acer = make_acer(lambda r: httpx.Response(200, text='<html></html>'))
    link = AcLink(acer, 'https://www.acfun.cn/v/ac1')
    assert 'acfun.cn' in link.url and repr(link)
    img = AcImage(acer, '//cdn.x/a.png', 'https://www.acfun.cn/x', 'n')
    assert img.src.startswith('https:') and repr(img)
    acer.get = lambda url, title=None: ('got', url)
    assert link.container()[0] == 'got'
    assert img.container()[0] == 'got'


def test_acdownload(monkeypatch):
    def handler(request):
        u = str(request.url)
        if u.endswith('/app/'):
            return httpx.Response(200, text=APP_HTML)
        if u.endswith('/emot/'):
            return httpx.Response(200, text=EMOT_HTML)
        if 'packageUrl' in u:
            return httpx.Response(200, json={'url': 'https://apk'})
        if 'face/api/getKconf' in u:
            return httpx.Response(200, json={'downloadUrl': 'https://d', 'psdUrl': 'https://p'})
        if 'getUserEmotion' in u:
            return httpx.Response(200, json={'emotionPackageList': [{'downloadUrl': 'https://e', 'name': 'n'}]})
        raise AssertionError(u)

    acer = make_acer(handler)
    d = AcDownload(acer)
    assert d.iOS_link() == 'https://ios'
    assert d.LiveMate_win() == 'https://live-mate'
    assert d.VirtualView_win() == ('https://vv', 'https://psd')
    assert d.Android_apk() == 'https://apk'
    assert d.FaceCatcher_win() == ('https://d', 'https://p')
    assert d.emot_zips()[0]['url'] == 'https://e'
    emots = d.emots()
    assert emots[0]['title'] == '包' and emots[0]['url'] == 'https://cdn/x.zip'
    assert d.referer == 'https://www.acfun.cn/app/'


def test_achelp_and_reports(monkeypatch):
    calls = []

    def fake_post(url, **kwargs):
        calls.append(url)
        if url.endswith('/faq/tab'):
            return httpx.Response(200, json={'result': 1, 'tabFaqs': [
                {'tab': 'all', 'faqs': [{'id': 10}]}, {'tab': 'common', 'faqs': []}]})
        if url.endswith('/faq/children'):
            return httpx.Response(200, json={'result': 1, 'children': [{'id': 1}]})
        if url.endswith('/faq/question'):
            return httpx.Response(200, json={'result': 1, 'question': 'q'})
        if url.endswith('/acerTeaList'):
            return httpx.Response(200, json={'teacherList': [{'a': 1}]})
        return httpx.Response(200, json={'result': 0})

    monkeypatch.setattr(extra_mod.httpx, 'post', fake_post)
    help_obj = AcHelp()
    assert '10' in help_obj.category
    assert help_obj.referer.endswith('/about/help')
    assert help_obj.tab('10') == [{'id': 1}]
    assert help_obj.tab('unknown') is None
    assert help_obj.get('10')['question'] == 'q'
    assert AcReport.submit('https://www.acfun.cn/v/ac1', 2, 1, 1, 1, 'proof-text', 'description-text') is True
    assert AcReport.feedback('title', 'content', '13800138000') is True
    assert AcAcademy.acer_teacher() == [{'a': 1}]
    with pytest.raises(ValueError):
        AcReport.submit('https://www.acfun.cn/v/ac1', 2, 1, 1, 99, 'proof-text', 'description-text')
    with pytest.raises(ValueError):
        AcReport.submit('https://www.acfun.cn/v/ac1', 2, 1, 'abc', 1, 'proof-text', 'description-text')
    with pytest.raises(ValueError):
        AcReport.feedback('ti', 'content', '13800138000')
    with pytest.raises(ValueError):
        AcReport.feedback('title', 'content', '1')


def test_aclab_and_screening_room():
    def handler(request):
        u = str(request.url)
        if 'screening-room' in u:
            return httpx.Response(200, text=LAB_HTML)
        if 'lab.acfun.cn' in u:
            return httpx.Response(200, text=LAB_HTML)
        return httpx.Response(404, text='')

    acer = make_acer(handler)
    lab = AcLab(acer)
    assert lab.subjects.get('主题') == '/x'
    assert lab.history and lab.history[0]['date'].text == '2024'
    assert lab.screen_room is not None


def test_acinfo_constants():
    from acfunsdk.page.extra import AcInfo
    assert AcInfo.about['title']