# coding=utf-8
"""SaverBase：各类型 Saver 的公共读写/媒体/评论/弹幕/索引逻辑。"""
from __future__ import annotations

import functools
import os
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from . import library
from .avatars import comment_avatar_thumb_url, find_member_avatar
from .download import (build_scenes, danmaku_to_contract, download_media, ensure_ffmpeg)
from .errors import FfmpegNotFoundError, SaverError, SavePartialError
from .sanitize import content_to_html, sanitize_html


def _jsonable(value: Any) -> Any:
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, dict):
        return {str(k): _jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(v) for v in value]
    return str(value)


def _first(data: dict, *keys: str, default=None):
    for key in keys:
        if isinstance(data, dict) and key in data and data[key] not in (None, ""):
            return data[key]
    return default


def _to_int(value: Any, default: int = 0) -> int:
    try:
        if isinstance(value, bool):
            return int(value)
        return int(float(value))
    except (TypeError, ValueError):
        return default


def _normalize_time(value: Any) -> int:
    ts = _to_int(value, 0)
    if ts > 10_000_000_000:
        ts //= 1000
    return ts


def locked_save(method):
    """给 save_all/record_session 等顶层写操作加保存根目录写锁（可重入）。"""
    @functools.wraps(method)
    def wrapper(self, *args, **kwargs):
        with library.root_lock(self.root):
            return method(self, *args, **kwargs)
    return wrapper


def _tag_names(value: Any) -> list[str]:
    """把 tagList（字符串或 {name,id} 对象）规范为标签名列表。"""
    out: list[str] = []
    if not isinstance(value, (list, tuple)):
        return out
    for item in value:
        if isinstance(item, dict):
            name = item.get("name") or item.get("tagName") or item.get("title")
            if name:
                out.append(str(name))
        elif isinstance(item, str) and item:
            out.append(item)
    return out


