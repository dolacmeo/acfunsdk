# coding=utf-8
"""HTML 消毒与 UBB 转换测试。"""
from __future__ import annotations

from acfunsdk.saver.sanitize import (
    content_to_html, extract_image_urls, html_to_text, rewrite_image_srcs, sanitize_html, ubb_to_html,
)


def test_sanitize_removes_dangerous_tags_and_attrs():
    raw = '<script>alert(1)</script><p onclick="evil()">safe</p><iframe src="https://x"></iframe>'
    out = sanitize_html(raw)
    assert "<script" not in out.lower() and "alert(1)" not in out
    assert "onclick" not in out.lower() and "safe" in out
    assert "<iframe" not in out.lower()


def test_sanitize_urls_and_images():
    raw = ('<a href="javascript:alert(1)">x</a>'
           '<a href="https://example.com/a">ok</a>'
           '<img src="https://evil.example/a.png">'
           '<img src="javascript:alert(1)">'
           '<img src="/media/video/1/a.jpg" onerror="evil()">'
           '<img src="video/1/b.jpg" alt="b">')
    out = sanitize_html(raw)
    assert "javascript:" not in out.lower()
    assert "evil.example" not in out and "onerror" not in out.lower()
    assert 'href="https://example.com/a"' in out
    assert 'src="/media/video/1/a.jpg"' in out
    assert 'src="video/1/b.jpg"' not in out
    assert out.count("<img") == 1


def test_ubb_to_html_and_plain_text():
    assert "<strong>加粗</strong>" in ubb_to_html("[b]加粗[/b]")
    assert 'href="https://example.com"' in ubb_to_html("[url=https://example.com]链接[/url]")
    assert "<img" not in ubb_to_html("[img]https://evil.example/x.png[/img]")
    assert html_to_text("<p>a<b>b</b></p>") == "ab"
    assert content_to_html("plain <b>text</b>") == "plain <b>text</b>"
    assert content_to_html("plain") == "plain"


def test_extract_and_rewrite_image_urls():
    html = '<p><img src="https://a/1.png"><img src="https://a/2.png"></p>'
    urls = extract_image_urls(html)
    assert urls == ["https://a/1.png", "https://a/2.png"]
    out = rewrite_image_srcs(html, {"https://a/1.png": "/media/article/1/img_0.png"})
    assert 'src="/media/article/1/img_0.png"' in out
    assert "https://a/1.png" not in out
