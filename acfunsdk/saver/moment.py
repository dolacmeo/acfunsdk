# coding=utf-8
"""动态 Saver。"""
from __future__ import annotations

from . import library
from .base import SaverBase, _first, _normalize_time, _to_int, locked_save
from .errors import SaverError


def _extract_image_urls(value) -> list[str]:
    urls: list[str] = []
    if isinstance(value, str):
        urls.append(value)
    elif isinstance(value, dict):
        for key in ("url", "imageUrl", "imgUrl", "src", "originUrl"):
            if isinstance(value.get(key), str) and value[key]:
                urls.append(value[key])
                break
    elif isinstance(value, list):
        for item in value:
            urls.extend(_extract_image_urls(item))
    return [u for u in urls if isinstance(u, str) and u]


class MomentSaver(SaverBase):
    """AcMoment 保存器。"""
    rtype = "moment"

    def _up(self) -> dict | None:
        raw = self.raw_data
        user = raw.get("user") if isinstance(raw.get("user"), dict) else None
        if user is None:
            return None
        uid = user.get("id") or user.get("uid")
        if uid is None:
            return None
        up = {"uid": uid, "name": str(user.get("name") or user.get("userName") or "")}
        if isinstance(user.get("signature"), str):
            up["signature"] = user["signature"]
        return up

    def _texts(self) -> list[str]:
        text = _first(self.raw_data, "replaceUbbText", "content", "ubbContent", "text", default="")
        return [str(text)] if text else []

    def _meta(self) -> dict:
        raw = self.raw_data
        return {
            "publish_time": _normalize_time(_first(raw, "postTime", "createTimeMillis", "createTime", "time", default=0)),
            "tags": [],
            "view_count": _to_int(_first(raw, "viewCount", "readCount", default=0)),
            "like_count": _to_int(_first(raw, "likeCount", default=0)),
            "comment_count": _to_int(_first(raw, "commentCountRealValue", "commentCount", default=0)),
            "banana_count": _to_int(_first(raw, "bananaCount", default=0)),
            "share_count": _to_int(_first(raw, "shareCount", "forwardCount", default=0)),
        }

    @locked_save
    def save_all(self, force: bool = False):
        if getattr(self.obj, "is_404", False):
            raise SaverError(f"动态不存在: {self.id}")
        raw_rel = self.save_raw(self.raw_data)
        comments_rel = None
        if self.config.include_comments:
            comments_rel = self.save_comments(self.load_comments(), force=force)
        image_urls = _extract_image_urls(self.raw_data.get("imgs") or self.raw_data.get("images") or [])
        extra_html = ""
        downloaded: list[str] = []
        for idx, url in enumerate(image_urls):
            try:
                from .download import download_media
                path, _mime, _size = download_media(
                    self.acer, url, self.media_dir() / f"img_{idx}", force=force,
                    timeout=self.config.timeout, retries=self.config.retries,
                )
                rel = self.rel(path)
                downloaded.append(rel)
                extra_html += f'<p><img src="/media/{rel}" alt=""></p>'
            except Exception as exc:  # noqa: BLE001
                self.warnings.append(f"动态图片保存失败 {url}: {exc}")
        html, text, content_images = self.save_content(self._texts(), force=force)
        if extra_html:
            html = (html + "\n" + extra_html) if html else extra_html
            text = (text + "\n" + " ".join(["[图片]" for _ in downloaded])) if text else " ".join(["[图片]" for _ in downloaded])
        images = list(dict.fromkeys(content_images + downloaded))
        up = self._up()
        if up:
            self.add_member(up.get("uid"), up.get("name", ""), self._save_up_avatar(up))
        detail = {
            "schema": library.SCHEMA,
            "type": self.rtype,
            "id": self.id,
            "saved_at": 0,
            "title": self.title,
            "url": self.referer,
            "status": "ok",
            "raw": raw_rel,
            "comments": comments_rel,
            "up": up,
            "cover": downloaded[0] if downloaded else None,
            "members": dict(self.members),
            "meta": self._meta(),
            "content": {"format": "html", "html": html, "text": text},
            "images": images,
        }
        return self._finalize(detail, [])


__all__ = ["MomentSaver"]
