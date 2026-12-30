# coding=utf-8
"""评论用户头像：缩略图地址、本地查找与已有资料库回填。"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from . import library
from .download import download_media
from .errors import SaverError

# 评论头像落盘尺寸（正方形缩略图）。线上原图平均约 190KB，缩略后约 4KB。
COMMENT_AVATAR_SIZE = 80
AVATAR_EXTS = (".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp")


def comment_avatar_thumb_url(url: str) -> str:
    """AcFun 图片 CDN 头像改为请求 80x80 缩略图（七牛 imageView2）；第三方头像原样返回。"""
    if not isinstance(url, str) or not url:
        return url
    try:
        parts = urlsplit(url)
    except ValueError:
        return url
    host = (parts.netloc or "").lower()
    if not (host == "imgs.aixifan.com" or host.endswith(".aixifan.com") or host.endswith("acfun.cn")):
        return url
    if "imageView2/" in url or "imageMogr2/" in url:
        return url
    sep = "&" if parts.query else "?"
    return f"{url}{sep}imageView2/1/w/{COMMENT_AVATAR_SIZE}/h/{COMMENT_AVATAR_SIZE}"


def _safe_uid(uid: Any) -> str | None:
    if uid is None:
        return None
    text = str(uid)
    if not text or text in (".", "..") or "/" in text or "\\" in text:
        return None
    return text


def find_member_avatar(root: Path, uid: Any) -> str | None:
    """查找 member/<uid>/avatar.<ext>，返回相对资料库根的路径（member/<uid>/avatar.png）。"""
    uid_text = _safe_uid(uid)
    if not uid_text:
        return None
    root = Path(root)
    parent = root / "member" / uid_text
    if not parent.is_dir():
        return None
    for ext in AVATAR_EXTS:
        candidate = parent / ("avatar" + ext)
        if candidate.is_file():
            return candidate.relative_to(root).as_posix()
    return None


def backfill_comment_avatars(root, *, acer=None, dry_run: bool = False, limit: int | None = None,
                             workers: int = 8, timeout: float | None = None,
                             retries: int = 1) -> dict:
    """为已有资料库回填评论用户头像。

    - 已在 member/<uid>/avatar.* 的头像直接复用（不联网）；
    - 缺失且有 avatar_url 的，下载 80x80 缩略图到 member/<uid>/avatar.<ext>；
    - 把相对路径写回 comments.json 的 user.avatar（保留 avatar_url）。
    """
    root = Path(root)
    report: dict[str, Any] = {
        "ok": True, "dry_run": bool(dry_run), "files": 0, "files_updated": 0,
        "entries": 0, "users": 0, "existing": 0, "downloaded": 0,
        "failed": 0, "updated_entries": 0, "pending": 0, "warnings": [],
    }
    parsed: list[tuple[Path, dict, list[dict]]] = []
    users: dict[str, str | None] = {}
    for path in sorted((root / "data").glob("*/*.comments.json")):
        try:
            data = library.read_json(path)
        except SaverError as exc:
            report["warnings"].append(f"读取失败 {path.name}: {exc}")
            continue
        if not isinstance(data, dict):
            continue
        entries: list[dict] = []
        for item in (list(data.get("hot") or []) + list(data.get("root") or [])):
            if isinstance(item, dict):
                entries.append(item)
        for items in (data.get("sub") or {}).values():
            if isinstance(items, list):
                entries.extend(x for x in items if isinstance(x, dict))
        parsed.append((path, data, entries))
        report["files"] += 1
        report["entries"] += len(entries)
        for entry in entries:
            user = entry.get("user")
            if not isinstance(user, dict):
                continue
            uid = _safe_uid(user.get("uid"))
            if not uid:
                continue
            url = user.get("avatar_url") if isinstance(user.get("avatar_url"), str) else None
            if uid not in users:
                users[uid] = url or None
            elif not users[uid] and url:
                users[uid] = url
    report["users"] = len(users)
    resolved: dict[str, str] = {}
    todo: list[tuple[str, str]] = []
    pending = 0
    for uid, url in users.items():
        existing = find_member_avatar(root, uid)
        if existing:
            resolved[uid] = existing
        elif url and acer is not None:
            todo.append((uid, url))
        else:
            pending += 1
    report["existing"] = len(resolved)
    report["pending"] = pending
    if limit is not None and limit >= 0 and len(todo) > limit:
        report["skipped_limit"] = len(todo) - limit
        todo = todo[:limit]
    if todo and dry_run:
        report["would_download"] = len(todo)
    elif todo and acer is not None:
        def worker(item: tuple[str, str]) -> tuple[str, str]:
            uid, url = item
            try:
                path, _mime, _size = download_media(
                    acer, comment_avatar_thumb_url(url), root / "member" / uid / "avatar",
                    timeout=timeout, retries=retries,
                )
                return uid, path.relative_to(root).as_posix()
            except Exception as exc:  # noqa: BLE001
                return uid, "!" + str(exc)
        pool_size = max(1, min(int(workers or 1), len(todo)))
        with ThreadPoolExecutor(max_workers=pool_size) as pool:
            for uid, result in pool.map(worker, todo):
                if result.startswith("!"):
                    report["failed"] += 1
                    if len(report["warnings"]) < 10:
                        report["warnings"].append(f"头像下载失败 uid={uid}: {result[1:]}")
                else:
                    resolved[uid] = result
                    report["downloaded"] += 1
    for path, data, entries in parsed:
        changed = False
        for entry in entries:
            user = entry.get("user")
            if not isinstance(user, dict):
                continue
            rel = resolved.get(str(user.get("uid")))
            if rel and user.get("avatar") != rel:
                report["updated_entries"] += 1
                changed = True
                if not dry_run:
                    user["avatar"] = rel
        if changed:
            report["files_updated"] += 1
            if not dry_run:
                library.atomic_write_json(path, data)
    report["ok"] = report["failed"] == 0
    return report
