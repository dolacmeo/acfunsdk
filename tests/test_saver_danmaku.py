# coding=utf-8
"""Saver 弹幕：契约转换保留高级字段 + backfill-danmaku 回填命令。"""
from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

from jsonschema import Draft202012Validator

from acfunsdk.saver import danmaku_backfill
from acfunsdk.saver.cli import main
from acfunsdk.saver.danmaku_backfill import backfill_danmaku, collect_danmaku_tasks
from acfunsdk.saver.download import danmaku_to_contract

ROOT = Path(__file__).resolve().parents[1]
ADV = {
    "id": "adv-1",
    "content": "高级弹幕",
    "contentType": 0,
    "startTime": 1000,
    "durationTime": 3000,
    "zIndex": 50,
    "anchor": 4,
    "wordStyle": {"font": "SimHei", "size": 36, "bold": True, "stroke": True, "color": "#ffffff"},
    "animationFrames": [{
        "from": {"pos": {"x": 100, "y": 50, "z": 0}},
        "to": {"pos": {"x": 0, "y": 50, "z": 0}},
        "timingFunction": "linear", "staticTime": 0, "moveTime": 3000,
    }],
    "rotate": {"x": 0, "y": 0, "z": 0},
    "scale": {"x": 1, "y": 1, "z": 1},
}


def test_danmaku_to_contract_keeps_advanced_fields():
    raw = [
        {"position": 1200, "mode": 1, "color": 16777215, "size": 25, "body": "普通", "danmakuType": 0},
        {"position": 2300, "mode": 5, "color": 255, "size": 25, "body": "", "danmakuType": 1,
         "advancedDanmakuExtData": json.dumps(ADV, ensure_ascii=False)},
        {"position": 3000, "body": "无扩展", "danmakuType": 1},
        {"position": 4000, "body": "坏JSON", "danmakuType": 1, "advancedDanmakuExtData": "{bad"},
        {"position": 5000, "body": "数组", "danmakuType": 1, "advancedDanmakuExtData": "[1,2]"},
        {"position": 5000, "body": "空对象", "danmakuType": 1, "advancedDanmakuExtData": "{}"},
        {"position": 5500, "body": "空字典", "danmakuType": 1, "advancedDanmakuExtData": {}},
        {"position": 6000, "body": "类型2", "danmakuType": 2,
         "advancedDanmakuExtData": json.dumps(ADV)},
        {"position": 7000, "body": "普通带扩展", "danmakuType": 0,
         "advancedDanmakuExtData": json.dumps(ADV)},
        {"position": "bad", "body": "非法数值"},
        "not a dict",
        {"position": 0, "body": None, "danmakuType": 1, "advancedDanmakuExtData": ADV},
    ]
    out = danmaku_to_contract(raw)
    assert len(out) == 10
    assert out[0] == {"time_ms": 1200, "mode": 1, "color": 16777215, "size": 25,
                      "text": "普通", "type": 0}
    assert "advanced" not in out[0]
    assert out[1]["type"] == 1 and out[1]["advanced"] == ADV and out[1]["text"] == ""
    assert out[2]["type"] == 1 and "advanced" not in out[2] and out[2]["text"] == "无扩展"
    assert out[3]["type"] == 1 and "advanced" not in out[3]
    assert out[4]["type"] == 1 and "advanced" not in out[4]
    assert out[5]["type"] == 1 and "advanced" not in out[5]
    assert out[6]["type"] == 1 and "advanced" not in out[6]
    assert out[7]["type"] == 0 and "advanced" not in out[7]
    assert out[8]["type"] == 0 and "advanced" not in out[8]
    assert out[9]["type"] == 1 and out[9]["advanced"] == ADV and out[9]["text"] == ""


def test_danmaku_to_contract_none_and_legacy_shape():
    assert danmaku_to_contract(None) == []
    out = danmaku_to_contract([{"position": 0, "body": "旧条目", "mode": 4, "color": 1, "size": 25}])
    assert out == [{"time_ms": 0, "mode": 4, "color": 1, "size": 25, "text": "旧条目", "type": 0}]


def test_danmaku_fixture_matches_schema():
    schema = json.loads((ROOT / "docs" / "saver-contract" / "schemas" / "danmaku.schema.json").read_text(encoding="utf-8"))
    fixture = json.loads((ROOT / "tests" / "fixtures" / "saver_contract" / "danmaku.json").read_text(encoding="utf-8"))
    validator = Draft202012Validator(schema)
    errors = sorted(validator.iter_errors(fixture), key=lambda e: list(e.path))
    assert not errors, [f"{list(e.path)}: {e.message}" for e in errors]
    assert any(item.get("type") == 1 and isinstance(item.get("advanced"), dict) for item in fixture["items"])
    bad = json.loads(json.dumps(fixture))
    bad["items"][0]["type"] = 2
    assert list(validator.iter_errors(bad))


def _write_detail(root: Path, rtype: str, detail_id: str, parts: list[dict]) -> Path:
    folder = root / "data" / rtype
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{detail_id}.json"
    path.write_text(json.dumps({"schema": 1, "type": rtype, "id": detail_id, "parts": parts},
                               ensure_ascii=False), encoding="utf-8")
    return path


def _write_danmaku(root: Path, rel: str, rtype: str, detail_id: str, part, items: list) -> Path:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"schema": 1, "type": rtype, "id": detail_id, "part": part,
                                "items": items}, ensure_ascii=False), encoding="utf-8")
    return path


