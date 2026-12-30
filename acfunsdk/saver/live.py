# coding=utf-8
"""直播（AcLiveUp）Saver。"""
from __future__ import annotations

import time

from . import library
from .base import SaverBase, locked_save
from .errors import SaverError


class LiveSaver(SaverBase):
    """AcLiveUp 保存器：直播间资料、封面、场次快照；录制由 LiveJob 负责。"""
    rtype = "live"

    def _live_name(self) -> str:
        name = getattr(self.obj, "username", "") or ""
        if not name:
            raw = self.raw_data.get("user")
            if isinstance(raw, dict):
                name = raw.get("name", "")
        return str(name or "")

    def _current_session(self) -> dict | None:
        live = getattr(self.obj, "live", None)
        if live is None or not getattr(live, "is_open", False):
            return None
        live_raw = getattr(live, "raw_data", None) or {}
        start_ms = live_raw.get("liveStartTime") or live_raw.get("createTime") or int(time.time() * 1000)
        try:
            start_ms = int(start_ms)
        except (TypeError, ValueError):
            start_ms = int(time.time() * 1000)
        start_s = start_ms // 1000 if start_ms > 10_000_000_000 else start_ms
        session_id = f"{self.id}_{start_ms}"
        return {
            "id": session_id,
            "title": str(getattr(live, "title", "") or self.title),
            "start_time": start_s,
            "end_time": 0,
            "status": "ok",
            "error": None,
            "recording": None,
            "danmaku": None,
        }

    def _load_existing_sessions(self) -> list[dict]:
        path = self.root / library.detail_rel("live", self.id)
        try:
            detail = library.read_json(path)
        except SaverError:
            return []
        if not isinstance(detail, dict):
            return []
        live = detail.get("live")
        if isinstance(live, dict) and isinstance(live.get("sessions"), list):
            return [x for x in live["sessions"] if isinstance(x, dict)]
        return []

    @locked_save
    def save_all(self, force: bool = False):
        if getattr(self.obj, "is_404", False):
            raise SaverError(f"直播间不存在: {self.id}")
        live_obj = getattr(self.obj, "live", None)
        live_raw = getattr(live_obj, "raw_data", None) if live_obj is not None else None
        raw = {"info": self.raw_data, "live": live_raw if isinstance(live_raw, dict) else None}
        raw_rel = self.save_raw(raw)
        cover = self.save_image(getattr(self.obj, "cover", None), "cover", force=force)
        avatar = None
        up_fn = getattr(self.obj, "up", None)
        if callable(up_fn):
            try:
                up_obj = up_fn()
                avatar = self.save_member_avatar(self.id, getattr(up_obj, "avatar", None), force=force)
            except Exception as exc:  # noqa: BLE001
                self.warnings.append(f"主播头像获取失败: {exc}")
        name = self._live_name()
        sessions = self._load_existing_sessions()
        current = self._current_session()
        if current is not None:
            sessions = [x for x in sessions if str(x.get("id")) != current["id"]]
            sessions.append(current)
        sessions.sort(key=lambda x: int(x.get("start_time") or 0), reverse=True)
        uid_value: int | str = int(self.id) if str(self.id).isdigit() else self.id
        self.add_member(uid_value, name, avatar)
        live = {"uid": uid_value, "name": name, "avatar": avatar, "sessions": sessions}
        up = {"uid": uid_value, "name": name}
        detail = {
            "schema": library.SCHEMA,
            "type": self.rtype,
            "id": self.id,
            "saved_at": 0,
            "title": self.title,
            "url": self.referer,
            "status": "ok",
            "raw": raw_rel,
            "comments": None,
            "up": up,
            "cover": cover,
            "members": dict(self.members),
            "live": live,
        }
        return self._finalize(detail, [])

    @locked_save
    def record_session(self, session: dict) -> None:
        """把录制/弹幕结果写回直播详情（保留其他场次）。"""
        path = self.root / library.detail_rel("live", self.id)
        try:
            detail = library.read_json(path)
        except SaverError:
            detail = None
        if not isinstance(detail, dict):
            self.save_all()
            detail = library.read_json(path)
            if not isinstance(detail, dict):
                raise SaverError(f"无法更新直播详情: live/{self.id}")
        live = detail.setdefault("live", {"uid": self.id, "name": self._live_name(), "avatar": None, "sessions": []})
        sessions = live.setdefault("sessions", [])
        sid = str(session.get("id"))
        sessions[:] = [x for x in sessions if str(x.get("id")) != sid]
        sessions.append(session)
        sessions.sort(key=lambda x: int(x.get("start_time") or 0), reverse=True)
        detail["saved_at"] = int(time.time())
        library.write_detail(self.root, detail)

    def record(self, duration: float | None = None, *, include_danmaku: bool = True,
               include_video: bool = True):
        """启动直播录制/弹幕记录，返回 LiveJob（后台线程 + ffmpeg 子进程）。"""
        self.save_all()
        from .live_jobs import start_live_job
        job = start_live_job(self, duration=duration, include_danmaku=include_danmaku,
                             include_video=include_video)
        self.saver.register_job(job)
        return job


__all__ = ["LiveSaver"]
