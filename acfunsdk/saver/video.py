# coding=utf-8
"""视频 Saver。"""
from __future__ import annotations

from . import library
from .base import SaverBase, _first, _normalize_time, _tag_names, _to_int, locked_save
from .errors import SaverError


def _duration_ms(raw: dict) -> int:
    ms = raw.get("durationMillis")
    if ms is not None:
        return _to_int(ms)
    value = raw.get("duration")
    if value is None:
        return 0
    n = _to_int(value)
    return n if n > 10000 else n * 1000


class VideoSaver(SaverBase):
    """AcVideo 保存器。"""
    rtype = "video"

    def _up(self) -> dict | None:
        raw = self.raw_data
        uid = getattr(self.obj, "_up_uid", None)
        name = getattr(self.obj, "_up_name", None)
        if uid is None and isinstance(raw.get("user"), dict):
            uid = raw["user"].get("id")
            name = name or raw["user"].get("name", "")
        if uid is None:
            return None
        user: dict = raw["user"] if isinstance(raw.get("user"), dict) else {}
        up = {"uid": uid, "name": str(name or "")}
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

    def _meta(self) -> dict:
        raw = self.raw_data
        tags = _first(raw, "tagList", "tags", default=[])
        if not isinstance(tags, list):
            tags = []
        return {
            "description": str(_first(raw, "description", "desc", default="") or ""),
            "tags": _tag_names(tags),
            "publish_time": _normalize_time(_first(raw, "createTimeMillis", "createTime", "pubTime", default=0)),
            "duration_ms": _duration_ms(raw),
            "view_count": _to_int(_first(raw, "viewCount", "playCount", default=0)),
            "like_count": _to_int(_first(raw, "likeCount", default=0)),
            "comment_count": _to_int(_first(raw, "commentCountRealValue", "commentCount", default=0)),
            "channel": raw.get("channel") if isinstance(raw.get("channel"), dict) else None,
            "stow_count": _to_int(_first(raw, "stowCount", "favoriteCount", default=0)),
            "banana_count": _to_int(_first(raw, "bananaCount", default=0)),
            "share_count": _to_int(_first(raw, "shareCount", "shareCountValue", default=0)),
        }

    def _part_specs(self) -> list[dict]:
        raw_list = list(getattr(self.obj, "video_list", None) or [])
        if not raw_list:
            ensure = getattr(self.obj, "_ensure_loaded", None)
            if callable(ensure):
                try:
                    ensure()
                    raw_list = list(getattr(self.obj, "video_list", None) or [])
                except Exception as exc:  # noqa: BLE001
                    self.warnings.append(f"加载视频分P失败: {exc}")
        if not raw_list:
            return [{"index": 0, "id": self.id, "title": "P1", "duration_ms": 0}]
        specs = []
        for index, part in enumerate(raw_list):
            if not isinstance(part, dict):
                continue
            specs.append({
                "index": index,
                "id": str(part.get("id") or self.id),
                "title": part.get("title") or f"P{index + 1}",
                "duration_ms": _duration_ms(part),
            })
        return specs

    @locked_save
    def save_all(self, force: bool = False):
        if getattr(self.obj, "is_404", False):
            raise SaverError(f"视频不存在: {self.id}")
        specs = self._part_specs()
        parts, result_parts = self.save_parts(specs, lambda i: self.obj.video(i), force=force)
        raw_rel = self.save_raw(self.raw_data)
        cover = self.save_image(getattr(self.obj, "cover", None), "cover", force=force)
        comments_rel = None
        if self.config.include_comments:
            comments = self.load_comments()
            comments_rel = self.save_comments(comments, force=force)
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
            "parts": parts,
        }
        return self._finalize(detail, result_parts)


__all__ = ["VideoSaver"]
