# coding=utf-8
"""弹幕回填：为已有资料库重新拉取视频/番剧分P弹幕并写回契约 JSON。"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Iterable

from ..page.danmaku import AcDanmaku
from . import library
from .download import danmaku_to_contract
from .errors import SaverError

BACKFILL_TYPES = ("video", "bangumi")


def _safe_danmaku_rel(rel: Any, rtype: str) -> str | None:
    """校验弹幕相对路径：必须位于 data/<rtype>/ 下且以 .danmaku.json 结尾。"""
    if not isinstance(rel, str) or not rel:
        return None
    if rel.startswith("/") or "\\" in rel or "\0" in rel or ":" in rel:
        return None
    parts = rel.split("/")
    if any(part in ("", ".", "..") for part in parts):
        return None
    if len(parts) < 3 or parts[0] != "data" or parts[1] != rtype:
        return None
    if not rel.endswith(".danmaku.json"):
        return None
    return rel


def _read_old_items(path: Path) -> list:
    if not path.is_file():
        return []
    try:
        old = library.read_json(path)
    except SaverError:
        return []
    if isinstance(old, dict) and isinstance(old.get("items"), list):
        return list(old["items"])
    return []


def collect_danmaku_tasks(root: Path, types: Iterable[str], limit: int | None) -> tuple[list[dict], list[str], int]:
    """扫描资料库，返回 (任务列表, warnings, missing_part_id)。"""
    tasks: list[dict] = []
    warnings: list[str] = []
    missing_part_id = 0
    root = Path(root)
    for rtype in types:
        folder = root / "data" / rtype
        if not folder.is_dir():
            continue
        for path in sorted(folder.glob("*.json")):
            name = path.name
            if name.endswith(".comments.json") or name.endswith(".danmaku.json"):
                continue
            try:
                detail = library.read_json(path)
            except SaverError as exc:
                warnings.append(f"读取失败 {rtype}/{name}: {exc}")
                continue
            if not isinstance(detail, dict) or detail.get("type") != rtype:
                continue
            detail_id = str(detail.get("id") or path.stem)
            parts = detail.get("parts")
            if not isinstance(parts, list):
                continue
            for pos, part in enumerate(parts):
                if not isinstance(part, dict):
                    continue
                raw_rel = part.get("danmaku")
                if not raw_rel:
                    continue
                rel = _safe_danmaku_rel(raw_rel, rtype)
                if rel is None:
                    warnings.append(f"跳过非法弹幕路径: {rtype}/{detail_id} {raw_rel!r}")
                    continue
                raw_part_id = part.get("id")
                try:
                    part_id = int(str(raw_part_id))
                except (TypeError, ValueError):
                    missing_part_id += 1
                    warnings.append(f"跳过 part.id 非数字: {rtype}/{detail_id} part={pos} id={raw_part_id!r}")
                    continue
                target = root / rel
                try:
                    target.resolve().relative_to((root / "data" / rtype).resolve())
                except ValueError:
                    warnings.append(f"跳过越界路径: {rtype}/{detail_id} {rel}")
                    continue
                part_index = part.get("index")
                if part_index is None:
                    part_index = pos
                old_items = _read_old_items(target)
                tasks.append({
                    "rtype": rtype, "detail_id": detail_id, "part_index": part_index,
                    "part_id": part_id, "rel": rel, "old_items": old_items,
                })
    if limit is not None and limit >= 0:
        tasks = tasks[:limit]
    return tasks, warnings, missing_part_id


def backfill_danmaku(root, *, acer=None, dry_run: bool = False, limit: int | None = None,
                     types: Iterable[str] = BACKFILL_TYPES) -> dict:
    """重新拉取已有资料库的视频/番剧弹幕并写回契约文件。

    - 使用保存的 part.id（分 P 视频 id）作为弹幕接口 resourceId，不使用 detail id；
    - 接口返回 0 条或失败时保留原文件并记录 warning；
    - 内容与旧文件 items 完全一致时跳过写盘（幂等）；
    - dry_run 不联网、不写盘。
    """
    root = Path(root)
    selected = tuple(t for t in types if t in BACKFILL_TYPES)
    tasks, warnings, missing_part_id = collect_danmaku_tasks(root, selected, limit)
    report: dict[str, Any] = {
        "ok": True,
        "dry_run": bool(dry_run),
        "root": str(root),
        "files": len(tasks),
        "files_to_process": len(tasks),
        "updated": 0,
        "unchanged": 0,
        "zero_result": 0,
        "failed": 0,
        "items_before": sum(len(t["old_items"]) for t in tasks),
        "items_after": 0,
        "advanced_items": 0,
        "missing_part_id": missing_part_id,
        "warnings": warnings,
    }
    if dry_run:
        return report
    if acer is None:
        raise SaverError("回填弹幕需要提供 Acer（或使用 --dry-run）")
    for task in tasks:
        try:
            danmaku = AcDanmaku(acer, task["part_id"], None)
            raw = getattr(danmaku, "danmaku_data", None)
            items = danmaku_to_contract(list(raw) if raw is not None else None)
        except Exception as exc:  # noqa: BLE001
            report["failed"] += 1
            if len(warnings) < 50:
                warnings.append(f"拉取失败 {task['rtype']}/{task['detail_id']} part={task['part_index']}: {exc}")
            continue
        if not items:
            report["zero_result"] += 1
            if len(warnings) < 50:
                warnings.append(f"接口返回 0 条，保留原文件: {task['rel']}")
            continue
        report["items_after"] += len(items)
        report["advanced_items"] += sum(
            1 for item in items if item.get("type") == 1 and isinstance(item.get("advanced"), dict)
        )
        if items == task["old_items"]:
            report["unchanged"] += 1
            continue
        data = {
            "schema": library.SCHEMA,
            "type": task["rtype"],
            "id": task["detail_id"],
            "part": task["part_index"],
            "items": items,
        }
        target = root / task["rel"]
        target.parent.mkdir(parents=True, exist_ok=True)
        library.atomic_write_json(target, data)
        report["updated"] += 1
    report["ok"] = report["failed"] == 0
    return report


__all__ = ["BACKFILL_TYPES", "collect_danmaku_tasks", "backfill_danmaku"]
