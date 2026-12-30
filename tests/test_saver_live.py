# coding=utf-8
"""直播后台任务与弹幕日志转换测试。"""
from __future__ import annotations

import json
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from acfunsdk.saver import library
from acfunsdk.saver.live_jobs import LiveJob, log_to_danmaku, start_live_job


def test_log_to_danmaku():
    path = Path(__file__).parent / "_tmp_live.log"
    try:
        path.write_text("1700000000000\t123\thello\n00:01:02\t456\tworld\nbad line\n", encoding="utf-8")
        items = log_to_danmaku(path)
        assert [x["text"] for x in items] == ["hello", "world"]
        assert items[0]["time_ms"] == 1700000000000
        assert items[1]["time_ms"] == 62000
    finally:
        path.unlink(missing_ok=True)


class FakeProc:
    def __init__(self, args, **kwargs):
        self.args = args
        self.terminated = False
        self.killed = False
        self._done = threading.Event()
        part = Path(args[-1])
        part.parent.mkdir(parents=True, exist_ok=True)
        part.write_bytes(b"recorded")

    def poll(self):
        return 0 if self._done.is_set() else None

    def terminate(self):
        self.terminated = True
        self._done.set()

    def wait(self, timeout=None):
        self._done.wait(timeout if timeout is not None else 5)
        return 0

    def kill(self):
        self.killed = True


class FakeSaver:
    def __init__(self, root, session):
        self.root = Path(root)
        self.session = dict(session)
        self.config = SimpleNamespace(ffmpeg=None, quality=None)
        self.acer = None
        self.id = "12345"
        self.saved = []
        self.warnings = []
        self._jobs = []
        self.live_obj = SimpleNamespace(
            is_open=True, raw_data={"liveStartTime": 1790000000000}, title="直播",
            m3u8_url=lambda q=-1: "https://example.invalid/live.m3u8",
        )
        self.obj = SimpleNamespace(live=self.live_obj)

    def _current_session(self):
        return dict(self.session)

    def record_session(self, session):
        self.saved.append(dict(session))
        self.session = dict(session)




def test_log_to_danmaku_relative_time():
    path = Path(__file__).parent / "_tmp_live_abs.log"
    try:
        path.write_text("1790000005000\t123\thello\n", encoding="utf-8")
        items = log_to_danmaku(path, start_time_ms=1790000000000)
        assert items[0]["time_ms"] == 5000
    finally:
        path.unlink(missing_ok=True)


def test_failed_recording_does_not_promote_part(tmp_path):
    root = tmp_path / "root"
    session = {"id": "s1", "title": "t", "start_time": 1790000000,
               "end_time": 0, "status": "ok", "error": None, "recording": None, "danmaku": None}
    saver = FakeSaver(root, session)
    rec = root / "live" / "12345" / "s1.mp4"
    rec.parent.mkdir(parents=True, exist_ok=True)
    part = rec.with_name(rec.name + ".part")
    part.write_bytes(b"partial-bytes")
    job = LiveJob(saver, session, root=root, uid="12345", recording_path=rec)
    job.status = "failed"
    job.error = "ffmpeg 退出码 1"
    job._finalize_files()
    assert not rec.exists() and part.exists()
    assert saver.saved and saver.saved[-1]["status"] == "failed"
    assert saver.saved[-1]["recording"] is None
    assert saver.saved[-1]["error"] == "ffmpeg 退出码 1"


