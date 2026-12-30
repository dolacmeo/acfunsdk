# coding=utf-8
"""媒体下载、ffmpeg/HLS、弹幕转换与场景图生成。"""
from __future__ import annotations

import json
import mimetypes
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import urlsplit

import filetype

from .errors import DownloadError, FfmpegNotFoundError
from .library import atomic_write_bytes, atomic_write_text


def find_ffmpeg(configured: str | None = None) -> str | None:
    exe = configured or "ffmpeg"
    if os.path.isabs(exe):
        return exe if Path(exe).is_file() else None
    return shutil.which(exe)


def ensure_ffmpeg(configured: str | None = None) -> str:
    path = find_ffmpeg(configured)
    if not path:
        raise FfmpegNotFoundError("未找到 ffmpeg，请安装 ffmpeg/ffprobe 或通过 saver_config.ffmpeg 指定路径")
    return path


def guess_media(data: bytes | None, url: str = "", mime_hint: str | None = None) -> tuple[str, str]:
    """返回 (mime, 扩展名)。优先内容探测，其次 URL/提示 MIME。"""
    if data:
        kind = filetype.guess(data[:8192])
        if kind is not None:
            ext = kind.extension or "bin"
            return kind.mime or "application/octet-stream", ext
    path = urlsplit(url).path if "://" in url else url
    mime = mime_hint or mimetypes.guess_type(path)[0] or "application/octet-stream"
    ext = mimetypes.guess_extension(mime) or (Path(path).suffix.lstrip(".") if path else "") or "bin"
    return mime, ext


def fetch_bytes(acer, url: str, *, timeout: float | None = None, headers: dict | None = None) -> bytes:
    """下载 URL 内容；支持 file:// 与本地路径（测试/离线）。"""
    if not url:
        raise DownloadError("下载 URL 为空")
    if url.startswith("file://"):
        path = Path(url[7:])
        try:
            return path.read_bytes()
        except OSError as exc:
            raise DownloadError(f"读取本地文件失败: {path} ({exc})") from exc
    if "://" not in url and Path(url).is_file():
        return Path(url).read_bytes()
    kwargs: dict = {}
    if timeout is not None:
        kwargs["timeout"] = timeout
    if headers:
        kwargs["headers"] = headers
    try:
        resp = acer._request("GET", url, **kwargs)
    except TypeError:
        kwargs.pop("timeout", None)
        kwargs.pop("headers", None)
        resp = acer._request("GET", url, **kwargs)
    except Exception as exc:  # noqa: BLE001
        raise DownloadError(f"下载失败: {url} ({exc})") from exc
    status = getattr(resp, "status_code", 200)
    if status is not None and status >= 400:
        raise DownloadError(f"下载失败 HTTP {status}: {url}")
    content = getattr(resp, "content", None)
    if content is None:
        raise DownloadError(f"下载响应没有内容: {url}")
    return bytes(content)


def find_existing_media(dest_base: Path) -> Path | None:
    """查找已存在的媒体文件（dest_base.<ext>，排除 .part/.tmp）。"""
    if not dest_base.parent.is_dir():
        return None
    for candidate in sorted(dest_base.parent.glob(dest_base.name + ".*")):
        if candidate.name.endswith((".part", ".tmp")) or ".tmp." in candidate.name:
            continue
        if candidate.is_file():
            return candidate
    return None


def download_media(acer, url: str, dest_base: os.PathLike | str, *, force: bool = False,
                   timeout: float | None = None, headers: dict | None = None,
                   mime_hint: str | None = None, retries: int = 0) -> tuple[Path, str, int]:
    """下载媒体到 dest_base.<ext>；返回 (路径, mime, size)。"""
    dest_base = Path(dest_base)
    if not force:
        existing = find_existing_media(dest_base)
        if existing is not None:
            mime, _ = guess_media(None, existing.name, mime_hint)
            return existing, mime, existing.stat().st_size
    attempts = max(int(retries or 0), 0) + 1
    last_exc: Exception | None = None
    data = b""
    for attempt in range(attempts):
        try:
            data = fetch_bytes(acer, url, timeout=timeout, headers=headers)
            break
        except Exception as exc:  # noqa: BLE001
            last_exc = exc
            if attempt + 1 >= attempts:
                raise
            time.sleep(min(0.5 * (attempt + 1), 2.0))
    if last_exc is not None and not data:
        raise last_exc
    mime, ext = guess_media(data, url, mime_hint)
    ext = ext.lstrip(".") or "bin"
    dest = dest_base.with_name(f"{dest_base.name}.{ext}")
    try:
        atomic_write_bytes(dest, data)
    except OSError as exc:
        raise DownloadError(f"写入媒体失败: {dest} ({exc})") from exc
    return dest, mime, len(data)


