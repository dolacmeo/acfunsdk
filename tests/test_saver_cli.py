# coding=utf-8
"""CLI 端到端测试（不触网）。"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from acfunsdk.saver import library
from acfunsdk.saver.cli import main
from acfunsdk.saver.core import SaveResult


def _make_root(tmp_path: Path) -> Path:
    root = tmp_path / "save"
    library.ensure_layout(root)
    detail = {
        "schema": 1, "type": "article", "id": "1", "saved_at": 1790000000,
        "title": "t", "url": "", "status": "ok", "raw": None, "comments": None,
        "up": None, "cover": None, "members": {},
        "meta": {"publish_time": 0, "tags": [], "view_count": 0},
        "content": {"format": "html", "html": "", "text": ""}, "images": [],
    }
    library.write_detail(root, detail)
    return root


def test_cli_verify_rebuild(tmp_path):
    root = _make_root(tmp_path)
    assert main(["verify", str(root), "--json"]) == 0
    (root / "data" / "index.json").write_text("bad", encoding="utf-8")
    assert main(["verify", str(root)]) == 1
    assert main(["rebuild-index", str(root)]) == 0
    assert main(["verify", str(root)]) == 0


def test_cli_log_danmaku(tmp_path):
    root = tmp_path / "save"
    log = tmp_path / "live.log"
    log.write_text("1000\t1\thello\n2000\t2\tworld\n", encoding="utf-8")
    assert main(["log-danmaku", str(log), "--root", str(root), "--id", "12345",
                 "--session-id", "s1", "--json"]) == 0
    data = json.loads((root / "data" / "live" / "12345.s1.danmaku.json").read_text(encoding="utf-8"))
    assert [x["text"] for x in data["items"]] == ["hello", "world"]
    assert data["part"] == "s1"


def test_cli_migrate(tmp_path):
    from tests.test_saver_migrate import build_legacy
    old = tmp_path / "old"
    new = tmp_path / "new"
    build_legacy(old)
    assert main(["migrate", str(old), str(new), "--json"]) == 0
    assert (new / "data" / "index.json").is_file()
    assert main(["verify", str(new)]) == 0


def test_cli_download_wiring(tmp_path, monkeypatch, capsys):
    import acfunsdk.saver.cli as cli
    class FakeAcer:
        def __init__(self):
            self.closed = False
        def close(self):
            self.closed = True
    class FakeJob:
        def save_all(self, force=False):
            return SaveResult(type="article", id="1", detail="data/article/1.json")
    class FakeSaver:
        def __init__(self, acer, root, config):
            self.acer = acer
        def get(self, url):
            return FakeJob()
    acer = FakeAcer()
    monkeypatch.setattr(cli, "_make_acer", lambda args: acer)
    monkeypatch.setattr(cli, "AcSaver", FakeSaver)
    code = main(["download", "https://www.acfun.cn/a/ac1", "--root", str(tmp_path / "save"), "--json"])
    assert code == 0 and acer.closed is True
    data = json.loads(capsys.readouterr().out)
    assert data["type"] == "article" and data["ok"] is True




def test_cli_record_live_no_video(tmp_path, monkeypatch, capsys):
    import acfunsdk.saver.cli as cli
    captured = {}
    class FakeAcer:
        def __init__(self):
            self.acfun = type("AcFun", (), {"AcLiveUp": lambda self, uid: object()})()
        def close(self):
            pass
    class FakeJob:
        is_running = False
        status = "ok"
        def wait(self, timeout=None):
            pass
        def stop(self):
            pass
        def to_dict(self):
            return {"status": "ok"}
    class FakeLiveSaver:
        def record(self, duration=None, include_danmaku=True, include_video=True):
            captured.update(duration=duration, include_danmaku=include_danmaku, include_video=include_video)
            return FakeJob()
    class FakeSaver:
        def __init__(self, acer, root, config):
            pass
        def get_saver(self, obj):
            return FakeLiveSaver()
    monkeypatch.setattr(cli, "_make_acer", lambda args: FakeAcer())
    monkeypatch.setattr(cli, "AcSaver", FakeSaver)
    code = main(["record-live", "12345", "--root", str(tmp_path / "save"),
                 "--no-video", "--duration", "1", "--json"])
    assert code == 0
    assert captured["include_video"] is False and captured["include_danmaku"] is True


def test_cli_migrate_dry_run_report_rejected(tmp_path):
    from tests.test_saver_migrate import build_legacy
    old = tmp_path / "old"
    new = tmp_path / "new"
    build_legacy(old)
    report = tmp_path / "report.json"
    assert main(["migrate", str(old), str(new), "--dry-run", "--report", str(report)]) == 2
    assert not report.exists() and not new.exists()


def test_module_help():
    out = subprocess.run([sys.executable, "-m", "acfunsdk.saver", "--help"],
                         capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    for name in ("download", "serve", "migrate", "record-live", "log-danmaku",
                 "rebuild-index", "verify", "sync-web"):
        assert name in out.stdout
