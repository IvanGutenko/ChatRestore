"""Unit tests for ChatRestore Stage 1 parsers, magic-byte classifier, and orphan diff."""

from __future__ import annotations

from chat_restore.adb_scanner import (
    classify_magic_hex,
    parse_accounts_and_slots,
    parse_telegram_filename,
    parse_usagestats_dialogs,
)
from chat_restore.chat_search import match_dating_intent
from chat_restore.mtproto_resolver import (
    candidate_entity_keys,
    compute_orphan_media,
    to_signed_64,
)


def test_parse_accounts_and_slots() -> None:
    account_dump = """
    Account {name=1111111111, type=org.telegram.messenger}
    Account {name=2222222222, type=org.telegram.messenger}
    Account {name=other, type=com.google}
    """
    notif_dump = """
      AppSettings: org.telegram.messenger (10260) importance=DEFAULT
        NotificationChannelGroup{mId='private0', mName=Private Chats (Alice), mDescription=, mBlocked=false}
        NotificationChannelGroup{mId='groups3', mName=Groups (Bob), mDescription=, mBlocked=false}
      AppSettings: com.whatsapp (10562)
        NotificationChannelGroup{mId='other9', mName=Other (Ignored), mDescription=, mBlocked=false}
    """
    accounts, slots = parse_accounts_and_slots(account_dump, notif_dump)
    assert accounts == ["1111111111", "2222222222"]
    assert len(slots) == 2
    assert slots[0].slot_index == 0
    assert slots[0].display_name == "Alice"
    assert slots[1].slot_index == 3
    assert slots[1].display_name == "Bob"


def test_parse_usagestats_dialogs_events_and_tokens() -> None:
    sample = """
    time="2026-12-07 18:00:28" type=SHORTCUT_INVOCATION package=org.telegram.messenger shortcutId=ndid_2222222222 flags=0x0
    time="2026-12-07 18:00:29" type=NOTIFICATION_INTERRUPTION package=org.telegram.messenger channelId=0channel_private_ia_123 flags=0x0
    time="2026-12-07 18:46:43" type=SHORTCUT_INVOCATION package=org.telegram.messenger shortcutId=ndid_-3333333333 flags=0x0
    time="2026-12-07 18:46:43" type=NOTIFICATION_INTERRUPTION package=org.telegram.messenger channelId=3channel_groups_b9fad_456 flags=0x0
      Token 35276: [org.telegram.messenger, ndid_777000, did3_2222222222, ndid_-1532114404]
      Token 38106: [org.telegram.messenger, ndid_6421741763, ndid_2222222222, ndid_-3333333333]
    """
    dialogs, meta = parse_usagestats_dialogs(sample)
    by_id = {d.dialog_id: d for d in dialogs}

    assert meta["max_token_id"] == 38106
    assert meta["latest_pool_count"] == 3
    assert meta["historical_only_count"] == 2

    assert 2222222222 in by_id
    d_acct = by_id[2222222222]
    assert d_acct.kind == "user_or_bot"
    assert d_acct.event_count == 1
    assert "slot_0" in d_acct.slot_hints
    assert "slot_3" in d_acct.slot_hints
    assert d_acct.in_latest_pool is True
    assert d_acct.current_pool_index == 1

    assert -3333333333 in by_id
    assert "slot_3" in by_id[-3333333333].slot_hints
    assert by_id[-1532114404].in_latest_pool is False


def test_parse_telegram_filename_patterns() -> None:
    ogg = parse_telegram_filename(
        "/sdcard/Android/data/org.telegram.messenger/files/Telegram/Telegram Audio/2_5215316824039665880.ogg",
        56719,
        "2025-09-12T15:12:00",
    )
    assert ogg.pattern_type == "dc_doc"
    assert ogg.dc_id == 2
    assert ogg.document_id == 5215316824039665880
    assert ogg.bucket == "Telegram Audio"
    assert ogg.extension == "ogg"

    noext = parse_telegram_filename(
        "/sdcard/Android/data/org.telegram.messenger/files/Telegram/Telegram Documents/2_5242360695504284438",
        1172,
        "2025-09-15T10:00:00",
    )
    assert noext.pattern_type == "dc_doc"
    assert noext.dc_id == 2
    assert noext.document_id == 5242360695504284438
    assert noext.extension == ""

    img = parse_telegram_filename(
        "/sdcard/Android/data/org.telegram.messenger/files/Telegram/Telegram Images/-5312371995779924193_121.jpg",
        193410,
        "2025-09-02T18:33:11",
    )
    assert img.pattern_type == "volume_local"
    assert img.volume_id == -5312371995779924193
    assert img.local_id == 121

    draft = parse_telegram_filename(
        "/sdcard/Android/data/org.telegram.messenger/cache/-2147483648_-211898.jpg",
        1390,
        "2026-12-01T12:07:38",
    )
    assert draft.pattern_type == "local_draft"