class SaverBase:
    """单条内容的保存器基类。"""

    rtype = ""

    def __init__(self, saver, obj: Any):
        self.saver = saver
        self.acer = saver.acer
        self.root: Path = saver.root
        self.config = saver.config
        self.obj = obj
        self.id = str(getattr(obj, "resource_id", None) or getattr(obj, "uid", None) or "")
        self.warnings: list[str] = []
        self.members: dict[str, dict] = {}

    # ---- 基本信息 ----
    @property
    def title(self) -> str:
        value = getattr(self.obj, "title", "")
        return str(value or "")

    @property
    def referer(self) -> str:
        value = getattr(self.obj, "referer", "")
        return str(value or "")

    @property
    def raw_data(self) -> dict:
        value = getattr(self.obj, "raw_data", None)
        return value if isinstance(value, dict) else {}

    def media_dir(self) -> Path:
        path = self.root / self.rtype / self.id
        path.mkdir(parents=True, exist_ok=True)
        return path

    def raw_dir(self) -> Path:
        path = self.media_dir() / "data"
        path.mkdir(parents=True, exist_ok=True)
        return path

    def rel(self, path: os.PathLike | str) -> str:
        return Path(path).relative_to(self.root).as_posix()

    # ---- 写入 ----
    def save_raw(self, raw: Any) -> str | None:
        if raw is None:
            return None
        path = self.raw_dir() / "raw.json"
        library.atomic_write_json(path, _jsonable(raw))
        return self.rel(path)

    def save_image(self, url: str | None, name: str, *, force: bool = False,
                   headers: dict | None = None) -> str | None:
        if not url:
            return None
        try:
            path, _mime, _size = download_media(
                self.acer, str(url), self.media_dir() / name, force=force,
                timeout=self.config.timeout, headers=headers, retries=self.config.retries,
            )
            return self.rel(path)
        except Exception as exc:  # noqa: BLE001
            self.warnings.append(f"图片保存失败 {url}: {exc}")
            return None

    def save_member_avatar(self, uid: Any, url: str | None, *, force: bool = False,
                           warn: bool = True) -> str | None:
        if uid is None or not url:
            return None
        try:
            path, _mime, _size = download_media(
                self.acer, str(url), self.root / "member" / str(uid) / "avatar",
                force=force, timeout=self.config.timeout, retries=self.config.retries,
            )
            return self.rel(path)
        except Exception as exc:  # noqa: BLE001
            if warn:
                self.warnings.append(f"头像保存失败 {url}: {exc}")
            return None

    def add_member(self, uid: Any, name: str = "", avatar: str | None = None) -> None:
        if uid is None:
            return
        self.members[str(uid)] = {"name": str(name or ""), "avatar": avatar}

    # ---- 评论 ----
    def _comment_entry(self, data: dict, parent_id: str | None = None) -> dict:
        content = data.get("content") or data.get("contentText") or ""
        if content:
            html = content_to_html(str(content))
        else:
            html_raw = data.get("contentHtml") or data.get("html") or ""
            html = sanitize_html(str(html_raw))
        user_id = data.get("userId", data.get("user", {}).get("id") if isinstance(data.get("user"), dict) else None)
        user_name = data.get("userName") or data.get("name") or ""
        if isinstance(data.get("user"), dict):
            user_name = user_name or data["user"].get("name", "")
        pid = data.get("parentId", data.get("rootCommentId", data.get("replyToCommentId", parent_id)))
        pid_str = str(pid) if pid not in (None, "", 0, "0") else None
        user_entry: dict = {"uid": user_id, "name": str(user_name), "avatar": None}
        head_info = data.get("userHeadImgInfo")
        if isinstance(head_info, dict):
            avatar_url = head_info.get("thumbnailImageCdnUrl") or head_info.get("imageCdnUrl")
            if isinstance(avatar_url, str) and avatar_url:
                user_entry["avatar_url"] = avatar_url
        frame_id = _to_int(data.get("avatarFrame", 0))
        if frame_id > 0:
            user_entry["avatar_frame"] = frame_id
        frame_url = self._frame_url_from(data)
        if frame_url:
            user_entry["avatar_frame_url"] = frame_url
        entry: dict = {
            "id": str(data.get("commentId", data.get("id", ""))),
            "parent_id": pid_str,
            "user": user_entry,
            "content": str(content),
            "html": html,
            "time": _normalize_time(data.get("timestamp", data.get("postTime", data.get("time", 0)))),
            "like_count": _to_int(data.get("likeCount", 0)),
            "reply_count": _to_int(data.get("replyCount", data.get("subCommentCount", 0))),
        }
        floor = _to_int(data.get("floor", 0))
        if floor > 0:
            entry["floor"] = floor
        device_model = str(data.get("deviceModel") or "")
        if device_model:
            entry["device_model"] = device_model
        name_color = _to_int(data.get("nameColor", 0))
        if name_color > 0:
            entry["name_color"] = name_color
        reply_to = data.get("replyTo", 0)
        if reply_to not in (None, "", 0, "0"):
            entry["reply_to_uid"] = str(reply_to)
        reply_to_name = str(data.get("replyToUserName") or "")
        if reply_to_name:
            entry["reply_to_name"] = reply_to_name
        return entry

    @staticmethod
    def _frame_url_from(data: dict) -> str | None:
        """从评论/用户数据取头像框图片 URL（PC 优先，其次通用信息，最后移动端）。"""
        def _http(value: Any) -> str | None:
            return value if isinstance(value, str) and value.startswith(("http://", "https://")) else None

        for key in ("avatarFramePcImg", "avatarFrameUrl"):
            url = _http(data.get(key))
            if url:
                return url
        info = data.get("avatarFrameImgInfo")
        if isinstance(info, dict):
            thumb = info.get("thumbnailImage")
            if isinstance(thumb, dict):
                urls = thumb.get("cdnUrls")
                if isinstance(urls, list) and urls and isinstance(urls[0], dict):
                    url = _http(urls[0].get("url"))
                    if url:
                        return url
            url = _http(info.get("thumbnailImageCdnUrl"))
            if url:
                return url
        return _http(data.get("avatarFrameMobileImg"))

    def load_comments(self, obj: Any | None = None):
        obj = self.obj if obj is None else obj
        fn = getattr(obj, "comment", None)
        if not callable(fn):
            return None
        try:
            comments = fn()
        except Exception as exc:  # noqa: BLE001
            self.warnings.append(f"评论加载失败: {exc}")
            return None
        getter = getattr(comments, "get_all_comments", None)
        if callable(getter):
            try:
                getter()
            except Exception as exc:  # noqa: BLE001
                self.warnings.append(f"评论拉取失败: {exc}")
        return comments

    def save_comments(self, comments: Any, *, force: bool = False) -> str | None:
        if comments is None:
            return None
        hot_raw = list(getattr(comments, "hot_comments", None) or [])
        root_raw = list(getattr(comments, "root_comments", None) or [])
        sub_raw = getattr(comments, "sub_comments", None) or {}
        if not hot_raw and not root_raw and not sub_raw:
            return None
        hot = [self._comment_entry(x) for x in hot_raw if isinstance(x, dict)]
        root = [self._comment_entry(x) for x in root_raw if isinstance(x, dict)]
        sub: dict[str, list[dict]] = {}
        for key, value in (sub_raw.items() if isinstance(sub_raw, dict) else []):
            if isinstance(value, dict):
                items = value.get("subComments") or value.get("items") or []
            elif isinstance(value, list):
                items = value
            else:
                items = []
            entries = [self._comment_entry(x, parent_id=str(key)) for x in items if isinstance(x, dict)]
            if entries:
                sub[str(key)] = entries
        total = getattr(comments, "total", None)
        if not isinstance(total, int) or total <= 0:
            total = len(root) + sum(len(v) for v in sub.values())
        if getattr(self.config, "include_comment_avatars", False):
            all_entries = [*hot, *root, *(x for items in sub.values() for x in items)]
            self._save_comment_avatars(all_entries)
        data = {"schema": library.SCHEMA, "type": self.rtype, "id": self.id,
                "total": total, "hot": hot, "root": root, "sub": sub}
        rel = library.comments_rel(self.rtype, self.id)
        library.atomic_write_json(self.root / rel, data)
        return rel

    def _save_comment_avatars(self, entries: list[dict]) -> None:
        """保存评论时顺带把评论用户头像下载为本地 80x80 缩略图，并写入 user.avatar。

        - 已存在的 member/<uid>/avatar.* 直接复用（旧库/重复保存不重复下载）；
        - 并发下载（最多 8 路），单条失败不阻塞评论保存，失败汇总为一条 warning；
        - 保留 avatar_url 原字段，前端可在本地头像缺失时做在线兜底。
        """
        wanted: dict[str, str] = {}
        for entry in entries:
            user = entry.get("user") if isinstance(entry, dict) else None
            if not isinstance(user, dict) or user.get("avatar"):
                continue
            uid = user.get("uid")
            url = user.get("avatar_url")
            if uid is None or str(uid) == "" or not isinstance(url, str) or not url:
                continue
            wanted.setdefault(str(uid), url)
        if not wanted:
            return
        results: dict[str, str | None] = {}
        todo: dict[str, str] = {}
        for uid, url in wanted.items():
            existing = find_member_avatar(self.root, uid)
            if existing:
                results[uid] = existing
            else:
                todo[uid] = url
        failed = 0
        if todo:
            def worker(item: tuple[str, str]) -> tuple[str, str | None]:
                uid, url = item
                return uid, self.save_member_avatar(
                    uid, comment_avatar_thumb_url(url), warn=False)

            pool_size = max(1, min(8, len(todo)))
            with ThreadPoolExecutor(max_workers=pool_size) as pool:
                for uid, rel in pool.map(worker, todo.items()):
                    results[uid] = rel
                    if not rel:
                        failed += 1
        if failed:
            self.warnings.append(f"评论头像保存失败 {failed}/{len(wanted)} 个")
        for entry in entries:
            user = entry.get("user") if isinstance(entry, dict) else None
            if not isinstance(user, dict):
                continue
            rel = results.get(str(user.get("uid")))
            if rel and not user.get("avatar"):
                user["avatar"] = rel

    def _raw_user_avatar_url(self) -> str | None:
        """从 raw 用户对象取作者头像 URL（headUrl / userHeadImgInfo 缩略图）。

        注意：raw.user.avatarImage 是头像框（avatarFramePcImg），不是头像本身，不使用。
        """
        raw = self.raw_data
        data_raw = raw.get("data")
        data: dict = data_raw if isinstance(data_raw, dict) else {}
        user_raw = raw.get("user")
        user: Any = user_raw if isinstance(user_raw, dict) else None
        if user is None:
            nested = data.get("user")
            if isinstance(nested, dict):
                user = nested
        if not isinstance(user, dict):
            return None
        candidates: list[Any] = [user.get("headUrl"), user.get("avatarUrl"), user.get("avatar_url")]
        head = user.get("userHeadImgInfo")
        if isinstance(head, dict):
            candidates.append(head.get("thumbnailImageCdnUrl"))
            thumb = head.get("thumbnailImage")
            if isinstance(thumb, dict):
                urls = thumb.get("cdnUrls")
                if isinstance(urls, list) and urls and isinstance(urls[0], dict):
                    candidates.append(urls[0].get("url"))
        for value in candidates:
            if isinstance(value, str) and value.startswith(("http://", "https://")):
                return value
        return None

    def _save_up_avatar(self, up: dict | None) -> str | None:
        """保存作者/UP 头像到 member/<uid>/avatar.<ext>（按 uid 跨页面共用；已存在则复用）。"""
        if not isinstance(up, dict) or up.get("uid") is None:
            return None
        uid = up.get("uid")
        url = self._raw_user_avatar_url()
        if not url:
            return find_member_avatar(self.root, uid)
        return self.save_member_avatar(uid, url, force=False)

    # ---- 弹幕 ----
    def load_danmaku(self, video_item: Any):
        value = getattr(video_item, "danmaku", None)
        if callable(value):
            value = value()
        if value is None:
            return None
        raw = getattr(value, "danmaku_data", None)
        if raw is None and isinstance(value, list):
            raw = value
        if raw is None:
            return None
        return danmaku_to_contract(list(raw))

    def save_danmaku(self, items: list[dict] | None, part: int | str, *, force: bool = False) -> str | None:
        if items is None:
            return None
        rel = library.danmaku_rel(self.rtype, self.id, part)
        data = {"schema": library.SCHEMA, "type": self.rtype, "id": self.id,
                "part": part, "items": items}
        library.atomic_write_json(self.root / rel, data)
        return rel

    # ---- 视频辅助 ----
    def ensure_ffmpeg(self) -> str:
        return ensure_ffmpeg(self.config.ffmpeg)

    def save_video_part(self, video_item: Any, dest_base: Path, *, force: bool = False):
        from .download import download_m3u8, get_video_stream
        ffmpeg = self.ensure_ffmpeg()
        url, backups, quality = get_video_stream(video_item, self.config.quality)
        dest = dest_base.with_suffix(".mp4")
        download_m3u8(ffmpeg, url, dest, backups=backups, force=force, timeout=None,
                      log_path=self.media_dir() / "download.log")
        qname = str((quality or {}).get("qualityType") or "unknown")
        return dest, quality, qname

    def save_scenes(self, video_item: Any, base_name: str, *, force: bool = False):
        if not self.config.include_scenes:
            return None
        rel_prefix = f"{self.rtype}/{self.id}/{base_name}"
        return build_scenes(self.acer, video_item, self.root, self.media_dir(), base_name,
                            rel_prefix, force=force)

    # ---- 正文图片 ----
    def save_content(self, texts: list[str], *, force: bool = False) -> tuple[str, str, list[str]]:
        """转换正文（HTML/UBB）为安全 HTML，下载正文图片并改写为 /media/ 路径。"""
        import re
        mapping: dict[str, str] = {}
        images: list[str] = []
        counter = 0
        for raw_text in texts:
            raw = str(raw_text or "")
            urls: list[str] = []
            for match in re.finditer(r'<img[^>]+src=["\']([^"\']+)["\']', raw, flags=re.I):
                urls.append(match.group(1).strip())
            for match in re.finditer(r'\[img(?:=[^\]]+)?\](.*?)\[/img\]', raw, flags=re.I | re.S):
                urls.append(match.group(1).strip())
            for url in urls:
                if not url or url in mapping or url.startswith(("/media/", "video/", "article/", "moment/", "bangumi/", "live/", "member/")):
                    continue
                try:
                    path, _mime, _size = download_media(
                        self.acer, url, self.media_dir() / f"img_{counter}", force=force,
                        timeout=self.config.timeout, retries=self.config.retries,
                    )
                    counter += 1
                    rel = self.rel(path)
                    mapping[url] = "/media/" + rel
                    images.append(rel)
                except Exception as exc:  # noqa: BLE001
                    self.warnings.append(f"正文图片保存失败 {url}: {exc}")
        html_parts: list[str] = []
        text_parts: list[str] = []
        from .sanitize import content_to_html, html_to_text
        for raw_text in texts:
            raw = str(raw_text or "")
            for url, local in mapping.items():
                raw = raw.replace(url, local)
            html = content_to_html(raw)
            html_parts.append(html)
            text_parts.append(html_to_text(html))
        return "\n".join(html_parts), "\n".join(text_parts).strip(), images

    # ---- 分 P 保存 ----
    def _load_existing_parts(self) -> dict[int, dict]:
        try:
            detail = library.read_json(self.root / library.detail_rel(self.rtype, self.id))
        except SaverError:
            return {}
        if not isinstance(detail, dict) or not isinstance(detail.get("parts"), list):
            return {}
        out: dict[int, dict] = {}
        for part in detail["parts"]:
            if isinstance(part, dict):
                try:
                    out[int(part.get("index", -1))] = part
                except (TypeError, ValueError):
                    continue
        return out

    def _part_ready(self, part: dict | None) -> bool:
        if not isinstance(part, dict) or part.get("status") != "ok":
            return False
        if self.config.include_video:
            video = part.get("video")
            if not isinstance(video, dict) or not video.get("path"):
                return False
            if not (self.root / str(video["path"])).is_file():
                return False
        if self.config.include_danmaku:
            danmaku = part.get("danmaku")
            if not danmaku or not (self.root / str(danmaku)).is_file():
                return False
        if self.config.include_scenes:
            scenes = part.get("scenes")
            if isinstance(scenes, dict):
                if scenes.get("sprite") and not (self.root / str(scenes["sprite"])).is_file():
                    return False
                if scenes.get("vtt") and not (self.root / str(scenes["vtt"])).is_file():
                    return False
        return True

    def save_parts(self, specs: list[dict], get_video, *, force: bool = False) -> tuple[list[dict], list[dict]]:
        """按分 P 规格保存视频/弹幕/场景图，返回 (parts, result_parts)。"""
        from .download import download_m3u8, get_video_stream
        parts: list[dict] = []
        result_parts: list[dict] = []
        ffmpeg: str | None = None
        existing_parts = self._load_existing_parts()
        need_video_item = (self.config.include_video or self.config.include_danmaku
                           or self.config.include_scenes)
        for spec in specs:
            index = spec["index"]
            vid = str(spec.get("id") or self.id)
            if not force:
                old_part = existing_parts.get(index)
                if self._part_ready(old_part):
                    assert old_part is not None
                    parts.append(old_part)
                    result_parts.append({"index": index, "status": old_part.get("status", "ok"),
                                         "error": old_part.get("error")})
                    continue
            part: dict = {
                "index": index,
                "id": vid,
                "title": str(spec.get("title") or f"P{index + 1}"),
                "duration_ms": int(spec.get("duration_ms") or 0),
                "status": "ok",
                "error": None,
                "video": None,
                "danmaku": None,
                "scenes": None,
            }
            video_item = None
            if need_video_item:
                try:
                    video_item = get_video(index)
                except Exception as exc:  # noqa: BLE001
                    part["status"] = "failed"
                    part["error"] = f"获取分P失败: {exc}"
                    self.warnings.append(f"分P {index} 获取失败: {exc}")
            if video_item is not None:
                if self.config.include_video:
                    if ffmpeg is None:
                        ffmpeg = self.ensure_ffmpeg()
                    try:
                        url, backups, quality = get_video_stream(video_item, self.config.quality)
                        qname = str((quality or {}).get("qualityType") or "unknown")
                        dest = self.media_dir() / f"{vid}_{qname}.mp4"
                        from ..source import AcSource
                        headers = dict(AcSource.header)
                        if self.referer:
                            headers["Referer"] = self.referer
                        download_m3u8(
                            ffmpeg, url, dest, backups=backups, force=force,
                            headers=headers, log_path=self.media_dir() / "download.log",
                        )
                        part["video"] = {
                            "path": self.rel(dest),
                            "mime": "video/mp4",
                            "size": dest.stat().st_size,
                            "quality": qname,
                            "width": int((quality or {}).get("width") or 0) or None,
                            "height": int((quality or {}).get("height") or 0) or None,
                        }
                    except FfmpegNotFoundError:
                        raise
                    except Exception as exc:  # noqa: BLE001
                        part["status"] = "failed"
                        part["error"] = f"视频下载失败: {exc}"
                        self.warnings.append(f"分P {index} 视频下载失败: {exc}")
                if self.config.include_danmaku:
                    try:
                        items = self.load_danmaku(video_item)
                        rel = self.save_danmaku(items, index, force=force)
                        part["danmaku"] = rel
                    except Exception as exc:  # noqa: BLE001
                        self.warnings.append(f"分P {index} 弹幕保存失败: {exc}")
                if self.config.include_scenes:
                    try:
                        part["scenes"] = self.save_scenes(video_item, vid, force=force)
                    except Exception as exc:  # noqa: BLE001
                        self.warnings.append(f"分P {index} 场景图保存失败: {exc}")
            parts.append(part)
            result_parts.append({"index": index, "status": part["status"], "error": part["error"]})
        return parts, result_parts

    # ---- 结果 ----
    def _finalize(self, detail: dict, result_parts: list[dict], *, status: str | None = None) -> Any:
        from .core import SaveResult
        ok = all(p.get("status") == "ok" for p in result_parts) if result_parts else True
        final_status = status or ("ok" if ok else "partial")
        detail["status"] = final_status
        detail["schema"] = library.SCHEMA
        detail["saved_at"] = int(time.time())
        detail["type"] = self.rtype
        detail["id"] = self.id
        detail["title"] = self.title
        detail["url"] = self.referer
        detail.setdefault("comments", None)
        detail.setdefault("raw", None)
        library.write_detail(self.root, detail)
        result = SaveResult(
            type=self.rtype, id=self.id, detail=library.detail_rel(self.rtype, self.id),
            ok=ok, status=final_status, parts=result_parts, warnings=list(self.warnings),
        )
        if not ok:
            raise SavePartialError(f"{self.rtype}/{self.id} 部分保存失败", result)
        return result


__all__ = ["SaverBase", "locked_save", "_first", "_jsonable", "_normalize_time", "_to_int", "_tag_names"]
