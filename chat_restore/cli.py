"""Command-line interface for ChatRestore Stage 1."""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path
from typing import Any

from .adb_scanner import AdbClient, AdbError, scan_device
from .chat_search import run_dating_search, write_dating_report
from .exporter import export_contacts_csv, export_html_dashboard
from .ios_scanner import scan_ios_backup, write_ios_reports
from .mtproto_resolver import MtprotoRecoveryRunner
from .report import write_adb_reports, write_mtproto_reports
from .sqlite_carver import carve_sqlite_file


def _cmd_adb_scan(args: argparse.Namespace) -> int:
    try:
        result = scan_device(
            serial=args.serial,
            since=args.since,
            until=args.until,
            classify_docs=not args.skip_magic,
        )
    except AdbError as exc:
        print(f"[ERROR] ADB scan failed: {exc}", file=sys.stderr)
        return 1

    out_dir = Path(args.out)
    json_path, md_path = write_adb_reports(result, out_dir)
    dash_path = export_html_dashboard(result.to_dict(), None, None, out_dir / "dashboard.html")
    print(f"ADB scan complete: {len(result.dialogs)} dialog IDs, {result.stats.get('filtered_files', 0)} files in filter.")
    print(f"JSON: {json_path}")
    print(f"Report: {md_path}")
    print(f"Dashboard: {dash_path}")
    return 0


def _cmd_mtproto_sync(args: argparse.Namespace) -> int:
    adb_scan_data: dict[str, Any] | None = None
    if args.adb_json:
        adb_path = Path(args.adb_json)
        if not adb_path.is_file():
            print(f"[ERROR] ADB JSON file not found: {adb_path}", file=sys.stderr)
            return 1
        adb_scan_data = json.loads(adb_path.read_text(encoding="utf-8"))

    try:
        runner = MtprotoRecoveryRunner(
            phone=args.phone,
            session_path=Path(args.session) if args.session else None,
            use_qr=args.qr,
        )
        result = asyncio.run(
            runner.sync(
                adb_scan=adb_scan_data,
                adb_scan_path=args.adb_json,
                media_since=args.media_since,
                media_until=args.media_until,
                scan_groups=args.scan_groups,
                skip_media=args.skip_media,
                extra_sync_paths=args.extra_sync,
            )
        )
    except Exception as exc:
        print(f"[ERROR] MTProto sync failed: {exc}", file=sys.stderr)
        return 1

    out_dir = Path(args.out)
    json_path, md_path = write_mtproto_reports(result, out_dir)
    mt_dict = result.to_dict()
    csv_path = export_contacts_csv(mt_dict.get("resolved_peers", []), out_dir / "contacts.csv")
    dash_path = export_html_dashboard(adb_scan_data, mt_dict, None, out_dir / "dashboard.html")
    print(
        f"MTProto sync complete: active={result.active_dialogs_count}, archived={result.archived_dialogs_count}, "
        f"orphans={len(result.orphan_media)}, matched={result.matched_media_count}."
    )
    print(f"JSON: {json_path}")
    print(f"Report: {md_path}")
    print(f"CSV: {csv_path}")
    print(f"Dashboard: {dash_path}")
    return 0


def _matches_category(bucket: str, category: str) -> bool:
    if category == "all":
        return True
    mapping = {
        "audio": {"Telegram Audio"},
        "images": {"Telegram Images", "Pictures/Telegram"},
        "documents": {"Telegram Documents"},
        "video": {"Telegram Video", "Movies/Telegram"},
        "files": {"Telegram Files", "Download/Telegram"},
    }
    return bucket in mapping.get(category, set())


