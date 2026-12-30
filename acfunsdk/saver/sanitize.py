# coding=utf-8
"""UBB → HTML 转换与 HTML 白名单消毒。"""
from __future__ import annotations

import html as _html
import re
from lxml import etree
from lxml import html as lhtml

ALLOWED_TAGS = {
    "p", "br", "a", "img", "strong", "em", "b", "i", "u", "s",
    "blockquote", "code", "pre", "ul", "ol", "li", "h1", "h2", "h3",
    "h4", "h5", "h6", "span", "table", "thead", "tbody", "tr", "td",
    "th", "hr",
}
DROP_TAGS = {"script", "style", "iframe", "object", "embed", "form", "input", "textarea", "button"}
ALLOWED_ATTRS = {
    "a": {"href", "title"},
    "img": {"src", "alt", "width", "height"},
}
MEDIA_ROOTS = ("video", "article", "moment", "bangumi", "live", "member")


def _allowed_src(value: str) -> bool:
    v = (value or "").strip()
    if not v:
        return False
    return v.startswith("/media/")


def _allowed_href(value: str) -> bool:
    v = (value or "").strip()
    if not v:
        return False
    return v.lower().startswith(("http://", "https://"))


def sanitize_html(value: str) -> str:
    """把不可信 HTML 消毒为白名单 HTML；危险标签整段移除。"""
    if not value:
        return ""
    try:
        root = lhtml.fragment_fromstring(value, create_parent="div")
    except (etree.ParserError, etree.XMLSyntaxError, ValueError):
        return _html.escape(re.sub(r"<[^>]*>", "", value))
    for el in list(root.iterdescendants()):
        if not isinstance(el.tag, str):
            continue
        tag = el.tag.lower()
        if tag in DROP_TAGS:
            if el.getparent() is not None:
                el.drop_tree()
            continue
        if tag not in ALLOWED_TAGS:
            if el.getparent() is not None:
                el.drop_tag()
            continue
        allowed = ALLOWED_ATTRS.get(tag, set())
        for attr in list(el.attrib):
            key = attr.lower()
            if key.startswith("on") or key not in allowed:
                del el.attrib[attr]
                continue
            val = el.attrib[attr]
            if key == "src" and not _allowed_src(val):
                del el.attrib[attr]
            elif key == "href" and not _allowed_href(val):
                del el.attrib[attr]
        if tag == "img" and not el.get("src"):
            if el.getparent() is not None:
                el.drop_tree()
    parts = []
    if root.text:
        parts.append(_html.escape(root.text))
    for child in root:
        if isinstance(child.tag, str):
            parts.append(etree.tostring(child, encoding="unicode", method="html", with_tail=False))
        else:
            parts.append(_html.escape(child.text or ""))
        if child.tail:
            parts.append(_html.escape(child.tail))
    return "".join(parts)


def html_to_text(value: str) -> str:
    """把 HTML 片段转成纯文本（用于 text 兜底字段）。"""
    if not value:
        return ""
    try:
        root = lhtml.fragment_fromstring(value, create_parent="div")
        return (root.text_content() or "").strip()
    except (etree.ParserError, etree.XMLSyntaxError, ValueError):
        return re.sub(r"<[^>]*>", "", value).strip()


def _escape_text(text: str) -> str:
    return _html.escape(text.replace("\r\n", "\n"), quote=False)


def ubb_to_html(text: str) -> str:
    """把常见 AcFun UBB 文本转为 HTML（随后必须经过 sanitize_html）。"""
    if not text:
        return ""
    s = _escape_text(str(text))
    s = re.sub(r"\[br\s*/?\]", "<br>", s, flags=re.I)
    s = re.sub(r"\[b\](.*?)\[/b\]", r"<strong>\1</strong>", s, flags=re.I | re.S)
    s = re.sub(r"\[i\](.*?)\[/i\]", r"<em>\1</em>", s, flags=re.I | re.S)
    s = re.sub(r"\[u\](.*?)\[/u\]", r"<u>\1</u>", s, flags=re.I | re.S)
    s = re.sub(r"\[s\](.*?)\[/s\]", r"<s>\1</s>", s, flags=re.I | re.S)
    s = re.sub(r"\[quote\](.*?)\[/quote\]", r"<blockquote>\1</blockquote>", s, flags=re.I | re.S)
    s = re.sub(r"\[code\](.*?)\[/code\]", r"<pre><code>\1</code></pre>", s, flags=re.I | re.S)
    s = re.sub(r"\[url=([^\]]+)\](.*?)\[/url\]", r'<a href="\1">\2</a>', s, flags=re.I | re.S)
    s = re.sub(r"\[url\](.*?)\[/url\]", r'<a href="\1">\1</a>', s, flags=re.I | re.S)
    s = re.sub(r"\[img\](.*?)\[/img\]", r'<img src="\1" alt="">', s, flags=re.I | re.S)
    s = re.sub(r"\[img=([^\]]+)\](.*?)\[/img\]", r'<img src="\2" alt="\1">', s, flags=re.I | re.S)
    s = s.replace("\n", "<br>")
    return sanitize_html(s)


def content_to_html(text: str) -> str:
    """自动识别 HTML 片段或 UBB，返回消毒后的 HTML。"""
    if not text:
        return ""
    raw = str(text)
    if re.search(r"<\s*/?\s*[a-zA-Z][^>]*>", raw):
        return sanitize_html(raw)
    return ubb_to_html(raw)


def extract_image_urls(html: str) -> list[str]:
    """提取 HTML 中 img[src] 的顺序去重列表。"""
    if not html:
        return []
    try:
        root = lhtml.fragment_fromstring(html, create_parent="div")
    except (etree.ParserError, etree.XMLSyntaxError, ValueError):
        return []
    out: list[str] = []
    for el in root.iter("img"):
        src = (el.get("src") or "").strip()
        if src and src not in out:
            out.append(src)
    return out


def rewrite_image_srcs(html: str, mapping: dict[str, str]) -> str:
    """按映射替换 img[src]，随后重新消毒。"""
    if not html:
        return ""
    try:
        root = lhtml.fragment_fromstring(html, create_parent="div")
    except (etree.ParserError, etree.XMLSyntaxError, ValueError):
        return sanitize_html(html)
    for el in root.iter("img"):
        src = (el.get("src") or "").strip()
        if src in mapping:
            el.set("src", mapping[src])
    out = []
    if root.text:
        out.append(_html.escape(root.text))
    for child in root:
        if isinstance(child.tag, str):
            out.append(etree.tostring(child, encoding="unicode", method="html", with_tail=False))
        else:
            out.append(_html.escape(child.text or ""))
        if child.tail:
            out.append(_html.escape(child.tail))
    return sanitize_html("".join(out))


__all__ = [
    "sanitize_html", "html_to_text", "ubb_to_html", "content_to_html",
    "extract_image_urls", "rewrite_image_srcs", "ALLOWED_TAGS",
]
