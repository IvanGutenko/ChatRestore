"""Unit tests for SQLite/WAL carver, iOS backup scanner, and CSV/HTML exporters."""

from __future__ import annotations

import plistlib
import sqlite3
from pathlib import Path

from chat_restore.exporter import export_contacts_csv, export_html_dashboard
from chat_restore.ios_scanner import scan_ios_backup, write_ios_reports
from chat_restore.sqlite_carver import carve_sqlite_file


def test_carve_sqlite_and_wal(tmp_path: Path) -> None:
    db_path = tmp_path / "cache4.db"
    conn = sqlite3.connect(db_path)
    conn.execute("CREATE TABLE users (uid INTEGER PRIMARY KEY, name TEXT)")
    conn.execute("INSERT INTO users VALUES (101, 'Alice @alice_dev +15551234567')")
    conn.commit()
    conn.close()

    wal_path = Path(f"{db_path}-wal")
    wal_path.write_bytes(b"\x00\x01deleted message mentioning @bob_deleted and https://t.me/deleted_group\x00")

    res = carve_sqlite_file(db_path)
    assert any(t["name"] == "users" and t["rows"] == 1 for t in res["tables"])
    assert "@alice_dev" in res["carved"]["usernames"]
    assert "@bob_deleted" in res["carved"]["usernames"]
    assert "https://t.me/deleted_group" in res["carved"]["tme_links"]
    assert "+15551234567" in res["carved"]["phones"]


def _build_synthetic_ios_backup(backup_dir: Path, encrypted: bool = False) -> None:
    backup_dir.mkdir(parents=True, exist_ok=True)
    with (backup_dir / "Info.plist").open("wb") as fh:
        plistlib.dump({"Device Name": "Test iPhone", "Product Type": "iPhone15,2", "Product Version": "18.1"}, fh)
    with (backup_dir / "Manifest.plist").open("wb") as fh:
        plistlib.dump({"IsEncrypted": encrypted}, fh)

    if encrypted:
        return

    # Create hashed media & SQLite blobs
    img_id = "aa11111111111111111111111111111111111111"
    (backup_dir / "aa").mkdir(exist_ok=True)
    (backup_dir / "aa" / img_id).write_bytes(b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x01\x00\x48")

    db_id = "bb22222222222222222222222222222222222222"
    (backup_dir / "bb").mkdir(exist_ok=True)
    db_file = backup_dir / "bb" / db_id
    c = sqlite3.connect(db_file)
    c.execute("CREATE TABLE t7 (key BLOB, value BLOB)")
    c.execute("INSERT INTO t7 VALUES (X'01', ?)", (b"contact @ios_recovered_user https://t.me/ios_channel",))
    c.commit()
    c.close()

    ch_id = "cc33333333333333333333333333333333333333"
    (backup_dir / "cc").mkdir(exist_ok=True)
    ch_db = backup_dir / "cc" / ch_id
    ch = sqlite3.connect(ch_db)
    ch.execute("CREATE TABLE ZCALLRECORD (ZADDRESS TEXT, ZNAME TEXT, ZSERVICE_PROVIDER TEXT, ZDURATION REAL, ZDATE REAL)")
    ch.execute("INSERT INTO ZCALLRECORD VALUES ('@caller_tg', 'Caller', 'ph.telegra.Telegraph', 42.0, 750000000.0)")
    ch.commit()
    ch.close()

    manifest = sqlite3.connect(backup_dir / "Manifest.db")
    manifest.execute("CREATE TABLE Files (fileID TEXT PRIMARY KEY, domain TEXT, relativePath TEXT, flags INTEGER, file BLOB)")
    manifest.execute(
        "INSERT INTO Files VALUES (?, ?, ?, 1, NULL)",
        (img_id, "AppDomainGroup-group.ph.telegra.Telegraph", "telegram-data/account-1111111111/postbox/media/photo.jpg"),
    )
    manifest.execute(
        "INSERT INTO Files VALUES (?, ?, ?, 1, NULL)",
        (db_id, "AppDomainGroup-group.ph.telegra.Telegraph", "telegram-data/account-1111111111/postbox/db/db_sqlite"),
    )
    manifest.execute(
        "INSERT INTO Files VALUES (?, ?, ?, 1, NULL)",
        (ch_id, "HomeDomain", "Library/CallHistoryDB/CallHistory.storedata"),
    )
    manifest.commit()
    manifest.close()


def test_scan_ios_backup_encrypted_and_unencrypted(tmp_path: Path) -> None:
    enc_dir = tmp_path / "enc_backup"
    _build_synthetic_ios_backup(enc_dir, encrypted=True)
    enc_res = scan_ios_backup(enc_dir)
    assert enc_res["is_encrypted"] is True
    assert enc_res["diagnostics"][0]["status"] == "restricted"

    ok_dir = tmp_path / "ok_backup"
    _build_synthetic_ios_backup(ok_dir, encrypted=False)
    res = scan_ios_backup(ok_dir)
    assert res["is_encrypted"] is False
    assert res["account_ids"] == ["1111111111"]
    assert res["stats"]["filtered_media_files"] == 1
    assert res["media_artifacts"][0]["magic_type"] == "JPEG image"
    assert "@ios_recovered_user" in res["recovered_usernames"]
    assert "https://t.me/ios_channel" in res["recovered_tme_links"]
    assert len(res["call_history_telegram"]) == 1

    out_dir = tmp_path / "ios_out"
    json_p, md_p = write_ios_reports(res, out_dir)
    assert json_p.is_file() and md_p.is_file()


def test_exporters_csv_and_html(tmp_path: Path) -> None:
    peers = [
        {
            "dialog_id": 1001,
            "status": "DELETED_CHAT_RESOLVED",
            "entity_type": "user",
            "name": "<script>alert(1)</script> Alice",
            "username": "alice_tg",
            "phone": "+10000000001",
            "resolution_source": "contacts",
            "deep_link": "https://t.me/alice_tg",
            "slot_hints": ["slot_0"],
        }
    ]
    csv_path = export_contacts_csv(peers, tmp_path / "contacts.csv")
    csv_txt = csv_path.read_text(encoding="utf-8-sig")
    assert "@alice_tg" in csv_txt

    html_path = export_html_dashboard(
        adb_data={"diagnostics": [{"source": "usagestats", "status": "available", "details": "ok"}]},
        mtproto_data={"resolved_peers": peers, "orphan_media": []},
        ios_data=None,
        html_path=tmp_path / "dashboard.html",
    )
    html_txt = html_path.read_text(encoding="utf-8")
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html_txt
    assert "<script>alert(1)</script>" not in html_txt
    assert "https://t.me/alice_tg" in html_txt