def _make_library(tmp_path: Path) -> tuple[Path, Path, Path]:
    root = tmp_path / "lib"
    _write_detail(root, "video", "4741185", [
        {"index": 0, "id": "6430725", "danmaku": "data/video/4741185.0.danmaku.json"},
        {"index": 1, "id": "6430726", "danmaku": "data/video/4741185.1.danmaku.json"},
    ])
    _write_detail(root, "bangumi", "10086", [
        {"index": 0, "id": "1008601", "danmaku": "data/bangumi/10086.0.danmaku.json"},
    ])
    p0 = _write_danmaku(root, "data/video/4741185.0.danmaku.json", "video", "4741185", 0,
                        [{"time_ms": 1, "mode": 1, "color": 1, "size": 25, "text": "旧"}])
    p1 = _write_danmaku(root, "data/video/4741185.1.danmaku.json", "video", "4741185", 1,
                        [{"time_ms": 2, "mode": 1, "color": 1, "size": 25, "text": "保留"}])
    _write_danmaku(root, "data/bangumi/10086.0.danmaku.json", "bangumi", "10086", 0,
                    [{"time_ms": 3, "mode": 1, "color": 1, "size": 25, "text": "番剧"}])
    return root, p0, p1


def test_collect_tasks_and_dry_run(tmp_path):
    root, _p0, _p1 = _make_library(tmp_path)
    tasks, warnings, missing = collect_danmaku_tasks(root, ("video", "bangumi"), None)
    assert [t["part_id"] for t in tasks] == [6430725, 6430726, 1008601]
    assert tasks[0]["detail_id"] == "4741185" and tasks[0]["part_index"] == 0
    assert missing == 0 and not warnings
    limited, _w, _m = collect_danmaku_tasks(root, ("video",), 1)
    assert len(limited) == 1 and limited[0]["part_id"] == 6430725
    report = backfill_danmaku(root, dry_run=True)
    assert report["ok"] and report["dry_run"]
    assert report["files"] == 3 and report["items_before"] == 3
    assert report["updated"] == 0 and report["items_after"] == 0


def test_backfill_writes_only_when_changed_and_keeps_zero_results(tmp_path, monkeypatch):
    root, p0, p1 = _make_library(tmp_path)
    old_p1 = p1.read_text(encoding="utf-8")
    calls = []
    payloads = {
        6430725: [
            {"position": 100, "body": "普通", "mode": 1, "color": 16777215, "size": 25, "danmakuType": 0},
            {"position": 200, "body": "", "mode": 1, "color": 16777215, "size": 25, "danmakuType": 1,
             "advancedDanmakuExtData": json.dumps(ADV, ensure_ascii=False)},
        ],
        6430726: [],
        1008601: [],
    }

    class FakeDanmaku:
        def __init__(self, acer, video_id, parent):
            calls.append((acer, video_id, parent))
            self.danmaku_data = list(payloads.get(int(video_id), []))

    monkeypatch.setattr(danmaku_backfill, "AcDanmaku", FakeDanmaku)
    acer = SimpleNamespace()
    report = backfill_danmaku(root, acer=acer)
    assert report["ok"]
    assert report["files"] == 3 and report["updated"] == 1
    assert report["zero_result"] == 2 and report["failed"] == 0
    assert report["items_after"] == 2 and report["advanced_items"] == 1
    assert [c[1] for c in calls] == [6430725, 6430726, 1008601]
    assert all(c[0] is acer and c[2] is None for c in calls)
    data = json.loads(p0.read_text(encoding="utf-8"))
    assert data["schema"] == 1 and data["type"] == "video" and data["id"] == "4741185" and data["part"] == 0
    assert [x["text"] for x in data["items"]] == ["普通", ""]
    assert data["items"][0]["type"] == 0 and data["items"][1]["type"] == 1
    assert data["items"][1]["advanced"] == ADV
    assert p1.read_text(encoding="utf-8") == old_p1
    # 幂等：再次运行，内容一致不写盘
    report2 = backfill_danmaku(root, acer=acer)
    assert report2["updated"] == 0 and report2["unchanged"] == 1 and report2["zero_result"] == 2


def test_backfill_skips_bad_part_id_and_live(tmp_path, monkeypatch):
    root = tmp_path / "lib"
    _write_detail(root, "video", "1", [
        {"index": 0, "id": "bad-id", "danmaku": "data/video/1.0.danmaku.json"},
        {"index": 1, "id": "123", "danmaku": "../escape.danmaku.json"},
        {"index": 2, "id": "456", "danmaku": "data/live/1.2.danmaku.json"},
    ])
    _write_detail(root, "live", "9", [{"index": 0, "id": "9", "danmaku": "data/live/9.0.danmaku.json"}])
    report = backfill_danmaku(root, dry_run=True)
    assert report["files"] == 0 and report["missing_part_id"] == 1
    assert any("非数字" in w for w in report["warnings"])
    assert any("跳过非法弹幕路径" in w for w in report["warnings"])


def test_cli_backfill_danmaku_dry_run(tmp_path, capsys):
    root, _p0, _p1 = _make_library(tmp_path)
    assert main(["backfill-danmaku", str(root), "--dry-run", "--json", "--limit", "2"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["dry_run"] and out["files"] == 2 and out["items_before"] == 2
