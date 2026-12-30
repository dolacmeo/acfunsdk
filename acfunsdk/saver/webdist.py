# coding=utf-8
"""前端构建产物同步：manifest/zip 校验、原子安装、web_path 解析。"""
from __future__ import annotations

import hashlib
import io
import json
import os
import shutil
import time
import urllib.request
import uuid
import zipfile
from pathlib import Path
from urllib.parse import urljoin, urlparse
from urllib.request import url2pathname

from .errors import WebAssetsError
from .library import SCHEMA, root_lock

DEFAULT_WEB_VERSION = "1.0.0"
DEFAULT_WEB_MANIFEST_URL = (
    "https://github.com/dolaCmeo/acsaver-ui/releases/download/ui-v1.0.0/manifest.json"
)
# 发布 acsaver-ui 的 ui-v1.0.0 后把 manifest 的 sha256 固定到这里；未固定时仅校验下载内容哈希。
DEFAULT_WEB_MANIFEST_SHA256: str | None = None
MAX_MANIFEST_BYTES = 2 * 1024 * 1024
MAX_ARCHIVE_BYTES = 100 * 1024 * 1024
MAX_FILES = 2000


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _read_url(url: str, *, max_bytes: int, timeout: float = 30.0) -> bytes:
    parsed = urlparse(url)
    if parsed.scheme in ("", "file"):
        path = Path(url2pathname(parsed.path)) if parsed.scheme == "file" else Path(url)
        try:
            data = path.read_bytes()
        except OSError as exc:
            raise WebAssetsError(f"读取本地文件失败: {path} ({exc})") from exc
        if len(data) > max_bytes:
            raise WebAssetsError(f"文件超过大小限制: {path}")
        return data
    if parsed.scheme not in ("http", "https"):
        raise WebAssetsError(f"不支持的 URL 协议: {url}")
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "acfunsdk-saver"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = resp.read(max_bytes + 1)
    except Exception as exc:  # noqa: BLE001
        raise WebAssetsError(f"下载失败: {url} ({exc})") from exc
    if len(data) > max_bytes:
        raise WebAssetsError(f"下载内容超过大小限制: {url}")
    return data


def _safe_rel(value: str) -> str:
    if not isinstance(value, str) or not value:
        raise WebAssetsError("manifest 文件路径为空")
    if "\\" in value or value.startswith("/") or ":" in value:
        raise WebAssetsError(f"manifest 文件路径非法: {value}")
    parts = value.split("/")
    if any(p in ("", ".", "..") for p in parts):
        raise WebAssetsError(f"manifest 文件路径非法: {value}")
    return value


def recover_web_dir(root: os.PathLike | str) -> Path | None:
    """恢复崩溃遗留的 .web.old.*（仅当 web/ 不存在时）。"""
    root = Path(root)
    target = root / "web"
    if target.is_dir():
        return target
    olds = sorted(root.glob(".web.old.*"), key=lambda p: p.stat().st_mtime if p.exists() else 0, reverse=True)
    for old in olds:
        if old.is_dir():
            try:
                os.replace(old, target)
                return target
            except OSError:
                continue
    return None


def resolve_web_dir(root: os.PathLike | str, config) -> Path | None:
    web_path = getattr(config, "web_path", None)
    if web_path:
        path = Path(web_path).expanduser().resolve()
        if path.is_dir():
            return path
        raise WebAssetsError(f"web_path 不存在: {path}")
    return recover_web_dir(root)


def _extract_zip(data: bytes, staging: Path) -> None:
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as exc:
        raise WebAssetsError(f"zip 包损坏: {exc}") from exc
    with zf:
        infos = zf.infolist()
        if len(infos) > MAX_FILES:
            raise WebAssetsError(f"zip 文件数超过限制: {len(infos)}")
        total = 0
        for info in infos:
            name = info.filename
            if name.endswith("/"):
                continue
            if "\\" in name or name.startswith("/") or ":" in name:
                raise WebAssetsError(f"zip 路径非法: {name}")
            parts = name.split("/")
            if any(p in ("", ".", "..") for p in parts):
                raise WebAssetsError(f"zip 路径非法: {name}")
            total += info.file_size
            if total > MAX_ARCHIVE_BYTES * 4:
                raise WebAssetsError("zip 解压总大小超过限制")
            target = staging.joinpath(*parts)
            target.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(info) as src, open(target, "wb") as dst:
                shutil.copyfileobj(src, dst)


def fetch_manifest(manifest_url: str, expected_sha256: str | None = None) -> tuple[bytes, dict]:
    data = _read_url(manifest_url, max_bytes=MAX_MANIFEST_BYTES)
    if expected_sha256:
        actual = _sha256(data)
        if actual.lower() != expected_sha256.lower():
            raise WebAssetsError(f"manifest sha256 不匹配: {actual} != {expected_sha256}")
    try:
        manifest = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise WebAssetsError(f"manifest 不是合法 JSON: {exc}") from exc
    if not isinstance(manifest, dict):
        raise WebAssetsError("manifest 不是对象")
    if manifest.get("schema") != SCHEMA:
        raise WebAssetsError(f"前端 schema 不匹配: {manifest.get('schema')!r}（需要 {SCHEMA}）")
    files = manifest.get("files")
    if not isinstance(files, list) or not files:
        raise WebAssetsError("manifest 缺少 files")
    for entry in files:
        if not isinstance(entry, dict):
            raise WebAssetsError("manifest files 条目非法")
        _safe_rel(entry.get("path", ""))
        if not isinstance(entry.get("sha256"), str):
            raise WebAssetsError(f"manifest 缺少 sha256: {entry.get('path')!r}")
    entry = manifest.get("entry")
    if not entry:
        raise WebAssetsError("manifest 缺少 entry")
    entry_rel = _safe_rel(str(entry))
    if entry_rel not in {str(x.get("path")) for x in files}:
        raise WebAssetsError(f"manifest entry 未列入 files: {entry_rel}")
    archive = manifest.get("archive")
    if archive is not None:
        if not isinstance(archive, dict):
            raise WebAssetsError("manifest archive 不是对象")
        if not archive.get("url"):
            raise WebAssetsError("manifest archive 缺少 url")
        if not isinstance(archive.get("sha256"), str) or not archive.get("sha256"):
            raise WebAssetsError("manifest archive 缺少 sha256")
    return data, manifest