def _cmd_pull_media(args: argparse.Namespace) -> int:
    items: list[dict[str, Any]] = []
    if args.orphans_json:
        data = json.loads(Path(args.orphans_json).read_text(encoding="utf-8"))
        items = data.get("orphan_media", [])
    elif args.adb_json:
        data = json.loads(Path(args.adb_json).read_text(encoding="utf-8"))
        items = data.get("artifacts", [])
    else:
        print("[ERROR] Provide either --adb-json or --orphans-json.", file=sys.stderr)
        return 1

    selected: list[dict[str, Any]] = []
    for item in items:
        name = item.get("name", "")
        if name == ".nomedia":
            continue
        day = (item.get("mtime_iso") or "")[:10]
        if args.since and day < args.since:
            continue
        if args.until and day > args.until:
            continue
        if not _matches_category(item.get("bucket", ""), args.category):
            continue
        selected.append(item)

    if args.limit and args.limit > 0:
        selected = selected[: args.limit]

    if not selected:
        print("No matching files to pull.")
        return 0

    adb = AdbClient(serial=args.serial)
    try:
        adb.get_connected_serial()
        out_dir = Path(args.out)
        pulled = 0
        for item in selected:
            bucket_clean = (item.get("bucket") or "other").replace("/", "_")
            dest = out_dir / bucket_clean / item["name"]
            adb.pull(item["path"], dest)
            pulled += 1
        print(f"Pulled {pulled} files to {out_dir}")
    except AdbError as exc:
        print(f"[ERROR] ADB pull failed: {exc}", file=sys.stderr)
        return 1
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="chat-restore",
        description="ChatRestore Stage 1 CLI: Android ADB forensics, MTProto resolver, and orphan media diff",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_adb = sub.add_parser("adb-scan", help="Run read-only Android ADB scan for Telegram IDs and local media")
    p_adb.add_argument("--serial", help="ADB device serial (optional if one device connected)")
    p_adb.add_argument("--since", help="Filter media files modified on or after YYYY-MM-DD")
    p_adb.add_argument("--until", help="Filter media files modified on or before YYYY-MM-DD")
    p_adb.add_argument("--out", default="output/adb_scan", help="Output directory (default: output/adb_scan)")
    p_adb.add_argument("--skip-magic", action="store_true", help="Skip magic-byte scan of Telegram Documents")
    p_adb.set_defaults(func=_cmd_adb_scan)

    p_mt = sub.add_parser("mtproto-sync", help="Resolve ADB dialog IDs and compute orphan media via MTProto API")
    p_mt.add_argument("--adb-json", help="Path to adb_scan.json from `adb-scan`")
    p_mt.add_argument("--media-since", help="Only inspect/diff media on or after YYYY-MM-DD")
    p_mt.add_argument("--media-until", help="Only inspect/diff media on or before YYYY-MM-DD")
    p_mt.add_argument("--scan-groups", action="store_true", help="Also index participants of active groups")
    p_mt.add_argument("--skip-media", action="store_true", help="Skip live media indexing (resolve IDs only)")
    p_mt.add_argument(
        "--extra-sync",
        action="append",
        default=[],
        help="Path to another account's mtproto_sync.json to subtract its dialogs/media",
    )
    p_mt.add_argument("--qr", action="store_true", help="Authenticate via QR login URL instead of phone code")
    p_mt.add_argument("--phone", help="Override TG_PHONE from .env")
    p_mt.add_argument("--session", help="Custom Telethon session file path")
    p_mt.add_argument("--out", default="output/mtproto_sync", help="Output directory (default: output/mtproto_sync)")
    p_mt.set_defaults(func=_cmd_mtproto_sync)

    p_pull = sub.add_parser("pull-media", help="Selectively pull filtered or orphan media files via ADB")
    p_pull.add_argument("--adb-json", help="Path to adb_scan.json")
    p_pull.add_argument("--orphans-json", help="Path to mtproto_sync.json")
    p_pull.add_argument("--serial", help="ADB device serial")
    p_pull.add_argument("--since", help="Filter files modified on or after YYYY-MM-DD")
    p_pull.add_argument("--until", help="Filter files modified on or before YYYY-MM-DD")
    p_pull.add_argument(
        "--category",
        default="all",
        choices=["audio", "images", "documents", "video", "files", "all"],
        help="Media category to pull",
    )
    p_pull.add_argument("--limit", type=int, default=50, help="Maximum files to pull (default: 50, 0=unlimited)")
    p_pull.add_argument("--out", default="output/pulled_media", help="Destination directory")
    p_pull.set_defaults(func=_cmd_pull_media)

    p_search = sub.add_parser("search-chats", help="Filter chats by message intent (e.g., dating/acquaintance)")
    p_search.add_argument("--preset", default="dating", choices=["dating"], help="Search preset")
    p_search.add_argument("--adb-json", help="Path to adb_scan.json")
    p_search.add_argument("--mtproto-json", help="Path to mtproto_sync.json")
    p_search.add_argument("--session", help="Custom Telethon session file path")
    p_search.add_argument("--out", default="output/dating_search", help="Output directory")
    p_search.set_defaults(func=_cmd_search_chats)

    p_ios = sub.add_parser("ios-scan", help="Scan an unencrypted local iOS backup for Telegram artifacts")
    p_ios.add_argument("--backup-dir", required=True, help="Path to local iOS backup folder (containing Manifest.db)")
    p_ios.add_argument("--since", help="Filter media modified on or after YYYY-MM-DD")
    p_ios.add_argument("--until", help="Filter media modified on or before YYYY-MM-DD")
    p_ios.add_argument("--skip-carve", action="store_true", help="Skip SQLite/WAL carving of Postbox DBs")
    p_ios.add_argument("--out", default="output/ios_scan", help="Output directory")
    p_ios.set_defaults(func=_cmd_ios_scan)

    p_carve = sub.add_parser("sqlite-carve", help="Inspect and carve @usernames/links from a SQLite + WAL DB")
    p_carve.add_argument("--db", required=True, help="Path to SQLite database (e.g. cache4.db or db_sqlite)")
    p_carve.add_argument("--out", default="output/sqlite_carve", help="Output directory")
    p_carve.set_defaults(func=_cmd_sqlite_carve)

    p_exp = sub.add_parser("export", help="Generate offline HTML dashboard and contacts CSV from JSON scans")
    p_exp.add_argument("--adb-json", help="Path to adb_scan.json")
    p_exp.add_argument("--mtproto-json", help="Path to mtproto_sync.json")
    p_exp.add_argument("--ios-json", help="Path to ios_scan.json")
    p_exp.add_argument("--out", default="output/export", help="Output directory")
    p_exp.set_defaults(func=_cmd_export)

    return parser


