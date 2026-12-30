# coding=utf-8
"""python -m acfunsdk.saver 命令行入口。"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

from . import library
from .core import AcSaver, SaverConfig
from .errors import SavePartialError, SaverError


def _add_acer_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--cookie-dir", default=None)
    parser.add_argument("--loading", default=None)
    parser.add_argument("--proxy", default=None)
    parser.add_argument("--timeout", type=float, default=30.0)


def _make_acer(args):
    from ..base import Acer
    kwargs = {"timeout": args.timeout}
    if args.proxy:
        kwargs["proxy"] = args.proxy
    if args.cookie_dir:
        kwargs["cookie_dir"] = args.cookie_dir
    if args.loading:
        kwargs["loading"] = args.loading
    return Acer(**kwargs)


def _config(args) -> SaverConfig:
    return SaverConfig(
        quality=getattr(args, "quality", None),
        ffmpeg=getattr(args, "ffmpeg", None),
        web_path=getattr(args, "web_path", None),
        include_video=not getattr(args, "no_video", False),
        include_comments=not getattr(args, "no_comments", False),
        include_comment_avatars=bool(getattr(args, "comment_avatars", False)),
        include_danmaku=not getattr(args, "no_danmaku", False),
        include_scenes=not getattr(args, "no_scenes", False),
        timeout=getattr(args, "timeout", 30.0),
    )


def _emit(data, as_json: bool) -> None:
    if as_json:
        print(json.dumps(data, ensure_ascii=False, indent=2))
    else:
        print(json.dumps(data, ensure_ascii=False, indent=2))


def _cmd_download(args) -> int:
    acer = _make_acer(args)
    try:
        saver = AcSaver(acer, args.root, _config(args))
        job = saver.get(args.url)
        code = 0
        try:
            result = job.save_all(force=args.force)
            data = result.to_dict()
        except SavePartialError as exc:
            code = 1
            data = exc.result.to_dict() if exc.result is not None else {"ok": False, "error": str(exc)}
        _emit(data, args.json)
        return code
    finally:
        acer.close()


def _cmd_serve(args) -> int:
    root = Path(args.root).expanduser().resolve()
    config = SaverConfig(web_path=args.web_path)
    if args.sync_web:
        from .webdist import sync_web
        _emit(sync_web(root, config), args.json)
    from .webdist import resolve_web_dir
    from .server import start_server
    web_dir = resolve_web_dir(root, config)
    if web_dir is None:
        raise SaverError("前端构建产物缺失：请先 sync-web 或指定 --web-path")
    httpd, thread, actual_port = start_server(root, web_dir, port=args.port)
    url = f"http://127.0.0.1:{actual_port}/"
    if args.json:
        print(json.dumps({"url": url, "port": actual_port}, ensure_ascii=False))
    else:
        print(f"serving {root} at {url}")
        print("Ctrl+C 停止")
    try:
        thread.join()
    except KeyboardInterrupt:
        pass
    finally:
        try:
            httpd.shutdown()
        except Exception:  # noqa: BLE001
            pass
        try:
            httpd.server_close()
        except Exception:  # noqa: BLE001
            pass
    return 0


def _cmd_migrate(args) -> int:
    from .migrate import migrate
    if args.dry_run and args.report:
        print("error: --dry-run 不能与 --report 同时使用（dry-run 不写任何文件）", file=sys.stderr)
        return 2
    report = migrate(args.old_root, args.new_root, move=args.move,
                     dry_run=args.dry_run, force=args.force)
    if args.report:
        path = Path(args.report)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    _emit(report, args.json)
    if report.get("conflicts"):
        return 2
    if report.get("missing") or any("失败" in str(w) for w in report.get("warnings") or []):
        return 1
    return 0


def _cmd_record_live(args) -> int:
    acer = _make_acer(args)
    try:
        saver = AcSaver(acer, args.root, _config(args))
        up = acer.acfun.AcLiveUp(args.uid)
        live_saver = saver.get_saver(up)
        if live_saver is None:
            raise SaverError("无法创建直播保存器")
        job = live_saver.record(duration=args.duration, include_danmaku=not args.no_danmaku,
                                include_video=not args.no_video)
        if args.duration:
            job.wait(timeout=float(args.duration) + 5.0)
            job.stop()
        else:
            try:
                while job.is_running:
                    time.sleep(0.2)
            except KeyboardInterrupt:
                job.stop()
        _emit(job.to_dict(), args.json)
        return 0 if job.status != "failed" else 1
    finally:
        acer.close()


def _cmd_log_danmaku(args) -> int:
    from .live_jobs import log_to_danmaku
    root = Path(args.root).expanduser().resolve()
    session_id = args.session_id or Path(args.log).stem
    start_ms = None
    try:
        detail = library.read_json(root / library.detail_rel(args.type, str(args.id)))
        if isinstance(detail, dict):
            for sess in ((detail.get("live") or {}).get("sessions") or []):
                if isinstance(sess, dict) and str(sess.get("id")) == str(session_id):
                    start_s = int(sess.get("start_time") or 0)
                    if start_s > 0:
                        start_ms = start_s * 1000
                    break
    except Exception:  # noqa: BLE001
        start_ms = None
    items = log_to_danmaku(args.log, start_time_ms=start_ms)
    rel = library.danmaku_rel(args.type, args.id, session_id)
    data = {"schema": library.SCHEMA, "type": args.type, "id": str(args.id),
            "part": session_id, "items": items}
    library.ensure_layout(root)
    library.atomic_write_json(root / rel, data)
    _emit({"ok": True, "path": rel, "items": len(items)}, args.json)
    return 0


def _cmd_rebuild_index(args) -> int:
    report = library.rebuild_index(args.root)
    _emit(report, args.json)
    return 0 if report.get("ok") else 1


def _cmd_verify(args) -> int:
    report = library.verify(args.root)
    _emit(report, args.json)
    return 0 if report.get("ok") else 1


def _cmd_sync_web(args) -> int:
    from .webdist import sync_web
    config = SaverConfig(web_path=args.web_path)
    report = sync_web(args.root, config, manifest_url=args.manifest_url,
                      manifest_sha256=args.manifest_sha256)
    _emit(report, args.json)
    return 0 if report.get("ok") else 1


def _cmd_backfill_avatars(args) -> int:
    from .avatars import backfill_comment_avatars
    acer = None if args.dry_run else _make_acer(args)
    try:
        report = backfill_comment_avatars(
            args.root, acer=acer, dry_run=args.dry_run, limit=args.limit,
            workers=args.workers, timeout=getattr(args, "timeout", 30.0),
        )
        _emit(report, args.json)
        return 0 if report.get("ok") else 1
    finally:
        if acer is not None:
            acer.close()


def _cmd_backfill_danmaku(args) -> int:
    from .danmaku_backfill import BACKFILL_TYPES, backfill_danmaku
    acer = None if args.dry_run else _make_acer(args)
    types = BACKFILL_TYPES if args.type == "all" else (args.type,)
    try:
        report = backfill_danmaku(
            args.root, acer=acer, dry_run=args.dry_run, limit=args.limit, types=types,
        )
        _emit(report, args.json)
        return 0 if report.get("ok") else 1
    finally:
        if acer is not None:
            acer.close()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m acfunsdk.saver")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("download", help="下载/保存一个 AcFun 资源")
    p.add_argument("url")
    p.add_argument("--root", required=True)
    p.add_argument("--quality", default=None)
    p.add_argument("--ffmpeg", default=None)
    p.add_argument("--no-video", action="store_true")
    p.add_argument("--no-comments", action="store_true")
    p.add_argument("--comment-avatars", action="store_true", help="保存评论时同时下载评论用户头像（默认不下载）")
    p.add_argument("--no-danmaku", action="store_true")
    p.add_argument("--no-scenes", action="store_true")
    p.add_argument("--force", action="store_true")
    p.add_argument("--json", action="store_true")
    _add_acer_args(p)
    p.set_defaults(func=_cmd_download)

    p = sub.add_parser("serve", help="本地只读浏览服务")
    p.add_argument("root")
    p.add_argument("--port", type=int, default=666)
    p.add_argument("--web-path", default=None)
    p.add_argument("--sync-web", action="store_true")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=_cmd_serve)

    p = sub.add_parser("migrate", help="迁移旧 acsaver 0.1.5 保存库")
    p.add_argument("old_root")
    p.add_argument("new_root")
    p.add_argument("--move", action="store_true")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--report", default=None)
    p.add_argument("--force", action="store_true")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=_cmd_migrate)

    p = sub.add_parser("record-live", help="录制直播并记录弹幕")
    p.add_argument("uid")
    p.add_argument("--root", required=True)
    p.add_argument("--quality", default=None)
    p.add_argument("--ffmpeg", default=None)
    p.add_argument("--no-video", action="store_true")
    p.add_argument("--no-danmaku", action="store_true")
    p.add_argument("--duration", type=float, default=None)
    p.add_argument("--json", action="store_true")
    _add_acer_args(p)
    p.set_defaults(func=_cmd_record_live)

    p = sub.add_parser("log-danmaku", help="把直播弹幕 TSV 日志转为契约 JSON")
    p.add_argument("log")
    p.add_argument("--root", required=True)
    p.add_argument("--type", default="live")
    p.add_argument("--id", required=True)
    p.add_argument("--session-id", default=None)
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=_cmd_log_danmaku)

    p = sub.add_parser("rebuild-index", help="重建索引分片")
    p.add_argument("root")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=_cmd_rebuild_index)

    p = sub.add_parser("verify", help="校验资料库索引与文件")
    p.add_argument("root")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=_cmd_verify)

    p = sub.add_parser("sync-web", help="下载/校验前端构建产物")
    p.add_argument("root")
    p.add_argument("--web-path", default=None)
    p.add_argument("--manifest-url", default=None)
    p.add_argument("--manifest-sha256", default=None)
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=_cmd_sync_web)

    p = sub.add_parser("backfill-avatars", help="为已有资料库回填评论用户头像")
    p.add_argument("root")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--limit", type=int, default=None)
    p.add_argument("--workers", type=int, default=8)
    p.add_argument("--json", action="store_true")
    _add_acer_args(p)
    p.set_defaults(func=_cmd_backfill_avatars)

    p = sub.add_parser("backfill-danmaku", help="为已有资料库回填视频/番剧弹幕（含高级弹幕字段）")
    p.add_argument("root")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--limit", type=int, default=None)
    p.add_argument("--type", choices=["all", "video", "bangumi"], default="all")
    p.add_argument("--json", action="store_true")
    _add_acer_args(p)
    p.set_defaults(func=_cmd_backfill_danmaku)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args) or 0)
    except KeyboardInterrupt:
        return 130
    except SystemExit:
        raise
    except Exception as exc:  # noqa: BLE001
        print(f"error: {exc}", file=sys.stderr)
        return 1


__all__ = ["main", "build_parser"]
