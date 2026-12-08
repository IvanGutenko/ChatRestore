"""Read-only iOS local backup (iTunes/Finder/libimobiledevice) forensic scanner for Telegram."""

from __future__ import annotations

import json
import plistlib
import re
import sqlite3
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any

from .adb_scanner import classify_magic_hex
from .sqlite_carver import carve_sqlite_file

TELEGRAM_IOS_DOMAIN_HINTS = ("telegra", "telegram", "swiftgram", "nicegram")


def _resolve_backup_blob(backup_dir: Path, file_id: str) -> Path | None:
    """Resolve an iOS backup hashed blob path (<dir>/<ab>/<abcd...> or flat <dir>/<abcd...>)."""
    nested = backup_dir / file_id[:2] / file_id
    if nested.is_file():
        return nested
    flat = backup_dir / file_id
    if flat.is_file():
        return flat
    return None


def _parse_manifest_mtime(blob_meta: bytes | None, blob_path: Path | None) -> str:
    """Extract modification timestamp from MBFile binary plist metadata or filesystem mtime."""
    if blob_meta:
        try:
            meta = plistlib.loads(blob_meta)
            # Keyed archive stores LastModified inside $objects
            for obj in meta.get("$objects", []):
                if isinstance(obj, dict) and "LastModified" in obj:
                    ts = int(obj["LastModified"])
                    return datetime.fromtimestamp(ts).isoformat(timespec="seconds")
        except Exception:
            pass
    if blob_path and blob_path.exists():
        return datetime.fromtimestamp(blob_path.stat().st_mtime).isoformat(timespec="seconds")
    return ""