def _verify_files(staging: Path, manifest: dict) -> None:
    entry = _safe_rel(str(manifest.get("entry")))
    allowed = {_safe_rel(str(item["path"])) for item in manifest["files"]}
    if entry not in allowed:
        raise WebAssetsError(f"manifest entry 未列入 files: {entry}")
    if not (staging / entry).is_file():
        raise WebAssetsError(f"前端入口文件缺失: {entry}")
    for item in manifest["files"]:
        rel = _safe_rel(str(item["path"]))
        path = staging / rel
        if not path.is_file():
            raise WebAssetsError(f"前端文件缺失: {rel}")
        data = path.read_bytes()
        if _sha256(data) != str(item["sha256"]).lower():
            raise WebAssetsError(f"前端文件 sha256 不匹配: {rel}")
        if "size" in item and len(data) != int(item["size"]):
            raise WebAssetsError(f"前端文件大小不匹配: {rel}")
    extras = []
    for path in staging.rglob("*"):
        if path.is_file():
            rel = path.relative_to(staging).as_posix()
            if rel not in allowed:
                extras.append(rel)
    if extras:
        raise WebAssetsError(f"前端包含 manifest 未列出的文件: {extras[:5]}")


def sync_web(root: os.PathLike | str, config=None, *, manifest_url: str | None = None,
             manifest_sha256: str | None = None) -> dict:
    """按 manifest 下载并校验前端产物，原子替换 <root>/web。"""
    root = Path(root)
    url = manifest_url or getattr(config, "web_manifest_url", None) or DEFAULT_WEB_MANIFEST_URL
    sha = manifest_sha256 or getattr(config, "web_manifest_sha256", None)
    if sha is None and url == DEFAULT_WEB_MANIFEST_URL:
        sha = DEFAULT_WEB_MANIFEST_SHA256
    warnings: list[str] = []
    if not sha:
        warnings.append("未配置 manifest sha256，仅依赖 HTTPS 与文件级哈希校验")
    recover_web_dir(root)
    manifest_bytes, manifest = fetch_manifest(url, sha)
    staging = root / f".web.staging.{uuid.uuid4().hex[:8]}"
    old = root / f".web.old.{uuid.uuid4().hex[:8]}"
    try:
        staging.mkdir(parents=True, exist_ok=False)
        archive = manifest.get("archive")
        if isinstance(archive, dict):
            archive_url = urljoin(url, str(archive.get("url") or ""))
            if not archive.get("url"):
                raise WebAssetsError("manifest archive 缺少 url")
            data = _read_url(archive_url, max_bytes=MAX_ARCHIVE_BYTES)
            if _sha256(data) != str(archive["sha256"]).lower():
                raise WebAssetsError("zip sha256 不匹配")
            if archive.get("size") is not None and len(data) != int(archive["size"]):
                raise WebAssetsError("zip 大小不匹配")
            _extract_zip(data, staging)
        else:
            for item in manifest["files"]:
                rel = _safe_rel(str(item["path"]))
                file_url = urljoin(url, rel)
                data = _read_url(file_url, max_bytes=MAX_ARCHIVE_BYTES)
                if _sha256(data) != str(item["sha256"]).lower():
                    raise WebAssetsError(f"文件 sha256 不匹配: {rel}")
                target = staging / rel
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(data)
        _verify_files(staging, manifest)
        version_info = {
            "version": manifest.get("version"),
            "schema": manifest.get("schema"),
            "entry": manifest.get("entry"),
            "manifest_url": url,
            "manifest_sha256": _sha256(manifest_bytes),
            "installed_at": int(time.time()),
        }
        (staging / ".version").write_text(json.dumps(version_info, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        with root_lock(root):
            target = root / "web"
            moved_old = False
            if target.exists():
                os.replace(target, old)
                moved_old = True
            try:
                os.replace(staging, target)
            except BaseException:
                if moved_old and old.exists() and not target.exists():
                    os.replace(old, target)
                raise
            if moved_old and old.exists():
                shutil.rmtree(old, ignore_errors=True)
        return {
            "ok": True,
            "version": manifest.get("version"),
            "schema": manifest.get("schema"),
            "path": str(root / "web"),
            "files": len(manifest["files"]),
            "warnings": warnings,
        }
    finally:
        if staging.exists():
            shutil.rmtree(staging, ignore_errors=True)
        if old.exists() and not (root / "web").exists():
            try:
                os.replace(old, root / "web")
            except OSError:
                pass
        elif old.exists():
            shutil.rmtree(old, ignore_errors=True)


__all__ = [
    "DEFAULT_WEB_VERSION", "DEFAULT_WEB_MANIFEST_URL", "DEFAULT_WEB_MANIFEST_SHA256",
    "resolve_web_dir", "recover_web_dir", "fetch_manifest", "sync_web",
]
