# coding=utf-8
"""资料库写入：文件锁、原子写、索引分片、重建与校验。"""
from __future__ import annotations

import contextlib
import json
import os
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Iterator

from .errors import SaverError

SCHEMA = 1
SAVER_TYPES = ("video", "bangumi", "article", "moment", "live", "member")
MEDIA_ROOTS = SAVER_TYPES
INDEX_REL = "data/index.json"


def shard_rel(rtype: str) -> str:
    return f"data/index/{rtype}.json"


def detail_rel(rtype: str, rid: str) -> str:
    return f"data/{rtype}/{rid}.json"


def comments_rel(rtype: str, rid: str) -> str:
    return f"data/{rtype}/{rid}.comments.json"


def danmaku_rel(rtype: str, rid: str, part: int | str) -> str:
    return f"data/{rtype}/{rid}.{part}.danmaku.json"


def _root_key(root: os.PathLike | str) -> str:
    return str(Path(root).resolve())


class _RootLock:
    """进程内 RLock + 跨进程 advisory 文件锁（同线程可重入）。"""

    def __init__(self, root: Path):
        self.root = root
        self.rlock = threading.RLock()
        self.depth = 0
        self._fd: int | None = None

    def _acquire_os(self, timeout: float) -> None:
        deadline = time.monotonic() + timeout
        self.root.mkdir(parents=True, exist_ok=True)
        lock_path = self.root / ".saver.lock"
        fd = os.open(str(lock_path), os.O_RDWR | os.O_CREAT, 0o666)
        try:
            if os.fstat(fd).st_size == 0:
                os.write(fd, b"\0")
                os.fsync(fd)
            os.lseek(fd, 0, os.SEEK_SET)
            while True:
                try:
                    if os.name == "nt":
                        import msvcrt
                        msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
                    else:
                        import fcntl
                        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)  # type: ignore[attr-defined]
                    break
                except OSError as exc:
                    if time.monotonic() >= deadline:
                        raise SaverError(f"获取写锁超时: {lock_path}") from exc
                    time.sleep(0.05)
            self._fd = fd
        except BaseException:
            os.close(fd)
            raise

    def _release_os(self) -> None:
        fd = self._fd
        self._fd = None
        if fd is None:
            return
        try:
            os.lseek(fd, 0, os.SEEK_SET)
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(fd, fcntl.LOCK_UN)  # type: ignore[attr-defined]
        finally:
            os.close(fd)

    def acquire(self, timeout: float = 30.0) -> None:
        if not self.rlock.acquire(timeout=timeout):
            raise SaverError(f"获取写锁超时: {self.root / '.saver.lock'}")
        if self.depth == 0:
            try:
                self._acquire_os(timeout)
            except BaseException:
                self.rlock.release()
                raise
        self.depth += 1

    def release(self) -> None:
        self.depth -= 1
        if self.depth == 0:
            self._release_os()
        self.rlock.release()


_ROOT_LOCKS: dict[str, _RootLock] = {}
_ROOT_LOCKS_GUARD = threading.Lock()


def get_root_lock(root: os.PathLike | str) -> _RootLock:
    key = _root_key(root)
    with _ROOT_LOCKS_GUARD:
        lock = _ROOT_LOCKS.get(key)
        if lock is None:
            lock = _RootLock(Path(key))
            _ROOT_LOCKS[key] = lock
        return lock


@contextlib.contextmanager
def root_lock(root: os.PathLike | str, timeout: float = 30.0) -> Iterator[None]:
    lock = get_root_lock(root)
    lock.acquire(timeout=timeout)
    try:
        yield
    finally:
        lock.release()