def test_live_job_stop_finalizes_files(tmp_path):
    root = tmp_path / "root"
    session = {"id": "12345_1790000000000", "title": "t", "start_time": 1790000000,
               "end_time": 0, "status": "ok", "error": None, "recording": None, "danmaku": None}
    saver = FakeSaver(root, session)
    rec = root / "live" / "12345" / "12345_1790000000000.mp4"
    log = root / "live" / "12345" / "12345_1790000000000.danmaku.log"
    dm = root / "data" / "live" / "12345.12345_1790000000000.danmaku.json"
    log.parent.mkdir(parents=True, exist_ok=True)
    log.write_text("1000\t1\t弹幕\n", encoding="utf-8")
    part = rec.with_name(rec.name + ".part")
    part.write_bytes(b"recorded")
    job = LiveJob(saver, session, root=root, uid="12345", recording_path=rec,
                  danmaku_log=log, danmaku_path=dm)
    job.process = FakeProc(["ffmpeg", str(part)])
    job.stop()
    assert job.status == "stopped" and job.ended_at
    assert rec.is_file() and rec.read_bytes() == b"recorded"
    assert not part.exists()
    assert dm.is_file()
    data = json.loads(dm.read_text(encoding="utf-8"))
    assert data["items"][0]["text"] == "弹幕"
    assert saver.saved and saver.saved[-1]["recording"]["path"].endswith(".mp4")
    assert saver.saved[-1]["danmaku"].endswith(".danmaku.json")


def test_start_live_job_recording_without_danmaku(tmp_path, monkeypatch):
    root = tmp_path / "root"
    library.ensure_layout(root)
    session = {"id": "12345_1790000000000", "title": "t", "start_time": 1790000000,
               "end_time": 0, "status": "ok", "error": None, "recording": None, "danmaku": None}
    saver = FakeSaver(root, session)
    import acfunsdk.saver.live_jobs as lj
    monkeypatch.setattr(lj, "ensure_ffmpeg", lambda configured=None: "ffmpeg")
    monkeypatch.setattr(lj.subprocess, "Popen", FakeProc)
    job = start_live_job(saver, include_danmaku=False, include_video=True)
    assert job.is_running
    job.stop()
    assert job.status == "stopped"
    rec = job.recording_path
    assert rec is not None and rec.is_file()
    assert saver.saved and saver.saved[-1]["recording"]["size"] == len(b"recorded")




def test_duplicate_live_job_rejected(tmp_path, monkeypatch):
    root = tmp_path / "root"
    library.ensure_layout(root)
    session = {"id": "12345_1790000000000", "title": "t", "start_time": 1790000000,
               "end_time": 0, "status": "ok", "error": None, "recording": None, "danmaku": None}
    saver = FakeSaver(root, session)
    import acfunsdk.saver.live_jobs as lj
    monkeypatch.setattr(lj, "ensure_ffmpeg", lambda configured=None: "ffmpeg")
    monkeypatch.setattr(lj.subprocess, "Popen", FakeProc)
    job = start_live_job(saver, include_danmaku=False, include_video=True)
    saver._jobs.append(job)
    try:
        with pytest.raises(Exception, match="已在录制中"):
            start_live_job(saver, include_danmaku=False, include_video=True)
    finally:
        job.stop()


def test_start_live_job_with_fake_danmaku(tmp_path, monkeypatch):
    root = tmp_path / "root"
    library.ensure_layout(root)
    session = {"id": "12345_1790000000000", "title": "t", "start_time": 1790000000,
               "end_time": 0, "status": "ok", "error": None, "recording": None, "danmaku": None}
    saver = FakeSaver(root, session)
    import acfunsdk.ws as ws
    stop_event = threading.Event()
    class FakeDanmaku:
        def __init__(self, acer=None):
            self.log_file_path = None
            self.closed = False
        def enter_room(self, uid, log_path):
            p = Path(log_path) / f"{uid}_1790000000000.log"
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text("2000\t1\t直播弹幕\n", encoding="utf-8")
            self.log_file_path = str(p)
            stop_event.wait(5)
        def close(self):
            self.closed = True
            stop_event.set()
    monkeypatch.setattr(ws, "AcLiveDanmaku", FakeDanmaku)
    job = start_live_job(saver, include_danmaku=True, include_video=False)
    for _ in range(50):
        if job.danmaku_obj is not None and getattr(job.danmaku_obj, "log_file_path", None):
            break
        time.sleep(0.02)
    job.stop()
    assert job.danmaku_path is not None and job.danmaku_path.is_file()
    data = json.loads(job.danmaku_path.read_text(encoding="utf-8"))
    assert data["items"][0]["text"] == "直播弹幕"
    assert data["part"] == "12345_1790000000000"
    assert job.danmaku_obj.closed is True
