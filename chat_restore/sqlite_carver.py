"""Read-only SQLite and WAL forensic carver for Telegram databases (iOS Postbox & rooted Android cache4.db)."""

from __future__ import annotations

import re
import sqlite3
from pathlib import Path
from typing import Any

MENTION_RE = re.compile(rb"(?<![A-Za-z0-9_.])@[A-Za-z][A-Za-z0-9_]{3,31}\b")
TME_LINK_RE = re.compile(rb"https?://t\.me/[A-Za-z0-9_/+]{3,64}")
PHONE_RE = re.compile(rb"(?<!\d)\+[1-9]\d{9,14}(?!\d)")
UTF8_RUN_RE = re.compile(rb"[ -~\xd0-\xdf\x80-\xbf]{12,180}")

NOISE_HANDLES = {
    "@gmail",
    "@yahoo",
    "@icloud",
    "@outlook",
    "@yandex",
    "@mail",
    "@proton",
    "@override",
    "@param",
    "@return",
}


def _scan_raw_bytes(data: bytes) -> dict[str, Any]:
    """Extract forensic indicators (@usernames, t.me links, phones, UTF-8 fragments) from raw SQLite/WAL bytes."""
    usernames: set[str] = set()
    for m in MENTION_RE.findall(data):
        val = m.decode("ascii", errors="ignore")
        if val.lower() not in NOISE_HANDLES:
            usernames.add(val)

    tme_links = {m.decode("ascii", errors="ignore") for m in TME_LINK_RE.findall(data)}
    phones = {m.decode("ascii", errors="ignore") for m in PHONE_RE.findall(data)}

    # Sample printable text runs (useful for carved unallocated/WAL message text)
    snippets: list[str] = []
    seen_snip: set[str] = set()
    for m in UTF8_RUN_RE.findall(data):
        try:
            text = m.decode("utf-8").strip()
        except UnicodeDecodeError:
            continue
        if len(text) < 14 or text.startswith(("CREATE ", "SELECT ", "PRAGMA ", "INSERT ")):
            continue
        if text not in seen_snip:
            seen_snip.add(text)
            snippets.append(text)
        if len(snippets) >= 120:
            break

    return {
        "usernames": sorted(usernames),
        "tme_links": sorted(tme_links),
        "phones": sorted(phones),
        "text_snippets": snippets,
    }


def carve_sqlite_file(db_path: Path, max_bytes: int = 64 * 1024 * 1024) -> dict[str, Any]:
    """Inspect a SQLite DB (and optional -wal) read-only and carve identifiers from raw/unallocated bytes."""
    if not db_path.is_file():
        raise FileNotFoundError(f"SQLite file not found: {db_path}")

    tables: list[dict[str, Any]] = []
    sqlite_error: str | None = None
    try:
        conn = sqlite3.connect(f"file:{db_path.resolve()}?mode=ro", uri=True)
        try:
            cur = conn.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")
            for (tname,) in cur.fetchall():
                safe_name = tname.replace('"', '""')
                try:
                    cnt = conn.execute(f'SELECT COUNT(*) FROM "{safe_name}"').fetchone()[0]
                except sqlite3.Error:
                    cnt = None
                tables.append({"name": tname, "rows": cnt})
        finally:
            conn.close()
    except sqlite3.Error as exc:
        sqlite_error = str(exc)

    raw_chunks: list[bytes] = []
    files_scanned: list[str] = []
    for candidate in (db_path, Path(f"{db_path}-wal")):
        if candidate.is_file():
            raw_chunks.append(candidate.read_bytes()[:max_bytes])
            files_scanned.append(str(candidate))

    carved = _scan_raw_bytes(b"\n".join(raw_chunks))
    return {
        "db_path": str(db_path),
        "files_scanned": files_scanned,
        "sqlite_error": sqlite_error,
        "tables": tables,
        "carved": carved,
    }