def atomic_write_bytes(path: os.PathLike | str, data: bytes) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.tmp.{os.getpid()}.{uuid.uuid4().hex[:8]}")
    try:
        with open(tmp, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    except BaseException:
        with contextlib.suppress(OSError):
            tmp.unlink()
        raise


def atomic_write_text(path: os.PathLike | str, text: str) -> None:
    atomic_write_bytes(path, text.encode("utf-8"))


def atomic_write_json(path: os.PathLike | str, data: Any) -> None:
    text = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    atomic_write_text(path, text)


def read_json(path: os.PathLike | str, default: Any = None) -> Any:
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except FileNotFoundError:
        return default
    except (OSError, ValueError) as exc:
        raise SaverError(f"读取 JSON 失败: {path} ({exc})") from exc


def _empty_shard(rtype: str) -> dict:
    return {"schema": SCHEMA, "type": rtype, "updated_at": int(time.time()), "items": []}


def _write_root_index(root: Path, counts: dict[str, int] | None = None) -> None:
    counts = counts or {t: 0 for t in SAVER_TYPES}
    index = {
        "schema": SCHEMA,
        "updated_at": int(time.time()),
        "counts": {t: int(counts.get(t, 0)) for t in SAVER_TYPES},
        "shards": {t: shard_rel(t) for t in SAVER_TYPES},
    }
    atomic_write_json(root / INDEX_REL, index)


def ensure_layout(root: os.PathLike | str) -> Path:
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    (root / "data" / "index").mkdir(parents=True, exist_ok=True)
    for rtype in SAVER_TYPES:
        (root / "data" / rtype).mkdir(parents=True, exist_ok=True)
    if not (root / INDEX_REL).is_file():
        with root_lock(root):
            if not (root / INDEX_REL).is_file():
                for rtype in SAVER_TYPES:
                    shard_path = root / shard_rel(rtype)
                    if not shard_path.is_file():
                        atomic_write_json(shard_path, _empty_shard(rtype))
                _write_root_index(root)
    return root


def load_index(root: os.PathLike | str) -> dict:
    data = read_json(Path(root) / INDEX_REL)
    if not isinstance(data, dict):
        return {"schema": SCHEMA, "updated_at": 0, "counts": {t: 0 for t in SAVER_TYPES},
                "shards": {t: shard_rel(t) for t in SAVER_TYPES}}
    return data


def load_shard(root: os.PathLike | str, rtype: str) -> dict:
    data = read_json(Path(root) / shard_rel(rtype))
    if not isinstance(data, dict):
        return _empty_shard(rtype)
    return data


def _comment_total(root: Path, rel: str | None) -> int:
    if not rel:
        return 0
    try:
        data = read_json(root / rel)
    except SaverError:
        return 0
    if not isinstance(data, dict):
        return 0
    total = data.get("total")
    if isinstance(total, int):
        return total
    count = len(data.get("hot") or []) + len(data.get("root") or [])
    sub = data.get("sub") or {}
    if isinstance(sub, dict):
        for items in sub.values():
            if isinstance(items, list):
                count += len(items)
    return count


def _danmaku_count(root: Path, rel: str | None) -> int:
    if not rel:
        return 0
    try:
        data = read_json(root / rel)
    except SaverError:
        return 0
    if isinstance(data, dict) and isinstance(data.get("items"), list):
        return len(data["items"])
    return 0


def item_summary(root: os.PathLike | str, detail: dict) -> dict:
    root = Path(root)
    rtype = str(detail.get("type", ""))
    rid = str(detail.get("id", ""))
    up = detail.get("up")
    cover = detail.get("cover")
    saved_at = int(detail.get("saved_at") or 0)
    status = detail.get("status") or "ok"
    if rtype == "live":
        live = detail.get("live") or {}
        if not isinstance(up, dict):
            up = {"uid": live.get("uid"), "name": live.get("name")}
        if cover is None:
            cover = live.get("avatar")
        sessions = live.get("sessions") or []
        danmaku_count = 0
        for sess in sessions:
            if isinstance(sess, dict):
                danmaku_count += _danmaku_count(root, sess.get("danmaku"))
        summary = {"parts": len(sessions), "comments": 0, "danmaku": danmaku_count}
    elif rtype == "member":
        member = detail.get("member") or {}
        if not isinstance(up, dict):
            up = {"uid": member.get("uid"), "name": member.get("name")}
        if cover is None:
            cover = member.get("avatar")
        contrib = detail.get("contributions") or {}
        summary = {
            "parts": 0, "comments": 0, "danmaku": 0,
            "videos": len(contrib.get("video") or []),
            "articles": len(contrib.get("article") or []),
            "albums": len(contrib.get("album") or []),
        }
    elif rtype in ("article", "moment"):
        summary = {
            "parts": 0,
            "comments": _comment_total(root, detail.get("comments")),
            "danmaku": 0,
            "images": len(detail.get("images") or []),
        }
    else:
        parts = detail.get("parts") or []
        danmaku_count = 0
        for part in parts:
            if isinstance(part, dict):
                danmaku_count += _danmaku_count(root, part.get("danmaku"))
        summary = {
            "parts": len(parts),
            "comments": _comment_total(root, detail.get("comments")),
            "danmaku": danmaku_count,
        }
    return {
        "type": rtype,
        "id": rid,
        "title": detail.get("title") or "",
        "up": up if isinstance(up, dict) else None,
        "cover": cover,
        "saved_at": saved_at,
        "status": status,
        "detail": detail_rel(rtype, rid),
        "summary": summary,
    }


def _refresh_root_index(root: Path) -> dict:
    counts: dict[str, int] = {}
    for rtype in SAVER_TYPES:
        shard = load_shard(root, rtype)
        counts[rtype] = len(shard.get("items") or [])
    _write_root_index(root, counts)
    return counts


def write_detail(root: os.PathLike | str, detail: dict, summary: dict | None = None) -> dict:
    """原子写入详情并更新分片索引；返回详情对象。"""
    root = Path(root)
    rtype = str(detail.get("type", ""))
    rid = str(detail.get("id", ""))
    if rtype not in SAVER_TYPES:
        raise SaverError(f"不支持的内容类型: {rtype!r}")
    if not rid:
        raise SaverError("详情缺少 id")
    detail = dict(detail)
    detail.setdefault("schema", SCHEMA)
    detail["type"] = rtype
    detail["id"] = rid
    detail.setdefault("saved_at", int(time.time()))
    with root_lock(root):
        ensure_layout(root)
        detail_path = root / detail_rel(rtype, rid)
        atomic_write_json(detail_path, detail)
        item = summary if isinstance(summary, dict) and summary.get("type") == rtype and str(summary.get("id")) == rid else item_summary(root, detail)
        shard = load_shard(root, rtype)
        items = [x for x in (shard.get("items") or []) if str(x.get("id")) != rid]
        items.append(item)
        items.sort(key=lambda x: (int(x.get("saved_at") or 0), str(x.get("id") or "")), reverse=True)
        shard.update({"schema": SCHEMA, "type": rtype, "updated_at": int(time.time()), "items": items})
        atomic_write_json(root / shard_rel(rtype), shard)
        _refresh_root_index(root)
    return detail


def rebuild_index(root: os.PathLike | str) -> dict:
    """从 data/<type>/*.json 详情重建全部分片与根索引。"""
    root = Path(root)
    errors: list[str] = []
    by_type: dict[str, list[dict]] = {t: [] for t in SAVER_TYPES}
    with root_lock(root):
        ensure_layout(root)
        for rtype in SAVER_TYPES:
            folder = root / "data" / rtype
            if not folder.is_dir():
                continue
            for path in sorted(folder.glob("*.json")):
                name = path.name
                if name.endswith(".comments.json") or name.endswith(".danmaku.json"):
                    continue
                try:
                    detail = read_json(path)
                except SaverError as exc:
                    errors.append(str(exc))
                    continue
                if not isinstance(detail, dict):
                    errors.append(f"详情不是对象: {path}")
                    continue
                if detail.get("type") != rtype:
                    errors.append(f"详情 type 不匹配: {path}")
                    continue
                rid = str(detail.get("id") or path.stem)
                detail["id"] = rid
                try:
                    by_type[rtype].append(item_summary(root, detail))
                except Exception as exc:  # noqa: BLE001
                    errors.append(f"生成摘要失败: {path} ({exc})")
        for rtype in SAVER_TYPES:
            items = sorted(by_type[rtype], key=lambda x: (int(x.get("saved_at") or 0), str(x.get("id") or "")), reverse=True)
            shard = {"schema": SCHEMA, "type": rtype, "updated_at": int(time.time()), "items": items}
            atomic_write_json(root / shard_rel(rtype), shard)
        counts = _refresh_root_index(root)
    return {"ok": not errors, "counts": counts, "errors": errors}


def _check_ref(root: Path, rel: Any, label: str, errors: list[str], expected_size: int | None = None) -> None:
    if rel in (None, ""):
        return
    if not isinstance(rel, str):
        errors.append(f"{label} 路径不是字符串")
        return
    if rel.startswith("/") or "\\" in rel or ".." in Path(rel).parts:
        errors.append(f"{label} 路径非法: {rel}")
        return
    path = root / rel
    if not path.is_file():
        errors.append(f"{label} 文件缺失: {rel}")
        return
    if expected_size is not None and path.stat().st_size != expected_size:
        errors.append(f"{label} 大小不匹配: {rel} ({path.stat().st_size} != {expected_size})")


def _load_json_ref(root: Path, rel: Any, errors: list[str], label: str) -> dict | None:
    if not isinstance(rel, str) or not rel:
        return None
    try:
        data = read_json(root / rel)
    except SaverError as exc:
        errors.append(f"{label} JSON 无效: {exc}")
        return None
    if not isinstance(data, dict):
        errors.append(f"{label} 不是 JSON 对象: {rel}")
        return None
    return data


def _verify_comments(root: Path, rel: Any, rtype: str, rid: str, errors: list[str]) -> None:
    data = _load_json_ref(root, rel, errors, "评论")
    if data is None:
        return
    if data.get("schema") != SCHEMA:
        errors.append(f"评论 schema 不匹配: {rel}")
    if data.get("type") != rtype or str(data.get("id")) != rid:
        errors.append(f"评论 type/id 不匹配: {rel}")
    if not isinstance(data.get("total"), int):
        errors.append(f"评论 total 不是整数: {rel}")
    for key in ("hot", "root"):
        if not isinstance(data.get(key), list):
            errors.append(f"评论 {key} 不是数组: {rel}")
    if not isinstance(data.get("sub"), dict):
        errors.append(f"评论 sub 不是对象: {rel}")


def _verify_danmaku(root: Path, rel: Any, rtype: str, rid: str, expected_part: Any,
                    errors: list[str]) -> None:
    data = _load_json_ref(root, rel, errors, "弹幕")
    if data is None:
        return
    if data.get("schema") != SCHEMA:
        errors.append(f"弹幕 schema 不匹配: {rel}")
    if data.get("type") != rtype or str(data.get("id")) != rid:
        errors.append(f"弹幕 type/id 不匹配: {rel}")
    if expected_part is not None and str(data.get("part")) != str(expected_part):
        errors.append(f"弹幕 part 不匹配: {rel} ({data.get('part')!r} != {expected_part!r})")
    if not isinstance(data.get("items"), list):
        errors.append(f"弹幕 items 不是数组: {rel}")


def verify(root: os.PathLike | str) -> dict:
    """校验索引、详情与引用文件。只读，不修改文件。"""
    root = Path(root)
    errors: list[str] = []
    warnings: list[str] = []
    index_path = root / INDEX_REL
    if not index_path.is_file():
        return {"ok": False, "errors": [f"缺少索引: {INDEX_REL}"], "warnings": warnings}
    try:
        index = read_json(index_path)
    except SaverError as exc:
        return {"ok": False, "errors": [str(exc)], "warnings": warnings}
    if not isinstance(index, dict):
        return {"ok": False, "errors": ["index.json 不是对象"], "warnings": warnings}
    if index.get("schema") != SCHEMA:
        errors.append(f"index schema 不匹配: {index.get('schema')!r}")
    counts = index.get("counts")
    if not isinstance(counts, dict):
        errors.append("index counts 不是对象")
        counts = {}
    for rtype in SAVER_TYPES:
        shard_path = root / shard_rel(rtype)
        if not shard_path.is_file():
            errors.append(f"缺少分片: {shard_rel(rtype)}")
            continue
        try:
            shard = read_json(shard_path)
        except SaverError as exc:
            errors.append(str(exc))
            continue
        if not isinstance(shard, dict):
            errors.append(f"分片不是对象: {shard_rel(rtype)}")
            continue
        if shard.get("schema") != SCHEMA:
            errors.append(f"分片 schema 不匹配: {shard_rel(rtype)}")
        if shard.get("type") != rtype:
            errors.append(f"分片 type 不匹配: {shard_rel(rtype)}")
        items = shard.get("items") or []
        if not isinstance(items, list):
            errors.append(f"分片 items 不是数组: {shard_rel(rtype)}")
            items = []
        try:
            count_value = int(counts.get(rtype, -1))
        except (TypeError, ValueError):
            count_value = -1
        if count_value != len(items):
            errors.append(f"counts[{rtype}]={counts.get(rtype)!r} 与分片条目数 {len(items)} 不一致")
        seen: set[str] = set()
        for item in items:
            if not isinstance(item, dict):
                errors.append(f"分片条目不是对象: {rtype}")
                continue
            rid = str(item.get("id") or "")
            if rid in seen:
                errors.append(f"分片 id 重复: {rtype}/{rid}")
            seen.add(rid)
            rel = item.get("detail")
            if rel != detail_rel(rtype, rid):
                errors.append(f"详情路径不符: {rtype}/{rid} -> {rel!r}")
            detail_path = root / detail_rel(rtype, rid)
            if not detail_path.is_file():
                errors.append(f"详情文件缺失: {detail_rel(rtype, rid)}")
                continue
            try:
                detail = read_json(detail_path)
            except SaverError as exc:
                errors.append(str(exc))
                continue
            if not isinstance(detail, dict):
                errors.append(f"详情不是对象: {detail_rel(rtype, rid)}")
                continue
            if detail.get("schema") != SCHEMA:
                errors.append(f"详情 schema 不匹配: {detail_rel(rtype, rid)}")
            if detail.get("type") != rtype or str(detail.get("id")) != rid:
                errors.append(f"详情 type/id 不匹配: {detail_rel(rtype, rid)}")
            _check_ref(root, detail.get("raw"), f"{rtype}/{rid}.raw", errors)
            _check_ref(root, detail.get("comments"), f"{rtype}/{rid}.comments", errors)
            _verify_comments(root, detail.get("comments"), rtype, rid, errors)
            _check_ref(root, detail.get("cover"), f"{rtype}/{rid}.cover", errors)
            for image in detail.get("images") or []:
                _check_ref(root, image, f"{rtype}/{rid}.image", errors)
            for part in detail.get("parts") or []:
                if not isinstance(part, dict):
                    continue
                video = part.get("video")
                if isinstance(video, dict):
                    _check_ref(root, video.get("path"), f"{rtype}/{rid}.video", errors, video.get("size"))
                _check_ref(root, part.get("danmaku"), f"{rtype}/{rid}.danmaku", errors)
                _verify_danmaku(root, part.get("danmaku"), rtype, rid, part.get("index"), errors)
                scenes = part.get("scenes")
                if isinstance(scenes, dict):
                    _check_ref(root, scenes.get("sprite"), f"{rtype}/{rid}.scenes.sprite", errors)
                    _check_ref(root, scenes.get("vtt"), f"{rtype}/{rid}.scenes.vtt", errors)
            live = detail.get("live")
            if isinstance(live, dict):
                _check_ref(root, live.get("avatar"), f"{rtype}/{rid}.avatar", errors)
                for sess in live.get("sessions") or []:
                    if not isinstance(sess, dict):
                        continue
                    rec = sess.get("recording")
                    if isinstance(rec, dict):
                        _check_ref(root, rec.get("path"), f"{rtype}/{rid}.recording", errors, rec.get("size"))
                    _check_ref(root, sess.get("danmaku"), f"{rtype}/{rid}.session.danmaku", errors)
                    _verify_danmaku(root, sess.get("danmaku"), rtype, rid, sess.get("id"), errors)
            member = detail.get("member")
            if isinstance(member, dict):
                _check_ref(root, member.get("avatar"), f"{rtype}/{rid}.avatar", errors)
        for rid in seen:
            if not (root / detail_rel(rtype, rid)).is_file():
                warnings.append(f"详情缺失已在上面记录: {rtype}/{rid}")
    return {"ok": not errors, "errors": errors, "warnings": warnings}


def legacy_layout_detected(root: os.PathLike | str) -> bool:
    """检测旧 acsaver 0.1.5 布局（存在旧 data.js/旧 data/*.js/旧 HTML 且无新 data/index.json）。"""
    root = Path(root)
    if not root.exists():
        return False
    if (root / INDEX_REL).is_file():
        return False
    if (root / "data.js").is_file():
        return True
    data_dir = root / "data"
    if data_dir.is_dir():
        try:
            if any(p.is_file() and p.suffix.lower() == ".js" for p in data_dir.iterdir()):
                return True
        except OSError:
            pass
    try:
        if any(p.is_file() and p.suffix.lower() == ".html" for p in root.iterdir()):
            return True
    except OSError:
        pass
    return False


__all__ = [
    "SCHEMA", "SAVER_TYPES", "MEDIA_ROOTS", "INDEX_REL", "shard_rel", "detail_rel",
    "comments_rel", "danmaku_rel", "root_lock", "atomic_write_bytes", "atomic_write_text",
    "atomic_write_json", "read_json", "ensure_layout", "load_index", "load_shard",
    "item_summary", "write_detail", "rebuild_index", "verify", "legacy_layout_detected",
]