def _ffmpeg_creation_flags() -> int:
    if sys.platform == "win32" and hasattr(subprocess, "CREATE_NO_WINDOW"):
        return int(subprocess.CREATE_NO_WINDOW)
    return 0


def download_m3u8(ffmpeg: str, url: str, dest: os.PathLike | str, *, backups: list[str] | None = None,
                  force: bool = False, timeout: float | None = None,
                  headers: dict | None = None, log_path: os.PathLike | str | None = None) -> Path:
    """用 ffmpeg 下载 m3u8 到 mp4（先写 .part 再原子改名）。"""
    dest = Path(dest)
    if dest.is_file() and not force:
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.name + ".part")
    urls = [url] + [x for x in (backups or []) if x]
    last_err = ""
    for attempt_url in urls:
        if part.exists():
            try:
                part.unlink()
            except OSError:
                pass
        cmd = [ffmpeg, "-y", "-nostdin", "-loglevel", "error"]
        if headers:
            header_text = "".join(f"{k}: {v}\r\n" for k, v in headers.items())
            cmd += ["-headers", header_text]
        cmd += ["-i", attempt_url, "-c", "copy", "-movflags", "+faststart", str(part)]
        try:
            proc = subprocess.run(
                cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                timeout=timeout, creationflags=_ffmpeg_creation_flags(),
            )
        except FileNotFoundError as exc:
            raise FfmpegNotFoundError(f"未找到 ffmpeg: {ffmpeg}") from exc
        except subprocess.TimeoutExpired as exc:
            last_err = f"ffmpeg 超时: {exc}"
            continue
        if proc.returncode == 0 and part.is_file() and part.stat().st_size > 0:
            os.replace(part, dest)
            return dest
        stderr = (proc.stderr or b"").decode("utf-8", errors="replace").strip()
        last_err = stderr[-800:] or f"ffmpeg 退出码 {proc.returncode}"
        if log_path:
            try:
                Path(log_path).parent.mkdir(parents=True, exist_ok=True)
                with open(log_path, "a", encoding="utf-8") as fh:
                    fh.write(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {attempt_url}\n{last_err}\n")
            except OSError:
                pass
    try:
        if part.exists():
            part.unlink()
    except OSError:
        pass
    raise DownloadError(f"ffmpeg 下载失败: {last_err or '未知错误'}")


def danmaku_to_contract(raw_list: list | None) -> list[dict]:
    """把 AcDanmaku.danmaku_data 原始条目规范为契约格式。"""
    out: list[dict] = []
    for item in raw_list or []:
        if not isinstance(item, dict):
            continue
        try:
            time_ms = int(item.get("position", item.get("time_ms", 0)) or 0)
            mode = int(item.get("mode", 1) or 1)
            color = int(item.get("color", 16777215) or 16777215)
            size = int(item.get("size", 25) or 25)
            danmaku_type = int(item.get("danmakuType", 0) or 0)
        except (TypeError, ValueError):
            continue
        if danmaku_type not in (0, 1):
            danmaku_type = 0
        text = item.get("body", item.get("text", ""))
        if text is None:
            text = ""
        entry: dict = {
            "time_ms": time_ms,
            "mode": mode,
            "color": color,
            "size": size,
            "text": str(text),
            "type": danmaku_type,
        }
        if danmaku_type == 1:
            advanced = _parse_advanced(item.get("advancedDanmakuExtData"))
            if advanced is not None:
                entry["advanced"] = advanced
        out.append(entry)
    return out


def _parse_advanced(raw: object) -> dict | None:
    """解析高级弹幕扩展数据：接受非空 JSON 字符串或 dict，其余（含 "{}"）返回 None。"""
    if isinstance(raw, dict):
        return raw if raw else None
    if isinstance(raw, str) and raw.strip():
        try:
            parsed = json.loads(raw)
        except (TypeError, ValueError):
            return None
        return parsed if isinstance(parsed, dict) and parsed else None
    return None


def _quality_score(q: dict) -> tuple[int, int]:
    qtype = str(q.get("qualityType") or "").lower()
    digits = "".join(ch for ch in qtype if ch.isdigit())
    height = int(digits) if digits else 0
    rank = {"4k": 5000, "2k": 3000, "1080p": 1080, "720p": 720, "540p": 540, "480p": 480, "360p": 360}.get(qtype, height)
    return (rank, int(q.get("width") or 0))


def select_video_quality(video_item, preferred: str | int | None = None) -> tuple[int, dict | None]:
    """返回 (清晰度索引, 清晰度字典)；preferred 可为索引或 qualityType。"""
    qualities = list(getattr(video_item, "quality", []) or [])
    if not qualities:
        return 0, None
    if isinstance(preferred, int):
        if 0 <= preferred < len(qualities):
            return preferred, qualities[preferred]
        preferred = None
    if isinstance(preferred, str) and preferred.strip():
        target = preferred.strip().lower()
        for idx, q in enumerate(qualities):
            if str(q.get("qualityType", "")).lower() == target:
                return idx, q
        for idx, q in enumerate(qualities):
            if target in str(q.get("qualityType", "")).lower():
                return idx, q
    best_idx = max(range(len(qualities)), key=lambda i: _quality_score(qualities[i]))
    return best_idx, qualities[best_idx]


def get_video_stream(video_item, preferred: str | int | None = None) -> tuple[str, list[str], dict | None]:
    """返回 (m3u8_url, backups, quality_dict)。"""
    idx, quality = select_video_quality(video_item, preferred)
    errors: list[str] = []
    for hevc in (False, True):
        try:
            try:
                result = video_item.m3u8_url(idx, hevc=hevc)
            except TypeError:
                result = video_item.m3u8_url(idx)
        except Exception as exc:  # noqa: BLE001
            errors.append(str(exc))
            continue
        if isinstance(result, tuple) and result:
            url = result[0]
            backups = list(result[1]) if len(result) > 1 and result[1] else []
            if url:
                return str(url), backups, quality
        elif isinstance(result, str) and result:
            return result, [], quality
    raise DownloadError(f"无法获取视频流地址: {errors[-1] if errors else '无可用清晰度'}")


def build_scenes(acer, video_item, root: os.PathLike | str, media_dir: os.PathLike | str,
                 base_name: str, rel_prefix: str, *, force: bool = False) -> dict | None:
    """保存视频场景雪碧图与 VTT；无场景数据返回 None。"""
    try:
        scenes = video_item.scenes
    except Exception:  # noqa: BLE001
        return None
    if not isinstance(scenes, dict):
        return None
    images = scenes.get("sprite_images") or []
    pos = scenes.get("pos") or []
    if not images or not pos:
        return None
    root = Path(root)
    media_dir = Path(media_dir)
    sprite_rels: list[str] = []
    try:
        for idx, url in enumerate(images):
            path, _mime, _size = download_media(
                acer, str(url), media_dir / f"{base_name}.scenes.{idx}", force=force,
            )
            sprite_rels.append(path.relative_to(root).as_posix())
    except Exception:  # noqa: BLE001
        return None
    lines = ["WEBVTT", ""]
    for entry in pos:
        if not isinstance(entry, (list, tuple)) or len(entry) < 4:
            continue
        start, end, xywh, img_idx = entry[0], entry[1], entry[2], entry[3]
        try:
            img_idx = int(img_idx)
        except (TypeError, ValueError):
            continue
        if img_idx < 0 or img_idx >= len(sprite_rels):
            continue
        lines.append(f"{start} --> {end}")
        lines.append(f"/media/{sprite_rels[img_idx]}#xywh={xywh}")
        lines.append("")
    vtt_rel = f"{rel_prefix}.scenes.vtt"
    atomic_write_text(root / vtt_rel, "\n".join(lines).rstrip() + "\n")
    return {"sprite": sprite_rels[0], "vtt": vtt_rel, "interval_ms": 10000}


__all__ = [
    "find_ffmpeg", "ensure_ffmpeg", "guess_media", "fetch_bytes", "find_existing_media",
    "download_media", "download_m3u8", "danmaku_to_contract", "select_video_quality",
    "get_video_stream", "build_scenes",
]
