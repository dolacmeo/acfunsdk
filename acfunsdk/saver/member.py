# coding=utf-8
"""成员（AcUp）Saver。"""
from __future__ import annotations

from . import library
from .base import SaverBase, _to_int, locked_save
from .errors import SaverError


class MemberSaver(SaverBase):
    """AcUp 保存器：资料/头像/首屏投稿快照。"""
    rtype = "member"

    @property
    def title(self) -> str:
        return str(getattr(self.obj, "name", "") or "")

    def _profile(self) -> dict:
        raw = self.raw_data
        return {
            "video_count": _to_int(getattr(self.obj, "video_count", None) or raw.get("videoCount") or 0),
            "article_count": _to_int(getattr(self.obj, "article_count", None) or raw.get("articleCount") or 0),
            "album_count": _to_int(getattr(self.obj, "album_count", None) or raw.get("albumCount") or 0),
            "following_count": _to_int(getattr(self.obj, "following_count", None) or raw.get("followingCount") or 0),
            "followed_count": _to_int(getattr(self.obj, "followed_count", None) or raw.get("followedCount") or 0),
        }

    def _contribution_item(self, item, key: str, index: int, *, force: bool = False) -> dict:
        cover_url = getattr(item, "cover", None)
        cover = None
        if cover_url:
            try:
                from .download import download_media
                path, _mime, _size = download_media(
                    self.acer, str(cover_url), self.media_dir() / f"contrib_{key}_{index}",
                    force=force, timeout=self.config.timeout, retries=self.config.retries,
                )
                cover = self.rel(path)
            except Exception as exc:  # noqa: BLE001
                self.warnings.append(f"投稿封面保存失败 {cover_url}: {exc}")
        return {
            "id": str(getattr(item, "resource_id", getattr(item, "id", "")) or ""),
            "title": str(getattr(item, "title", "") or ""),
            "cover": cover,
            "url": str(getattr(item, "referer", "") or ""),
        }

    def _contributions(self, *, force: bool = False) -> dict:
        result: dict = {"video": [], "article": [], "album": [], "complete": False}
        for key, method_name in (("video", "video"), ("article", "article"), ("album", "album")):
            fn = getattr(self.obj, method_name, None)
            if not callable(fn):
                continue
            try:
                items = fn(page=1, limit=10) or []
            except Exception as exc:  # noqa: BLE001
                self.warnings.append(f"成员投稿 {key} 获取失败: {exc}")
                continue
            for index, item in enumerate(items):
                try:
                    result[key].append(self._contribution_item(item, key, index, force=force))
                except Exception:  # noqa: BLE001
                    continue
        return result

    @locked_save
    def save_all(self, force: bool = False, include_contributions: bool = True):
        if getattr(self.obj, "is_404", False):
            raise SaverError(f"用户不存在: {self.id}")
        raw_rel = self.save_raw(self.raw_data)
        if getattr(self.obj, "video_count", None) is None:
            loader = getattr(self.obj, "loading", None)
            if callable(loader):
                try:
                    loader()
                except Exception as exc:  # noqa: BLE001
                    self.warnings.append(f"成员空间统计获取失败: {exc}")
        avatar_url = getattr(self.obj, "avatar", None)
        avatar = self.save_member_avatar(self.id, avatar_url, force=force)
        name = str(getattr(self.obj, "name", "") or "")
        signature = self.raw_data.get("signature") or self.raw_data.get("userSignature") or ""
        member = {
            "uid": self.obj.uid if hasattr(self.obj, "uid") else self.id,
            "name": name,
            "avatar": avatar,
            "signature": str(signature or ""),
            "profile": self._profile(),
        }
        contributions = self._contributions(force=force) if include_contributions else {"video": [], "article": [], "album": [], "complete": False}
        up = {"uid": member["uid"], "name": name}
        self.add_member(member["uid"], name, avatar)
        detail = {
            "schema": library.SCHEMA,
            "type": self.rtype,
            "id": self.id,
            "saved_at": 0,
            "title": name,
            "url": self.referer,
            "status": "ok",
            "raw": raw_rel,
            "comments": None,
            "up": up,
            "cover": avatar,
            "members": dict(self.members),
            "member": member,
            "contributions": contributions,
        }
        return self._finalize(detail, [])


__all__ = ["MemberSaver"]
