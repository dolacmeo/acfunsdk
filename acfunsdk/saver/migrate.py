# coding=utf-8
"""旧 acsaver 0.1.5 保存库 → 新布局/新契约 JSON 的迁移工具。"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import time
from pathlib import Path
from typing import Any

import filetype

from . import library
from .errors import SaverError
from .sanitize import content_to_html, sanitize_html

LEGACY_TYPES = ("video", "bangumi", "article", "moment", "live", "member")
IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp"}
VIDEO_EXTS = {".mp4", ".flv", ".mkv", ".ts", ".m4v"}


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _strip_js_comments(text: str) -> str:
    out: list[str] = []
    i = 0
    n = len(text)
    quote: str | None = None
    while i < n:
        ch = text[i]
        if quote:
            out.append(ch)
            if ch == "\\" and i + 1 < n:
                out.append(text[i + 1])
                i += 2
                continue
            if ch == quote:
                quote = None
            i += 1
            continue
        if ch in ("'", "\""):
            quote = ch
            out.append(ch)
            i += 1
            continue
        if ch == "/" and i + 1 < n and text[i + 1] == "/":
            j = text.find("\n", i + 2)
            i = n if j == -1 else j
            continue
        if ch == "/" and i + 1 < n and text[i + 1] == "*":
            j = text.find("*/", i + 2)
            i = n if j == -1 else j + 2
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def _extract_object_literal(text: str) -> str | None:
    start = text.find("{")
    if start < 0:
        return None
    depth = 0
    quote: str | None = None
    i = start
    while i < len(text):
        ch = text[i]
        if quote:
            if ch == "\\":
                i += 2
                continue
            if ch == quote:
                quote = None
        elif ch in ("'", "\""):
            quote = ch
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return text[start:i + 1]
        i += 1
    return None


def parse_js_object(path: Path) -> Any:
    """读取旧 data.js/LOADED 对象字面量；不执行 JS。"""
    text = path.read_text(encoding="utf-8", errors="replace")
    text = _strip_js_comments(text)
    literal = _extract_object_literal(text)
    if literal is None:
        raise SaverError(f"无法提取 JS 对象: {path}")
    literal = re.sub(r",\s*([}\]])", r"\1", literal)
    return json.loads(literal)


def _collect_index_entries(data: Any) -> list[dict]:
    entries: list[dict] = []
    if isinstance(data, dict):
        if isinstance(data.get("items"), list):
            for item in data["items"]:
                if isinstance(item, dict):
                    entries.append(item)
            return entries
        for key, value in data.items():
            if key in LEGACY_TYPES:
                if isinstance(value, list):
                    for item in value:
                        if isinstance(item, dict):
                            entries.append(dict(item, type=item.get("type") or key))
                elif isinstance(value, dict):
                    for rid, item in value.items():
                        if isinstance(item, dict):
                            entries.append(dict(item, type=item.get("type") or key, id=item.get("id") or rid))
        if entries:
            return entries
        for rid, item in data.items():
            if isinstance(item, dict) and item.get("type"):
                entries.append(dict(item, id=item.get("id") or rid))
    return entries


def load_legacy_index(old_root: Path) -> tuple[list[dict], list[str]]:
    entries: list[dict] = []
    warnings: list[str] = []
    candidates = [old_root / "data.js"]
    data_dir = old_root / "data"
    if data_dir.is_dir():
        candidates.extend(sorted(data_dir.glob("*.js")))
    for path in candidates:
        if not path.is_file():
            continue
        try:
            entries.extend(_collect_index_entries(parse_js_object(path)))
        except Exception as exc:  # noqa: BLE001
            warnings.append(f"解析旧索引失败 {path.name}: {exc}")
    return entries, warnings


def _pick_title(raw: dict, entry: dict, rtype: str, rid: str) -> str:
    for src in (entry, raw):
        if not isinstance(src, dict):
            continue
        for key in ("title", "contentTitle", "bangumiTitle", "name", "userName", "caption"):
            value = src.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
    return f"{rtype}-{rid}"


def _pick_up(raw: dict, entry: dict) -> dict | None:
    for src in (entry, raw):
        if not isinstance(src, dict):
            continue
        user = src.get("user") if isinstance(src.get("user"), dict) else None
        if user:
            uid = user.get("id") or user.get("uid")
            name = user.get("name") or user.get("userName") or ""
            if uid is not None:
                up = {"uid": uid, "name": str(name)}
                for key, raw_key in (("contribute_count", "contributeCount"), ("following_count", "followingCount"), ("fan_count", "fanCount")):
                    value = user.get(raw_key)
                    if value is not None:
                        try:
                            up[key] = int(value)
                        except (TypeError, ValueError):
                            pass
                return up
        for key in ("up", "author"):
            val = src.get(key)
            if isinstance(val, dict) and (val.get("uid") is not None or val.get("id") is not None):
                return {"uid": val.get("uid", val.get("id")), "name": str(val.get("name") or "")}
    return None


def _default_url(rtype: str, rid: str) -> str:
    if rtype == "video":
        return f"https://www.acfun.cn/v/ac{rid}"
    if rtype == "bangumi":
        return f"https://www.acfun.cn/bangumi/aa{rid}"
    if rtype == "article":
        return f"https://www.acfun.cn/a/ac{rid}"
    if rtype == "moment":
        return f"https://www.acfun.cn/moment/am{rid}"
    if rtype == "live":
        return f"https://live.acfun.cn/live/{rid}"
    if rtype == "member":
        return f"https://www.acfun.cn/u/{rid}"
    return ""


def _detect_ext(path: Path, data: bytes | None = None) -> str:
    if data is None:
        try:
            data = path.read_bytes()[:8192]
        except OSError:
            data = b""
    kind = filetype.guess(data) if data else None
    if kind is not None and kind.extension:
        return "." + kind.extension
    suffix = path.suffix.lower()
    return suffix if suffix and suffix not in ("._",) else ".bin"


def _normalize_legacy_media_name(name: str) -> str:
    lower = name.lower()
    if lower.startswith("cover.") and lower.endswith("._"):
        return "cover" + lower[lower.rfind("."):].replace("._", "")
    return name


class Migrator:
    def __init__(self, old_root: Path, new_root: Path, *, move: bool = False,
                 dry_run: bool = False, force: bool = False):
        self.old_root = old_root.resolve()
        self.new_root = new_root.resolve()
        self.move = move
        self.dry_run = dry_run
        self.force = force
        self.report: dict = {
            "migrated": 0, "skipped": 0, "missing": 0, "conflicts": 0,
            "unknown": [], "warnings": [], "items": [],
        }
        self._copied_sources: list[Path] = []
        self._index: dict[tuple[str, str], dict] = {}

    def _add_item(self, rtype: str, rid: str, status: str, **extra) -> None:
        self.report["items"].append({"type": rtype, "id": rid, "status": status, **extra})

    def _find_raw(self, old_item: Path) -> tuple[Path | None, dict]:
        data_dir = old_item / "data"
        candidates: list[Path] = []
        if data_dir.is_dir():
            candidates.extend(sorted(data_dir.glob("*.json")))
        candidates = [p for p in candidates if not p.name.endswith((".comments.json", ".danmaku.json"))]
        for path in candidates:
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if isinstance(data, dict):
                return path, data
        return None, {}

    def _copy_file(self, src: Path, dst: Path, *, rename: str | None = None) -> str:
        """复制文件；返回 copied/skipped/conflict。"""
        if rename:
            dst = dst.with_name(rename)
        if src.is_dir():
            return "skipped"
        src_hash = _sha256_file(src)
        if dst.exists():
            if dst.is_file() and _sha256_file(dst) == src_hash:
                if not self.dry_run:
                    self._copied_sources.append(src)
                return "skipped"
            if not self.force:
                return "conflict"
        if self.dry_run:
            return "copied"
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        if dst.name == src.name or rename:
            self._copied_sources.append(src)
        return "copied"

    def _copy_item_tree(self, rtype: str, rid: str, old_item: Path) -> tuple[dict, str | None]:
        """复制旧条目目录，返回 (路径映射, 状态)。"""
        new_item = self.new_root / rtype / rid
        mapping: dict[str, str] = {}
        copied_any = False
        skipped_any = False
        conflict_any = False
        for src in sorted(old_item.rglob("*")):
            if not src.is_file():
                continue
            if src.suffix.lower() in (".js", ".html", ".htm"):
                continue
            rel = src.relative_to(old_item)
            name = src.name
            rename = None
            if name.lower().endswith("._") and name.lower().startswith("cover"):
                ext = _detect_ext(src)
                rename = "cover" + ext
            dst = new_item / rel
            status = self._copy_file(src, dst, rename=rename)
            if status == "conflict":
                conflict_any = True
            elif status == "copied":
                copied_any = True
            elif status == "skipped":
                skipped_any = True
            final = (dst.with_name(rename) if rename else dst)
            if not self.dry_run and final.exists():
                mapping[rel.as_posix()] = final.relative_to(self.new_root).as_posix()
            elif self.dry_run:
                mapping[rel.as_posix()] = final.relative_to(self.new_root).as_posix()
        # 旧 member/<uid>_avatar 形式
        if rtype == "member":
            legacy_avatar = self.old_root / "member" / f"{rid}_avatar"
            if legacy_avatar.is_file():
                ext = _detect_ext(legacy_avatar)
                dst = new_item / f"avatar{ext}"
                status = self._copy_file(legacy_avatar, dst)
                if status == "conflict":
                    conflict_any = True
                elif status == "copied":
                    copied_any = True
                elif status == "skipped":
                    skipped_any = True
                mapping["avatar"] = dst.relative_to(self.new_root).as_posix()
        if conflict_any:
            overall = "conflict"
        elif copied_any:
            overall = "copied"
        elif skipped_any:
            overall = "skipped"
        else:
            overall = "copied"
        return mapping, overall

    def _convert_comments(self, rtype: str, rid: str, old_item: Path, mapping: dict[str, str]) -> str | None:
        for src in sorted(old_item.rglob("*.json")):
            if "comment" not in src.name.lower():
                continue
            try:
                data = json.loads(src.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if not isinstance(data, dict):
                continue
            if data.get("schema") == library.SCHEMA and "root" in data:
                rel = library.comments_rel(rtype, rid)
                if not self.dry_run:
                    library.atomic_write_json(self.new_root / rel, data)
                return rel
            hot = data.get("hotComments") or data.get("hot") or []
            root = data.get("rootComments") or data.get("root") or []
            sub_map = data.get("subCommentsMap") or data.get("sub") or {}
            def conv(c: Any) -> dict | None:
                if not isinstance(c, dict):
                    return None
                content = c.get("content") or ""
                html_raw = c.get("contentHtml") or content_to_html(str(content))
                return {
                    "id": str(c.get("commentId", c.get("id", ""))),
                    "parent_id": str(c.get("parentId")) if c.get("parentId") not in (None, "", 0, "0") else None,
                    "user": {"uid": c.get("userId"), "name": str(c.get("userName") or ""), "avatar": None},
                    "content": str(content),
                    "html": sanitize_html(str(html_raw)),
                    "time": int((c.get("postTime") or c.get("time") or 0) // (1000 if int(c.get("postTime") or 0) > 10_000_000_000 else 1)),
                    "like_count": int(c.get("likeCount") or 0),
                    "reply_count": int(c.get("replyCount") or c.get("subCommentCount") or 0),
                }
            new_hot = [x for x in (conv(c) for c in hot) if x]
            new_root_list = [x for x in (conv(c) for c in root) if x]
            new_sub: dict[str, list[dict]] = {}
            for key, value in (sub_map.items() if isinstance(sub_map, dict) else []):
                items = value.get("subComments") if isinstance(value, dict) else value
                if not isinstance(items, list):
                    continue
                new_sub[str(key)] = [x for x in (conv(c) for c in items) if x]
            out = {"schema": library.SCHEMA, "type": rtype, "id": rid,
                   "total": len(new_root_list) + sum(len(v) for v in new_sub.values()),
                   "hot": new_hot, "root": new_root_list, "sub": new_sub}
            rel = library.comments_rel(rtype, rid)
            if not self.dry_run:
                library.atomic_write_json(self.new_root / rel, out)
            return rel
        return None

    def _convert_danmaku(self, rtype: str, rid: str, old_item: Path, mapping: dict[str, str]) -> dict[str, str]:
        out: dict[str, str] = {}
        for src in sorted(old_item.rglob("*.json")):
            if "danmaku" not in src.name.lower():
                continue
            try:
                data = json.loads(src.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            part: int | str = 0
            if rtype == "live":
                part = src.name.split(".danmaku")[0]
            else:
                base_name = src.name
                if base_name.endswith(".danmaku.json"):
                    base_name = base_name[:-len(".danmaku.json")]
                else:
                    base_name = src.stem
                m = re.search(r"[._-](\d+)$", base_name)
                if m:
                    part = int(m.group(1))
            if isinstance(data, dict) and isinstance(data.get("items"), list):
                items = data["items"]
            elif isinstance(data, list):
                items = data
            elif isinstance(data, dict) and isinstance(data.get("danmakus"), list):
                items = data["danmakus"]
            else:
                continue
            norm = []
            for item in items:
                if not isinstance(item, dict):
                    continue
                norm.append({
                    "time_ms": int(item.get("time_ms", item.get("position", 0)) or 0),
                    "mode": int(item.get("mode", 1) or 1),
                    "color": int(item.get("color", 16777215) or 16777215),
                    "size": int(item.get("size", 25) or 25),
                    "text": str(item.get("text", item.get("body", "")) or ""),
                })
            rel = library.danmaku_rel(rtype, rid, part)
            if not self.dry_run:
                library.atomic_write_json(self.new_root / rel, {"schema": library.SCHEMA, "type": rtype,
                                                               "id": rid, "part": part, "items": norm})
            out[str(part)] = rel
        return out

    def _build_detail(self, rtype: str, rid: str, entry: dict, raw: dict, raw_rel: str | None,
                      mapping: dict[str, str], comments_rel: str | None, danmaku_map: dict[str, str],
                      existing: dict | None = None) -> dict:
        media_files = []
        for rel in mapping.values():
            if Path(rel).suffix.lower() in IMAGE_EXTS:
                media_files.append(rel)
        cover = None
        for rel in mapping.values():
            name = Path(rel).name.lower()
            if name.startswith("cover."):
                cover = rel
                break
        if cover is None:
            cover = next((x for x in media_files if "/cover" in x.lower()), None)
        detail: dict = {
            "schema": library.SCHEMA,
            "type": rtype,
            "id": rid,
            "saved_at": int(entry.get("savedAt") or entry.get("saved_at") or (existing or {}).get("saved_at") or time.time()),
            "title": _pick_title(raw, entry, rtype, rid),
            "url": str(entry.get("url") or entry.get("referer") or _default_url(rtype, rid)),
            "status": "ok",
            "raw": raw_rel,
            "comments": comments_rel,
            "cover": cover,
            "members": {},
        }
        up = _pick_up(raw, entry)
        if up:
            detail["up"] = up
            detail["members"] = {str(up["uid"]): {"name": up["name"], "avatar": None}}
        if rtype in ("video", "bangumi"):
            parts = []
            videos = [rel for rel in mapping.values() if Path(rel).suffix.lower() in VIDEO_EXTS]
            if videos:
                for idx, rel in enumerate(sorted(videos)):
                    stem = Path(rel).stem
                    part = {"index": idx, "id": stem.split("_")[0], "title": stem,
                            "duration_ms": 0, "status": "ok", "error": None,
                            "video": {"path": rel, "mime": "video/mp4",
                                      "size": (self.new_root / rel).stat().st_size if (self.new_root / rel).is_file() else 0,
                                      "quality": "unknown", "width": None, "height": None},
                            "danmaku": None, "scenes": None}
                    drel = danmaku_map.get(str(idx)) or (list(danmaku_map.values())[idx] if idx < len(danmaku_map) else None)
                    if drel:
                        part["danmaku"] = drel
                    parts.append(part)
            else:
                parts.append({"index": 0, "id": rid, "title": "P1", "duration_ms": 0,
                              "status": "partial", "error": "未找到视频文件",
                              "video": None, "danmaku": danmaku_map.get("0"), "scenes": None})
                detail["status"] = "partial"
            detail["parts"] = parts
            detail["meta"] = {
                "description": str(raw.get("description") or raw.get("bangumiDesc") or ""),
                "tags": list(raw.get("tagList") or raw.get("tags") or []),
                "publish_time": int((raw.get("createTimeMillis") or raw.get("createTime") or 0) // 1000) if int(raw.get("createTimeMillis") or raw.get("createTime") or 0) > 10_000_000_000 else int(raw.get("createTimeMillis") or raw.get("createTime") or 0),
                "duration_ms": 0,
                "view_count": int(raw.get("viewCount") or raw.get("playCount") or 0),
                "like_count": int(raw.get("likeCount") or raw.get("bangumiLikeCount") or 0),
                "comment_count": int(raw.get("commentCountRealValue") or raw.get("commentCount") or 0),
                "channel": raw.get("channel") if isinstance(raw.get("channel"), dict) else None,
            }
        elif rtype in ("article", "moment"):
            text = raw.get("content") or raw.get("contentHtml") or raw.get("replaceUbbText") or raw.get("ubbContent") or ""
            html = content_to_html(str(text))
            detail["content"] = {"format": "html", "html": html,
                                 "text": re.sub(r"<[^>]*>", "", html).strip()}
            detail["images"] = [x for x in media_files if not Path(x).name.lower().startswith("cover.")]
            detail["meta"] = {"publish_time": 0, "tags": [], "view_count": int(raw.get("viewCount") or 0),
                              "channel": raw.get("channel") if isinstance(raw.get("channel"), dict) else None,
                              "realm": raw.get("realm") if isinstance(raw.get("realm"), dict) else None}
        elif rtype == "live":
            sessions = []
            recordings = [rel for rel in mapping.values() if Path(rel).suffix.lower() in VIDEO_EXTS]
            for rel in sorted(recordings):
                sid = Path(rel).stem
                drel = danmaku_map.get(sid)
                if drel is None:
                    for key, value in danmaku_map.items():
                        if key and (key == sid or key in sid or sid.endswith(key)):
                            drel = value
                            break
                sessions.append({"id": sid, "title": sid, "start_time": 0, "end_time": 0,
                                 "status": "ok", "error": None,
                                 "recording": {"path": rel, "mime": "video/mp4",
                                               "size": (self.new_root / rel).stat().st_size if (self.new_root / rel).is_file() else 0},
                                 "danmaku": drel})
            detail["live"] = {"uid": int(rid) if rid.isdigit() else rid,
                              "name": detail.get("title", ""), "avatar": None, "sessions": sessions}
            detail["cover"] = cover
        elif rtype == "member":
            avatar = None
            for rel in mapping.values():
                if Path(rel).name.lower().startswith("avatar."):
                    avatar = rel
                    break
            if avatar is None:
                avatar = next((x for x in media_files if "avatar" in x.lower()), None)
            detail["member"] = {"uid": int(rid) if rid.isdigit() else rid,
                                "name": detail.get("title", ""), "avatar": avatar,
                                "signature": str(raw.get("signature") or raw.get("userSignature") or ""),
                                "profile": {}}
            detail["contributions"] = {"video": [], "article": [], "album": [], "complete": False}
            detail["cover"] = avatar
            if detail.get("up") is None:
                detail["up"] = {"uid": detail["member"]["uid"], "name": detail["member"]["name"]}
        return detail

    def run(self) -> dict:
        if self.old_root == self.new_root or self.old_root in self.new_root.parents:
            raise SaverError("new_root 不能等于或位于 old_root 内（不支持就地迁移）")
        if not self.old_root.is_dir():
            raise SaverError(f"旧保存库不存在: {self.old_root}")
        entries, warnings = load_legacy_index(self.old_root)
        self.report["warnings"].extend(warnings)
        for entry in entries:
            rtype = str(entry.get("type") or "")
            rid = str(entry.get("id") or entry.get("resourceId") or entry.get("rid") or "")
            if rtype in LEGACY_TYPES and rid:
                self._index[(rtype, rid)] = entry
        lock = library.root_lock(self.new_root) if not self.dry_run else None
        rebuild_report = None
        if lock is not None:
            lock.__enter__()
        try:
            if not self.dry_run:
                self.new_root.mkdir(parents=True, exist_ok=True)
                library.ensure_layout(self.new_root)
            for rtype in LEGACY_TYPES:
                type_dir = self.old_root / rtype
                if not type_dir.is_dir():
                    continue
                for old_item in sorted(p for p in type_dir.iterdir() if p.is_dir()):
                    rid = old_item.name
                    entry = self._index.get((rtype, rid), {})
                    raw_path, raw = self._find_raw(old_item)
                    mapping, status = self._copy_item_tree(rtype, rid, old_item)
                    if status == "conflict":
                        self.report["conflicts"] += 1
                        self._add_item(rtype, rid, "conflict")
                        continue
                    comments_rel = self._convert_comments(rtype, rid, old_item, mapping)
                    danmaku_map = self._convert_danmaku(rtype, rid, old_item, mapping)
                    raw_rel = None
                    if raw_path is not None:
                        try:
                            raw_rel = mapping.get(raw_path.relative_to(old_item).as_posix())
                        except ValueError:
                            raw_rel = None
                    existing = None
                    if not self.dry_run:
                        try:
                            existing = library.read_json(self.new_root / library.detail_rel(rtype, rid))
                        except SaverError:
                            existing = None
                    if existing is None and status == "skipped":
                        # 目标目录已有同名文件但缺少详情：仍生成详情
                        status = "copied"
                    detail = self._build_detail(rtype, rid, entry, raw, raw_rel, mapping, comments_rel,
                                                danmaku_map, existing if isinstance(existing, dict) else None)
                    if not self.dry_run:
                        library.write_detail(self.new_root, detail)
                    if raw_path is None and not mapping:
                        self.report["missing"] += 1
                    if status == "skipped" and isinstance(existing, dict):
                        self.report["skipped"] += 1
                        self._add_item(rtype, rid, "skipped", detail=library.detail_rel(rtype, rid))
                    else:
                        self.report["migrated"] += 1
                        self._add_item(rtype, rid, "migrated", detail=library.detail_rel(rtype, rid))
            if not self.dry_run:
                rebuild_report = library.rebuild_index(self.new_root)
                if not rebuild_report.get("ok"):
                    self.report["warnings"].extend(rebuild_report.get("errors") or [])
                marker = self.new_root / ".saver-migrated"
                marker.write_text(json.dumps({"version": 1, "at": int(time.time())}, ensure_ascii=False) + "\n", encoding="utf-8")
        finally:
            if lock is not None:
                lock.__exit__(None, None, None)
        can_move = (
            self.move and not self.dry_run
            and self.report["conflicts"] == 0
            and self.report["missing"] == 0
            and (rebuild_report is None or rebuild_report.get("ok"))
            and not any("失败" in str(w) for w in self.report["warnings"])
        )
        if can_move:
            for src in self._copied_sources:
                try:
                    if src.is_file():
                        src.unlink()
                except OSError:
                    self.report["warnings"].append(f"删除源文件失败: {src}")
            for legacy_file in [self.old_root / "data.js"]:
                try:
                    if legacy_file.is_file():
                        legacy_file.unlink()
                except OSError:
                    pass
            old_data = self.old_root / "data"
            if old_data.is_dir():
                for js_file in old_data.glob("*.js"):
                    try:
                        js_file.unlink()
                    except OSError:
                        pass
            for folder in sorted((p for p in self.old_root.rglob("*") if p.is_dir()), key=lambda p: len(p.parts), reverse=True):
                try:
                    if not any(folder.iterdir()):
                        folder.rmdir()
                except OSError:
                    pass
        return self.report


def migrate(old_root: os.PathLike | str, new_root: os.PathLike | str, *, move: bool = False,
            dry_run: bool = False, force: bool = False) -> dict:
    return Migrator(Path(old_root), Path(new_root), move=move, dry_run=dry_run, force=force).run()


__all__ = ["migrate", "parse_js_object", "load_legacy_index"]
