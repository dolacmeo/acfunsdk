# coding=utf-8
"""直播录制/弹幕后台任务：管理线程 + ffmpeg 子进程 + AcLiveDanmaku。"""
from __future__ import annotations

import os
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any

from . import library
from .download import ensure_ffmpeg
from .errors import FfmpegNotFoundError, SaverError


def _creation_flags() -> int:
    if sys.platform == "win32" and hasattr(subprocess, "CREATE_NO_WINDOW"):
        return int(subprocess.CREATE_NO_WINDOW)
    return 0


def _parse_time_ms(value: str) -> int:
    value = value.strip()
    if not value:
        return 0
    if ":" in value:
        try:
            parts = [float(x) for x in value.split(":")]
            while len(parts) < 3:
                parts.insert(0, 0.0)
            return int((parts[0] * 3600 + parts[1] * 60 + parts[2]) * 1000)
        except ValueError:
            return 0
    try:
        return int(float(value))
    except ValueError:
        return 0


def log_to_danmaku(log_path: os.PathLike | str, start_time_ms: int | None = None) -> list[dict]:
    """把 AcLiveDanmaku 的 TSV 日志转换为契约弹幕条目。

    start_time_ms 为场次开始时间（epoch 毫秒）；给出时把绝对时间转换为相对场次开始的毫秒偏移。
    """
    items: list[dict] = []
    path = Path(log_path)
    if not path.is_file():
        return items
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip("\n\r")
        if not line:
            continue
        parts = line.split("\t")
        if len(parts) < 3:
            continue
        time_ms = _parse_time_ms(parts[0])
        if start_time_ms and start_time_ms > 0 and time_ms >= start_time_ms:
            time_ms -= start_time_ms
        content = parts[2].strip()
        if not content:
            continue
        items.append({"time_ms": time_ms, "mode": 1, "color": 16777215,
                      "size": 25, "text": content})
    return items


class LiveJob:
    """一次直播录制/弹幕记录任务。"""

    def __init__(self, saver, session: dict, *, root: Path, uid: str,
                 recording_path: Path | None = None, danmaku_log: Path | None = None,
                 danmaku_path: Path | None = None):
        self.saver = saver
        self.session = dict(session)
        self.root = root
        self.uid = str(uid)
        self.session_id = str(session.get("id"))
        self.recording_path = recording_path
        self.danmaku_log = danmaku_log
        self.danmaku_path = danmaku_path
        self.status = "running"
        self.error: str | None = None
        self.started_at = int(time.time())
        self.ended_at: int | None = None
        self.process: Any = None
        self.danmaku_obj: Any = None
        self.threads: list[threading.Thread] = []
        self._stop = threading.Event()
        self._lock = threading.RLock()
        self._recording_started = False
        self._danmaku_started = False

    @property
    def is_running(self) -> bool:
        return self.status == "running"

    def wait(self, timeout: float | None = None) -> None:
        for thread in list(self.threads):
            if thread is not threading.current_thread():
                thread.join(timeout=timeout)

    def _finalize_files(self) -> None:
        session = dict(self.session)
        if self.recording_path is not None:
            part = self.recording_path.with_name(self.recording_path.name + ".part")
            final = self.recording_path
            if self.status == "failed":
                session["status"] = "failed"
                session["error"] = self.error or "录制失败"
                session["recording"] = None
            else:
                if part.is_file() and part.stat().st_size > 0 and not final.is_file():
                    try:
                        os.replace(part, final)
                    except OSError:
                        pass
                if final.is_file() and final.stat().st_size > 0:
                    rel = final.relative_to(self.root).as_posix()
                    session["recording"] = {"path": rel, "mime": "video/mp4", "size": final.stat().st_size}
        log_path = self.danmaku_log
        if self.danmaku_obj is not None:
            obj_log = getattr(self.danmaku_obj, "log_file_path", None)
            if obj_log:
                log_path = Path(obj_log)
        if log_path is not None and log_path.is_file():
            self.danmaku_log = log_path
            start_ms = None
            try:
                start_s = int(session.get("start_time") or 0)
                if start_s > 0:
                    start_ms = start_s * 1000
            except (TypeError, ValueError):
                start_ms = None
            items = log_to_danmaku(log_path, start_time_ms=start_ms)
            if items and self.danmaku_path is not None:
                data = {"schema": library.SCHEMA, "type": "live", "id": self.uid,
                        "part": self.session_id, "items": items}
                library.atomic_write_json(self.danmaku_path, data)
                session["danmaku"] = self.danmaku_path.relative_to(self.root).as_posix()
        if self.status == "running":
            session["status"] = "ok"
        if session.get("end_time") in (0, None):
            session["end_time"] = int(time.time())
        try:
            self.saver.record_session(session)
        except Exception as exc:  # noqa: BLE001
            self.error = self.error or f"更新直播详情失败: {exc}"

    def _close_danmaku(self) -> None:
        obj = self.danmaku_obj
        if obj is not None:
            close = getattr(obj, "close", None)
            if callable(close):
                try:
                    close()
                except Exception:  # noqa: BLE001
                    pass

    def stop(self, timeout: float = 10.0) -> None:
        with self._lock:
            already_stopped = self.status != "running"
            if not already_stopped:
                self._stop.set()
        if already_stopped:
            self._close_danmaku()
            return
        proc = self.process
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
                proc.wait(timeout=timeout)
            except Exception:  # noqa: BLE001
                try:
                    proc.kill()
                except Exception:  # noqa: BLE001
                    pass
        self._close_danmaku()
        self.wait(timeout=timeout)
        with self._lock:
            if self.status == "running":
                self.status = "stopped"
            self.ended_at = int(time.time())
        self._finalize_files()

    def to_dict(self) -> dict:
        return {
            "uid": self.uid, "session_id": self.session_id, "status": self.status,
            "error": self.error, "recording": self.recording_path.as_posix() if self.recording_path else None,
            "danmaku_log": self.danmaku_log.as_posix() if self.danmaku_log else None,
            "danmaku": self.danmaku_path.as_posix() if self.danmaku_path else None,
            "started_at": self.started_at, "ended_at": self.ended_at,
        }