def test_classify_magic_hex() -> None:
    assert classify_magic_hex("ffd8ffe000104a464946000101010048") == "JPEG image"
    assert classify_magic_hex("89504e470d0a1a0a0000000d49484452") == "PNG image"
    assert classify_magic_hex("255044462d312e370a") == "PDF document"
    assert classify_magic_hex("4f67675300020000") == "OGG audio"
    assert classify_magic_hex("000000206674797069736f6d00000200") == "MP4 / MOV / M4A"
    assert classify_magic_hex("4944330400000000") == "MP3 audio"
    assert classify_magic_hex("504b030414000600") == "ZIP / Office (DOCX/XLSX)"
    assert classify_magic_hex("234558544d33550a23455854") == "HLS playlist (#EXTM3U)"


def test_candidate_entity_keys_and_orphan_diff() -> None:
    assert candidate_entity_keys(6430682500) == [("user", 6430682500)]
    assert candidate_entity_keys(-3705464858) == [("chat", 3705464858), ("channel", 3705464858)]
    assert candidate_entity_keys(-1001234567890) == [
        ("chat", 1001234567890),
        ("channel", 1001234567890),
        ("channel", 1234567890),
    ]

    unsigned_photo_id = 13134372077929627423
    signed_vol_id = to_signed_64(unsigned_photo_id)
    assert signed_vol_id < 0

    artifacts = [
        {
            "path": "/sdcard/.../2_111.ogg",
            "name": "2_111.ogg",
            "bucket": "Telegram Audio",
            "size": 1000,
            "mtime_iso": "2025-09-10T12:00:00",
            "pattern_type": "dc_doc",
            "document_id": 111,
        },
        {
            "path": "/sdcard/.../2_222.ogg",
            "name": "2_222.ogg",
            "bucket": "Telegram Audio",
            "size": 2000,
            "mtime_iso": "2025-09-11T12:00:00",
            "pattern_type": "dc_doc",
            "document_id": 222,
        },
        {
            "path": "/sdcard/.../photo_live.jpg",
            "name": "photo_live.jpg",
            "bucket": "Telegram Images",
            "size": 3000,
            "mtime_iso": "2025-09-12T12:00:00",
            "pattern_type": "volume_local",
            "volume_id": signed_vol_id,
        },
        {
            "path": "/sdcard/.../out_of_window.ogg",
            "name": "2_333.ogg",
            "bucket": "Telegram Audio",
            "size": 500,
            "mtime_iso": "2025-08-01T12:00:00",
            "pattern_type": "dc_doc",
            "document_id": 333,
        },
    ]

    orphans, matched = compute_orphan_media(
        artifacts=artifacts,
        live_document_ids={111},
        live_photo_ids={unsigned_photo_id},
        since="2025-09-01",
        until="2025-09-30",
    )
    assert matched == 2
    assert len(orphans) == 1
    assert orphans[0].name == "2_222.ogg"
    assert orphans[0].status == "ORPHAN_CANDIDATE"


def test_orphan_diff_matches_negated_photo_id() -> None:
    live_photo_id = 5312371995779924193
    artifacts = [
        {
            "path": "/sdcard/.../-5312371995779924193_121.jpg",
            "name": "-5312371995779924193_121.jpg",
            "bucket": "Telegram Images",
            "size": 12345,
            "mtime_iso": "2025-09-02T18:33:11",
            "pattern_type": "volume_local",
            "volume_id": -5312371995779924193,
        }
    ]
    orphans, matched = compute_orphan_media(
        artifacts=artifacts,
        live_document_ids=set(),
        live_photo_ids={live_photo_id},
        since="2025-09-01",
        until="2025-09-30",
    )
    assert matched == 1
    assert orphans == []


def test_match_dating_intent() -> None:
    tags, conf = match_dating_intent("Привет! Хочу с тобой познакомиться, ты из Дайвинчика?")
    assert conf == "high"
    assert "acquaint" in tags
    assert "daivinchik" in tags

    tags_med, conf_med = match_dating_intent("Ты очень красивая, давай погуляем сегодня, откуда ты?")
    assert conf_med == "medium"
    assert "beautiful" in tags_med
    assert "walk_invite" in tags_med

    tags_low, conf_low = match_dating_intent("Когда сможем встретиться по проекту?")
    assert conf_low == "low"
    assert "meetup_invite" in tags_low

    tags_none, conf_none = match_dating_intent("Скинь домашку по математике за 11 класс, пожалуйста")
    assert tags_none == []
    assert conf_none is None