def _read_ios_call_history(backup_dir: Path, manifest_conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """Check iOS CallHistory.storedata for Telegram VoIP call records."""
    row = manifest_conn.execute(
        "SELECT fileID FROM Files WHERE domain='HomeDomain' AND relativePath LIKE '%CallHistory.storedata%' LIMIT 1"
    ).fetchone()
    if not row:
        return []
    blob = _resolve_backup_blob(backup_dir, row[0])
    if not blob:
        return []

    calls: list[dict[str, Any]] = []
    try:
        ch_conn = sqlite3.connect(f"file:{blob.resolve()}?mode=ro", uri=True)
        try:
            cols = [r[1] for r in ch_conn.execute("PRAGMA table_info(ZCALLRECORD)").fetchall()]
            if not cols:
                return []
            sel = [c for c in ("ZADDRESS", "ZNAME", "ZSERVICE_PROVIDER", "ZDURATION", "ZDATE") if c in cols]
            if not sel or "ZSERVICE_PROVIDER" not in sel:
                return []
            q = f"SELECT {', '.join(sel)} FROM ZCALLRECORD WHERE LOWER(COALESCE(ZSERVICE_PROVIDER,'')) LIKE '%telegra%' LIMIT 200"
            for rec in ch_conn.execute(q).fetchall():
                calls.append(dict(zip(sel, rec)))
        finally:
            ch_conn.close()
    except sqlite3.Error:
        return []
    return calls


def scan_ios_backup(
    backup_dir: Path,
    since: str | None = None,
    until: str | None = None,
    carve_db: bool = True,
) -> dict[str, Any]:
    """Scan an unencrypted iOS backup directory for Telegram accounts, media, DB artifacts, and call logs."""
    if not backup_dir.is_dir():
        raise FileNotFoundError(f"iOS backup directory not found: {backup_dir}")

    info_plist = backup_dir / "Info.plist"
    manifest_plist = backup_dir / "Manifest.plist"
    manifest_db = backup_dir / "Manifest.db"

    device_info: dict[str, Any] = {"backup_dir": str(backup_dir)}
    if info_plist.is_file():
        with info_plist.open("rb") as fh:
            info = plistlib.load(fh)
        device_info.update(
            {
                "device_name": info.get("Device Name"),
                "product_type": info.get("Product Type"),
                "ios_version": info.get("Product Version"),
                "serial": info.get("Serial Number"),
                "last_backup_date": (
                    info["Last Backup Date"].isoformat(timespec="seconds")
                    if hasattr(info.get("Last Backup Date"), "isoformat")
                    else str(info.get("Last Backup Date") or "")
                ),
            }
        )

    is_encrypted = False
    if manifest_plist.is_file():
        with manifest_plist.open("rb") as fh:
            mp = plistlib.load(fh)
        is_encrypted = bool(mp.get("IsEncrypted", False))

    diagnostics: list[dict[str, str]] = []
    if is_encrypted:
        diagnostics.append(
            {
                "source": "iOS Backup Manifest.plist",
                "status": "restricted",
                "details": "Backup is encrypted (IsEncrypted=true). Disable backup encryption in Finder/iTunes and re-create a local backup.",
            }
        )
        return {
            "scanned_at": datetime.now().isoformat(timespec="seconds"),
            "since_filter": since,
            "until_filter": until,
            "device": device_info,
            "is_encrypted": True,
            "account_ids": [],
            "telegram_domains": [],
            "media_artifacts": [],
            "db_carving": [],
            "call_history_telegram": [],
            "diagnostics": diagnostics,
            "stats": {"total_telegram_files": 0, "filtered_media_files": 0},
        }

    if not manifest_db.is_file():
        raise FileNotFoundError(f"Manifest.db not found in {backup_dir} (cannot index unencrypted backup).")

    conn = sqlite3.connect(f"file:{manifest_db.resolve()}?mode=ro", uri=True)
    try:
        all_rows = conn.execute(
            "SELECT fileID, domain, relativePath, flags, file FROM Files"
        ).fetchall()
        call_history = _read_ios_call_history(backup_dir, conn)
    finally:
        conn.close()

    tg_rows = [
        r for r in all_rows
        if any(h in (r[1] or "").lower() for h in TELEGRAM_IOS_DOMAIN_HINTS)
    ]

    domains = sorted({r[1] for r in tg_rows if r[1]})
    account_ids: set[str] = set()
    media_artifacts: list[dict[str, Any]] = []
    db_candidates: list[tuple[str, str, Path]] = []

    for file_id, domain, rel_path, flags, file_blob in tg_rows:
        rel = rel_path or ""
        acc_m = re.search(r"account-(\d+)", rel)
        if acc_m:
            account_ids.add(acc_m.group(1))

        if flags == 2:  # directory entry in Manifest.db
            continue

        blob_path = _resolve_backup_blob(backup_dir, file_id)
        if not blob_path:
            continue

        size = blob_path.stat().st_size
        mtime_iso = _parse_manifest_mtime(file_blob if isinstance(file_blob, bytes) else None, blob_path)

        if rel.endswith(("db_sqlite", ".sqlite", ".db")) or "postbox/db/" in rel:
            if not rel.endswith(("-wal", "-shm")):
                db_candidates.append((domain, rel, blob_path))

        if "/media/" in rel or rel.endswith((".jpg", ".jpeg", ".png", ".mp4", ".mov", ".ogg", ".m4a", ".mp3", ".pdf")):
            day = mtime_iso[:10]
            if since and day and day < since:
                continue
            if until and day and day > until:
                continue
            with blob_path.open("rb") as fh:
                header_hex = fh.read(16).hex()
            media_artifacts.append(
                {
                    "file_id": file_id,
                    "domain": domain,
                    "relative_path": rel,
                    "name": rel.rsplit("/", 1)[-1],
                    "size": size,
                    "mtime_iso": mtime_iso,
                    "magic_type": classify_magic_hex(header_hex),
                }
            )

    db_carving_results: list[dict[str, Any]] = []
    recovered_usernames: set[str] = set()
    recovered_links: set[str] = set()
    if carve_db:
        for domain, rel, db_blob in db_candidates[:10]:
            res = carve_sqlite_file(db_blob)
            res["domain"] = domain
            res["relative_path"] = rel
            recovered_usernames.update(res["carved"]["usernames"])
            recovered_links.update(res["carved"]["tme_links"])
            db_carving_results.append(res)

    magic_counts = Counter(m["magic_type"] for m in media_artifacts)

    diagnostics.extend(
        [
            {
                "source": "iOS Backup Manifest.db (Telegram domains)",
                "status": "available" if tg_rows else "empty",
                "details": f"Found {len(tg_rows)} Telegram entries across domains: {', '.join(domains) or 'none'}.",
            },
            {
                "source": "iOS Telegram Postbox DB & WAL Carving",
                "status": "available" if db_candidates else "empty",
                "details": (
                    f"Inspected {len(db_carving_results)} DB files; carved {len(recovered_usernames)} @usernames "
                    f"and {len(recovered_links)} t.me links."
                ),
            },
            {
                "source": "iOS CallHistory.storedata (Telegram VoIP)",
                "status": "available" if call_history else "empty",
                "details": f"Matched {len(call_history)} Telegram VoIP call records.",
            },
        ]
    )

    return {
        "scanned_at": datetime.now().isoformat(timespec="seconds"),
        "since_filter": since,
        "until_filter": until,
        "device": device_info,
        "is_encrypted": False,
        "account_ids": sorted(account_ids),
        "telegram_domains": domains,
        "media_artifacts": sorted(media_artifacts, key=lambda m: m["mtime_iso"], reverse=True),
        "db_carving": db_carving_results,
        "recovered_usernames": sorted(recovered_usernames),
        "recovered_tme_links": sorted(recovered_links),
        "call_history_telegram": call_history,
        "diagnostics": diagnostics,
        "stats": {
            "total_telegram_entries": len(tg_rows),
            "filtered_media_files": len(media_artifacts),
            "filtered_media_bytes": sum(m["size"] for m in media_artifacts),
            "magic_counts": dict(magic_counts.most_common()),
        },
    }


def write_ios_reports(result: dict[str, Any], out_dir: Path) -> tuple[Path, Path]:
    """Write ios_scan.json and ios_report.md to out_dir."""
    out_dir.mkdir(parents=True, exist_ok=True)
    json_path = out_dir / "ios_scan.json"
    md_path = out_dir / "ios_report.md"

    json_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")

    dev = result.get("device", {})
    lines = [
        "# ChatRestore iOS Backup Forensic Report\n",
        f"- **Scanned at**: `{result['scanned_at']}`",
        f"- **Device**: `{dev.get('device_name') or 'Unknown'}` (`{dev.get('product_type') or '—'}`, iOS `{dev.get('ios_version') or '—'}`)",
        f"- **Encrypted**: `{'yes' if result.get('is_encrypted') else 'no'}`",
        f"- **Telegram Account IDs**: {', '.join(f'`{a}`' for a in result.get('account_ids', [])) or '—'}\n",
        "## 1. Recovery Diagnostics\n",
        "| Source | Status | Details |",
        "| :--- | :---: | :--- |",
    ]
    for d in result.get("diagnostics", []):
        lines.append(f"| `{d['source']}` | `{d['status']}` | {d['details'].replace('|', '\\|')} |")

    lines.append("\n## 2. Carved Usernames & Links\n")
    unames = result.get("recovered_usernames", [])
    links = result.get("recovered_tme_links", [])
    lines.append(f"- **@usernames ({len(unames)})**: {', '.join(unames[:50]) or 'none'}")
    lines.append(f"- **t.me links ({len(links)})**: {', '.join(links[:30]) or 'none'}\n")

    lines.append(f"## 3. Recovered Media Artifacts (`{len(result.get('media_artifacts', []))}`)\n")
    for mtype, cnt in result.get("stats", {}).get("magic_counts", {}).items():
        lines.append(f"- **{mtype}**: {cnt}")
    lines.append("")

    md_path.write_text("\n".join(lines), encoding="utf-8")
    return json_path, md_path
