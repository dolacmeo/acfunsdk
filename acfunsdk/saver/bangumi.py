# coding=utf-8
"""番剧 Saver。"""
from __future__ import annotations

from . import library
from .base import SaverBase, _first, _normalize_time, _tag_names, _to_int, locked_save
from .errors import SaverError
from .video import _duration_ms


class BangumiSaver(SaverBase):
    """AcBangumi 保存器。"""
    rtype = "bangumi"

    def _bangumi_data(self) -> dict:
        data = self.raw_data.get("data")
        return data if isinstance(data, dict) else {}

    def _up(self) -> dict | None:
        data = self._bangumi_data()
        user = data.get("user") if isinstance(data.get("user"), dict) else None
        if user is None:
            user = self.raw_data.get("user") if isinstance(self.raw_data.get("user"), dict) else None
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

    def _meta(self) -> dict:
        data = self._bangumi_data()
        tags = _first(data, "tagList", "tags", default=[])
        if not isinstance(tags, list):
            tags = []
        return {
            "description": str(_first(data, "bangumiDesc", "description", default="") or ""),
            "tags": _tag_names(tags),
            "publish_time": _normalize_time(_first(data, "createTimeMillis", "createTime", "releaseDate", default=0)),
            "duration_ms": 0,
            "view_count": _to_int(_first(data, "playCount", "viewCount", default=0)),
            "like_count": _to_int(_first(data, "bangumiLikeCount", "likeCount", default=0)),
            "comment_count": _to_int(_first(data, "commentCount", default=0)),
            "bangumi_id": str(getattr(self.obj, "resource_id", self.id)),
            "latest_item": str(_first(data, "latestItem", "latestEpisodeName", default="") or ""),
            "episode_name": str(_first(data, "episodeName", default="") or ""),
            "stow_count": _to_int(_first(data, "stowCount", default=0)),
            "banana_count": _to_int(_first(data, "bangumiBananaCount", "bananaCount", default=0)),
            "share_count": _to_int(_first(data, "shareCount", default=0)),
        }

    def _part_specs(self) -> list[dict]:
        episodes = list(getattr(self.obj, "episode_data", None) or [])
        specs = []
        for index, ep in enumerate(episodes):
            if not isinstance(ep, dict):
                continue
            vid = ep.get("videoId") or ep.get("id") or self.id
            specs.append({
                "index": index,
                "id": str(vid),
                "title": ep.get("episodeName") or ep.get("title") or f"第{index + 1}话",
                "duration_ms": _duration_ms(ep),
            })
        return specs

    @locked_save
    def save_all(self, force: bool = False):
        if getattr(self.obj, "is_404", False):
            raise SaverError(f"番剧不存在: {self.id}")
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


__all__ = ["BangumiSaver"]