def start_live_job(saver, *, duration: float | None = None, include_danmaku: bool = True,
                   include_video: bool = True) -> LiveJob:
    """启动直播录制/弹幕记录任务。"""
    obj = saver.obj
    live = getattr(obj, "live", None)
    if live is None or not getattr(live, "is_open", False):
        raise SaverError("直播未开启，无法录制")
    session = saver._current_session()
    if session is None:
        raise SaverError("无法确定当前直播场次")
    uid = str(saver.id)
    jobs = getattr(saver, "_jobs", None)
    if jobs is None:
        jobs = getattr(getattr(saver, "saver", None), "_jobs", []) or []
    for existing in list(jobs):
        if (getattr(existing, "is_running", False)
                and str(getattr(existing, "uid", "")) == uid
                and str(getattr(existing, "session_id", "")) == str(session["id"])):
            raise SaverError("该直播场次已在录制中")
    base_dir = saver.root / "live" / uid
    base_dir.mkdir(parents=True, exist_ok=True)
    session_id = session["id"]
    recording_path = base_dir / f"{session_id}.mp4" if include_video else None
    danmaku_log = base_dir / f"{session_id}.danmaku.log" if include_danmaku else None
    danmaku_path = saver.root / library.danmaku_rel("live", uid, session_id) if include_danmaku else None
    job = LiveJob(saver, session, root=saver.root, uid=uid,
                  recording_path=recording_path, danmaku_log=danmaku_log, danmaku_path=danmaku_path)
    if include_video:
        ffmpeg = ensure_ffmpeg(saver.config.ffmpeg)
        quality = saver.config.quality
        q: int | str = -1
        if isinstance(quality, str) and quality.strip().isdigit():
            q = int(quality.strip())
        try:
            url = live.m3u8_url(q)
        except Exception:
            url = live.m3u8_url(-1)
        if not url:
            raise SaverError("无法获取直播流地址")
        assert recording_path is not None
        part = recording_path.with_name(recording_path.name + ".part")
        from ..source import AcSource
        header_text = "".join(f"{k}: {v}\r\n" for k, v in AcSource.header.items())
        cmd = [ffmpeg, "-y", "-nostdin", "-loglevel", "error", "-headers", header_text, "-i", url,
               "-c", "copy", "-movflags", "+faststart", str(part)]
        log_fh: Any
        try:
            log_fh = open(base_dir / f"{session_id}.ffmpeg.log", "ab")
        except OSError:
            log_fh = subprocess.DEVNULL
        try:
            proc = subprocess.Popen(cmd, stdout=log_fh, stderr=log_fh,
                                    creationflags=_creation_flags())
        except FileNotFoundError as exc:
            raise FfmpegNotFoundError(f"未找到 ffmpeg: {ffmpeg}") from exc
        finally:
            if log_fh is not subprocess.DEVNULL:
                log_fh.close()
        job.process = proc
        job._recording_started = True

        def _watch():
            try:
                code = proc.wait()
            except Exception as exc:  # noqa: BLE001
                with job._lock:
                    job.error = str(exc)
                    job.status = "failed"
                return
            if job._stop.is_set():
                return
            with job._lock:
                if code != 0:
                    job.error = f"ffmpeg 退出码 {code}"
                    job.status = "failed"
                elif job.status == "running":
                    job.status = "stopped"
                    job.ended_at = int(time.time())
            job._finalize_files()

        thread = threading.Thread(target=_watch, name=f"live-ffmpeg-{uid}", daemon=True)
        job.threads.append(thread)
        thread.start()
    if include_danmaku:
        try:
            from ..ws import AcLiveDanmaku
            danmaku = AcLiveDanmaku(saver.acer)
        except Exception as exc:  # noqa: BLE001
            job.error = f"弹幕记录启动失败: {exc}"
            saver.warnings.append(job.error)
        else:
            job.danmaku_obj = danmaku
            job._danmaku_started = True

            def _run_danmaku():
                try:
                    danmaku.enter_room(int(uid) if uid.isdigit() else uid, str(base_dir))
                except Exception as exc:  # noqa: BLE001
                    if not job._stop.is_set():
                        with job._lock:
                            job.error = f"弹幕记录失败: {exc}"
                finally:
                    close = getattr(danmaku, "close", None)
                    if callable(close):
                        try:
                            close()
                        except Exception:  # noqa: BLE001
                            pass

            thread = threading.Thread(target=_run_danmaku, name=f"live-danmaku-{uid}", daemon=True)
            job.threads.append(thread)
            thread.start()
    if duration is not None and duration > 0:
        timer = threading.Timer(float(duration), job.stop)
        timer.daemon = True
        timer.start()
    return job


__all__ = ["LiveJob", "start_live_job", "log_to_danmaku"]