def _cmd_ios_scan(args: argparse.Namespace) -> int:
    try:
        result = scan_ios_backup(
            backup_dir=Path(args.backup_dir),
            since=args.since,
            until=args.until,
            carve_db=not args.skip_carve,
        )
    except Exception as exc:
        print(f"[ERROR] iOS backup scan failed: {exc}", file=sys.stderr)
        return 1

    out_dir = Path(args.out)
    json_path, md_path = write_ios_reports(result, out_dir)
    dash_path = export_html_dashboard(None, None, result, out_dir / "dashboard.html")
    print(
        f"iOS scan complete: encrypted={result.get('is_encrypted')}, "
        f"accounts={len(result.get('account_ids', []))}, "
        f"media={result['stats'].get('filtered_media_files', 0)}."
    )
    print(f"JSON: {json_path}")
    print(f"Report: {md_path}")
    print(f"Dashboard: {dash_path}")
    return 0


def _cmd_sqlite_carve(args: argparse.Namespace) -> int:
    try:
        result = carve_sqlite_file(Path(args.db))
    except Exception as exc:
        print(f"[ERROR] SQLite carve failed: {exc}", file=sys.stderr)
        return 1

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    json_path = out_dir / "sqlite_carve.json"
    json_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        f"SQLite carve complete: tables={len(result['tables'])}, "
        f"usernames={len(result['carved']['usernames'])}, "
        f"tme_links={len(result['carved']['tme_links'])}."
    )
    print(f"JSON: {json_path}")
    return 0


def _cmd_export(args: argparse.Namespace) -> int:
    adb_data = json.loads(Path(args.adb_json).read_text(encoding="utf-8")) if args.adb_json else None
    mt_data = json.loads(Path(args.mtproto_json).read_text(encoding="utf-8")) if args.mtproto_json else None
    ios_data = json.loads(Path(args.ios_json).read_text(encoding="utf-8")) if args.ios_json else None

    if not any((adb_data, mt_data, ios_data)):
        print("[ERROR] Provide at least one of --adb-json, --mtproto-json, or --ios-json.", file=sys.stderr)
        return 1

    out_dir = Path(args.out)
    peers = (mt_data or {}).get("resolved_peers") or [
        {"dialog_id": d["dialog_id"], "kind": d.get("kind"), "source": d.get("source"), "slot_hints": d.get("slot_hints")}
        for d in (adb_data or {}).get("dialogs", [])
    ]
    csv_path = export_contacts_csv(peers, out_dir / "contacts.csv")
    dash_path = export_html_dashboard(adb_data, mt_data, ios_data, out_dir / "dashboard.html")
    print(f"Export complete:\n  CSV: {csv_path}\n  Dashboard: {dash_path}")
    return 0


def _cmd_search_chats(args: argparse.Namespace) -> int:
    try:
        result = asyncio.run(
            run_dating_search(
                adb_scan_path=args.adb_json,
                mtproto_json_path=args.mtproto_json,
                session_path=Path(args.session) if args.session else None,
            )
        )
    except Exception as exc:
        print(f"[ERROR] Chat search failed: {exc}", file=sys.stderr)
        return 1

    out_dir = Path(args.out)
    json_path, md_path = write_dating_report(result, out_dir)
    print(
        f"Search complete: scanned_dms={result['scanned_dm_count']}, "
        f"dm_matches={len(result['dm_matches'])}, "
        f"deleted_priority={len(result['deleted_priority_candidates'])}."
    )
    print(f"JSON: {json_path}")
    print(f"Report: {md_path}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
