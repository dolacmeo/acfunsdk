# coding=utf-8
"""文章 Saver。"""
from __future__ import annotations

from . import library
from .base import SaverBase, _first, _normalize_time, _tag_names, _to_int, locked_save
from .errors import SaverError


class ArticleSaver(SaverBase):
    """AcArticle 保存器。"""
    rtype = "article"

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
        for key, raw_key, value_key in (
            ("contribute_count", "contributeCount", "contributeCountValue"),
            ("following_count", "followingCount", "followingCountValue"),
            ("fan_count", "fanCount", "fanCountValue"),
        ):
            value = user.get(raw_key)
            if value is None:
                value = user.get(value_key)
            if value is not None:
                try:
                    up[key] = int(value)
                except (TypeError, ValueError):
                    value = user.get(value_key)
                    if value is not None:
                        try:
                            up[key] = int(value)
                        except (TypeError, ValueError):
                            pass
        return up

    def _texts(self) -> list[str]:
        parts = getattr(self.obj, "contents", None)
        if not isinstance(parts, list):
            parts = self.raw_data.get("parts") or []
        texts: list[str] = []
        for part in parts:
            if isinstance(part, str):
                texts.append(part)
            elif isinstance(part, dict):
                text = _first(part, "content", "contentHtml", "text", "html", default="")
                if text:
                    texts.append(str(text))
        if not texts:
            text = _first(self.raw_data, "content", "contentHtml", "text", "articleContent", default="")
            if text:
                texts.append(str(text))
        return texts

    def _meta(self) -> dict:
        raw = self.raw_data
        tags = _first(raw, "tagList", "tags", default=[])
        if not isinstance(tags, list):
            tags = []
        return {
            "publish_time": _normalize_time(_first(raw, "createTimeMillis", "createTime", "pubTime", default=0)),
            "tags": _tag_names(tags),
            "view_count": _to_int(_first(raw, "viewCount", "readCount", default=0)),
            "like_count": _to_int(_first(raw, "likeCount", default=0)),
            "comment_count": _to_int(_first(raw, "commentCountRealValue", "commentCount", default=0)),
            "channel": raw.get("channel") if isinstance(raw.get("channel"), dict) else None,
            "realm": raw.get("realm") if isinstance(raw.get("realm"), dict) else None,
            "stow_count": _to_int(_first(raw, "stowCount", "favoriteCount", default=0)),
            "banana_count": _to_int(_first(raw, "bananaCount", default=0)),
            "share_count": _to_int(_first(raw, "shareCount", "shareCountValue", default=0)),
        }

    @locked_save
    def save_all(self, force: bool = False):
        if getattr(self.obj, "is_404", False):
            raise SaverError(f"文章不存在: {self.id}")
        raw_rel = self.save_raw(self.raw_data)
        cover = self.save_image(getattr(self.obj, "cover", None), "cover", force=force)
        comments_rel = None
        if self.config.include_comments:
            comments_rel = self.save_comments(self.load_comments(), force=force)
        html, text, images = self.save_content(self._texts(), force=force)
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
            "cover": cover,
            "members": dict(self.members),
            "meta": self._meta(),
            "content": {"format": "html", "html": html, "text": text},
            "images": images,
        }
        return self._finalize(detail, [])


__all__ = ["ArticleSaver"]
