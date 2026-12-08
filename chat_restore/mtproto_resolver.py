"""MTProto entity resolver and orphan media analyzer using Telethon."""

from __future__ import annotations

import asyncio
import json
import os
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from telethon import TelegramClient
from telethon.errors import FloodWaitError
from telethon.tl import functions, types

from .models import MtprotoSyncResult, OrphanMediaItem, ResolvedPeer

MEDIA_FILTERS = (
    types.InputMessagesFilterPhotoVideo,
    types.InputMessagesFilterVoice,
    types.InputMessagesFilterDocument,
    types.InputMessagesFilterRoundVideo,
    types.InputMessagesFilterMusic,
)


def to_signed_64(value: int) -> int:
    """Convert an unsigned 64-bit integer to signed 64-bit two's complement."""
    val = value & 0xFFFFFFFFFFFFFFFF
    return val - 0x10000000000000000 if val >= 0x8000000000000000 else val


def candidate_entity_keys(dialog_id: int) -> list[tuple[str, int]]:
    """Generate possible (entity_kind, raw_id) lookup keys for an Android Telegram dialog_id."""
    if dialog_id > 0:
        return [("user", dialog_id)]
    abs_id = abs(dialog_id)
    keys: list[tuple[str, int]] = [("chat", abs_id), ("channel", abs_id)]
    abs_str = str(abs_id)
    if abs_str.startswith("100") and len(abs_str) > 4:
        stripped = int(abs_str[3:])
        keys.append(("channel", stripped))
    return keys


def compute_orphan_media(
    artifacts: list[dict[str, Any]],
    live_document_ids: set[int],
    live_photo_ids: set[int],
    since: str | None = None,
    until: str | None = None,
) -> tuple[list[OrphanMediaItem], int]:
    """Compare local ADB artifacts against live MTProto media IDs to flag orphan candidates."""
    # Telegram Android names cached photos as -<photo_id>_<size>.jpg (negation) or signed 64-bit
    live_photo_variants: set[int] = set(live_photo_ids)
    for pid in live_photo_ids:
        live_photo_variants.add(-pid)
        live_photo_variants.add(abs(pid))
        live_photo_variants.add(to_signed_64(pid))

    orphans: list[OrphanMediaItem] = []
    matched_count = 0

    for art in artifacts:
        name = art.get("name", "")
        if name == ".nomedia":
            continue
        mtime_iso = art.get("mtime_iso", "")
        day = mtime_iso[:10]
        if since and day < since:
            continue
        if until and day > until:
            continue

        pattern_type = art.get("pattern_type", "named")
        doc_id = art.get("document_id")
        vol_id = art.get("volume_id")

        if pattern_type == "dc_doc" and doc_id is not None:
            if int(doc_id) in live_document_ids:
                matched_count += 1
                continue
            orphans.append(
                OrphanMediaItem(
                    path=art["path"],
                    name=name,
                    bucket=art.get("bucket", ""),
                    size=int(art.get("size", 0)),
                    mtime_iso=mtime_iso,
                    match_key_type="document_id",
                    match_key_value=str(doc_id),
                    magic_type=art.get("magic_type"),
                )
            )
        elif pattern_type == "volume_local" and vol_id is not None:
            if int(vol_id) in live_photo_variants:
                matched_count += 1
                continue
            orphans.append(
                OrphanMediaItem(
                    path=art["path"],
                    name=name,
                    bucket=art.get("bucket", ""),
                    size=int(art.get("size", 0)),
                    mtime_iso=mtime_iso,
                    match_key_type="photo_or_volume_id",
                    match_key_value=str(vol_id),
                    magic_type=art.get("magic_type"),
                )
            )
        elif pattern_type == "local_draft":
            orphans.append(
                OrphanMediaItem(
                    path=art["path"],
                    name=name,
                    bucket=art.get("bucket", ""),
                    size=int(art.get("size", 0)),
                    mtime_iso=mtime_iso,
                    match_key_type="local_draft",
                    match_key_value=str(vol_id or name),
                    magic_type=art.get("magic_type"),
                    status="LOCAL_DRAFT_ARTIFACT",
                )
            )
        else:
            orphans.append(
                OrphanMediaItem(
                    path=art["path"],
                    name=name,
                    bucket=art.get("bucket", ""),
                    size=int(art.get("size", 0)),
                    mtime_iso=mtime_iso,
                    match_key_type="named",
                    match_key_value=name,
                    magic_type=art.get("magic_type"),
                    status="NAMED_FILE_UNMATCHED",
                )
            )

    orphans.sort(key=lambda item: item.mtime_iso, reverse=True)
    return orphans, matched_count


def _extract_entity_info(entity: Any, source: str) -> tuple[tuple[str, int], dict[str, Any]]:
    """Normalize a Telethon User/Chat/Channel entity into a lookup key and metadata dict."""
    if isinstance(entity, types.User):
        full_name = " ".join(p for p in (entity.first_name, entity.last_name) if p).strip()
        if entity.deleted:
            full_name = full_name or "(Deleted Account)"
        key = ("user", int(entity.id))
        return key, {
            "name": full_name or None,
            "username": entity.username,
            "phone": entity.phone,
            "is_bot": bool(entity.bot),
            "entity_type": "bot" if entity.bot else "user",
            "source": source,
        }
    if isinstance(entity, types.Chat):
        return ("chat", int(entity.id)), {
            "name": entity.title,
            "username": None,
            "phone": None,
            "is_bot": False,
            "entity_type": "chat",
            "source": source,
        }
    if isinstance(entity, types.Channel):
        etype = "supergroup" if getattr(entity, "megagroup", False) else "channel"
        return ("channel", int(entity.id)), {
            "name": entity.title,
            "username": getattr(entity, "username", None),
            "phone": None,
            "is_bot": False,
            "entity_type": etype,
            "source": source,
        }
    raise TypeError(f"Unsupported entity type: {type(entity)}")


def _parse_date_bound(date_str: str | None, end_of_day: bool = False) -> datetime | None:
    if not date_str:
        return None
    dt = datetime.strptime(date_str, "%Y-%m-%d").replace(tzinfo=timezone.utc)
    if end_of_day:
        dt = dt + timedelta(days=1) - timedelta(seconds=1)
    return dt


class MtprotoRecoveryRunner:
    """Connects to Telegram MTProto API locally to resolve ADB IDs and find orphan media."""

    def __init__(
        self,
        api_id: int | None = None,
        api_hash: str | None = None,
        phone: str | None = None,
        session_path: Path | None = None,
        use_qr: bool = False,
    ) -> None:
        load_dotenv()
        raw_api_id = api_id or os.getenv("TG_API_ID")
        raw_api_hash = api_hash or os.getenv("TG_API_HASH")
        if not raw_api_id or not raw_api_hash:
            raise ValueError(
                "Missing TG_API_ID / TG_API_HASH. Set them in .env (see .env.example) or environment."
            )
        self.api_id = int(raw_api_id)
        self.api_hash = raw_api_hash.strip()
        self.phone = (phone or os.getenv("TG_PHONE") or "").strip() or None
        session_name = os.getenv("TG_SESSION_NAME", "chatrestore_session").strip() or "chatrestore_session"
        self.session_path = session_path or (Path("output/sessions") / session_name)
        self.session_path.parent.mkdir(parents=True, exist_ok=True)
        self.use_qr = use_qr

    async def _authorize(self, client: TelegramClient) -> None:
        await client.connect()
        if await client.is_user_authorized():
            return
        if self.use_qr:
            qr_login = await client.qr_login()
            print("Scan this QR URL in Telegram (Settings -> Devices -> Link Desktop Device):")
            print(qr_login.url)
            await qr_login.wait(timeout=180)
            return
        await client.start(phone=self.phone)

    async def sync(
        self,
        adb_scan: dict[str, Any] | None = None,
        adb_scan_path: str | None = None,
        media_since: str | None = None,
        media_until: str | None = None,
        scan_groups: bool = False,
        progress: bool = True,
        skip_media: bool = False,
        extra_sync_paths: list[str] | None = None,
    ) -> MtprotoSyncResult:
        """Fetch live dialogs, resolve ADB-recovered IDs, and detect orphan media files."""
        def log_progress(msg: str) -> None:
            if progress:
                print(msg, flush=True)

        client = TelegramClient(str(self.session_path), self.api_id, self.api_hash)
        try:
            await self._authorize(client)
            me = await client.get_me()
            self_info = {
                "id": int(me.id),
                "username": me.username,
                "first_name": me.first_name,
                "last_name": me.last_name,
            }

            entity_cache: dict[tuple[str, int], dict[str, Any]] = {}
            active_keys: set[tuple[str, int]] = set()
            archived_keys: set[tuple[str, int]] = set()
            all_dialogs: list[Any] = []

            def register_entity(ent: Any, source: str) -> None:
                if ent is None:
                    return
                try:
                    k, info = _extract_entity_info(ent, source)
                except TypeError:
                    return
                existing = entity_cache.get(k)
                if existing is None or (not existing.get("name") and info.get("name")):
                    entity_cache[k] = info

            # 1. Active (folder=0) and Archived (folder=1) dialogs
            log_progress("[1/5] Fetching active and archived dialogs...")
            for folder_id, target_set, label in (
                (0, active_keys, "active_dialogs"),
                (1, archived_keys, "archived_dialogs"),
            ):
                async for dialog in client.iter_dialogs(folder=folder_id):
                    all_dialogs.append(dialog)
                    register_entity(dialog.entity, label)
                    try:
                        k, _ = _extract_entity_info(dialog.entity, label)
                        target_set.add(k)
                    except TypeError:
                        pass
            log_progress(
                f"      -> active={len(active_keys)}, archived={len(archived_keys)}, "
                f"entities={len(entity_cache)}"
            )

            # 2. Contacts, Blocked, TopPeers, Phone Call Logs, Saved Messages forwards
            log_progress("[2/5] Fetching contacts, blocked users, top peers, call history, Saved Messages...")
            contacts_res = await client(functions.contacts.GetContactsRequest(hash=0))
            for u in getattr(contacts_res, "users", []):
                register_entity(u, "contacts")

            try:
                blocked_res = await client(functions.contacts.GetBlockedRequest(offset=0, limit=200))
                for u in getattr(blocked_res, "users", []):
                    register_entity(u, "blocked")
                for c in getattr(blocked_res, "chats", []):
                    register_entity(c, "blocked")
            except FloodWaitError as exc:
                log_progress(f"      -> FloodWait {exc.seconds}s on blocked users, waiting...")
                await asyncio.sleep(exc.seconds + 1)

            try:
                top_res = await client(
                    functions.contacts.GetTopPeersRequest(
                        correspondents=True,
                        bots_pm=True,
                        groups=True,
                        channels=True,
                        phone_calls=True,
                        offset=0,
                        limit=100,
                        hash=0,
                    )
                )
                for u in getattr(top_res, "users", []):
                    register_entity(u, "top_peers")
                for c in getattr(top_res, "chats", []):
                    register_entity(c, "top_peers")
            except Exception:
                pass

            # Phone calls (often retains peer entities even if chat was cleared)
            try:
                async for msg in client.iter_messages(None, filter=types.InputMessagesFilterPhoneCalls, limit=200):
                    if msg.sender:
                        register_entity(msg.sender, "call_history")
                    if msg.chat:
                        register_entity(msg.chat, "call_history")
            except Exception:
                pass

            # Saved Messages forward/reply origins (deduplicated)
            seen_fwd_keys: set[str] = set()
            try:
                async for msg in client.iter_messages("me", limit=500):
                    if msg.fwd_from and msg.fwd_from.from_id:
                        fwd_key = repr(msg.fwd_from.from_id)
                        if fwd_key in seen_fwd_keys:
                            continue
                        seen_fwd_keys.add(fwd_key)
                        try:
                            ent = await client.get_entity(msg.fwd_from.from_id)
                            register_entity(ent, "saved_messages_forward")
                        except Exception:
                            pass
            except Exception:
                pass
            log_progress(f"      -> entities after contacts/calls/saved={len(entity_cache)}")

            # Optional: scan group participants for active groups/supergroups
            if scan_groups:
                group_dialogs = [
                    d for d in all_dialogs
                    if isinstance(d.entity, (types.Chat, types.Channel))
                    and (isinstance(d.entity, types.Chat) or getattr(d.entity, "megagroup", False))
                ]
                log_progress(f"[2b/5] Scanning group participants across {len(group_dialogs)} groups...")
                for idx, dialog in enumerate(group_dialogs, 1):
                    ent = dialog.entity
                    log_progress(
                        f"      -> group {idx}/{len(group_dialogs)}: {getattr(ent, 'title', ent.id)} "
                        f"(entities={len(entity_cache)})"
                    )
                    try:
                        async for user in client.iter_participants(ent, limit=200):
                            register_entity(user, f"group_member:{getattr(ent, 'title', ent.id)}")
                        async for msg in client.iter_messages(ent, limit=200):
                            if msg.sender:
                                register_entity(msg.sender, f"group_sender:{getattr(ent, 'title', ent.id)}")
                    except FloodWaitError as exc:
                        log_progress(f"      -> FloodWait {exc.seconds}s on group members, waiting...")
                        await asyncio.sleep(exc.seconds + 1)
                    except Exception:
                        continue

            # 3. Cross-reference ADB-recovered dialog IDs
            log_progress("[3/5] Cross-referencing ADB dialog IDs...")
            adb_dialogs = (adb_scan or {}).get("dialogs", [])
            resolved_peers: list[ResolvedPeer] = []

            for d in adb_dialogs:
                did = int(d["dialog_id"])
                keys = candidate_entity_keys(did)
                matched_key = next((k for k in keys if k in entity_cache), None)
                in_active = any(k in active_keys for k in keys)
                in_archived = any(k in archived_keys for k in keys)

                if matched_key:
                    info = entity_cache[matched_key]
                    if in_active:
                        status = "ACTIVE_DIALOG"
                    elif in_archived:
                        status = "ARCHIVED_DIALOG"
                    else:
                        status = "DELETED_CHAT_RESOLVED"
                    peer = ResolvedPeer(
                        dialog_id=did,
                        kind=d.get("kind", ""),
                        status=status,
                        name=info.get("name"),
                        username=info.get("username"),
                        phone=info.get("phone"),
                        is_bot=info.get("is_bot"),
                        entity_type=info.get("entity_type"),
                        resolution_source=info.get("source"),
                        deep_link=f"https://t.me/{info['username']}" if info.get("username") else None,
                        slot_hints=d.get("slot_hints", []),
                        in_latest_pool=bool(d.get("in_latest_pool")),
                        event_count=int(d.get("event_count", 0)),
                        first_event_ts=d.get("first_event_ts"),
                        last_event_ts=d.get("last_event_ts"),
                        min_token=d.get("min_token"),
                        max_token=d.get("max_token"),
                    )
                else:
                    deep_link = f"tg://openmessage?user_id={did}" if did > 0 else None
                    peer = ResolvedPeer(
                        dialog_id=did,
                        kind=d.get("kind", ""),
                        status="DELETED_CHAT_UNRESOLVED",
                        deep_link=deep_link,
                        slot_hints=d.get("slot_hints", []),
                        in_latest_pool=bool(d.get("in_latest_pool")),
                        event_count=int(d.get("event_count", 0)),
                        first_event_ts=d.get("first_event_ts"),
                        last_event_ts=d.get("last_event_ts"),
                        min_token=d.get("min_token"),
                        max_token=d.get("max_token"),
                    )
                resolved_peers.append(peer)

            step3_counts = Counter(p.status for p in resolved_peers)
            log_progress(
                f"      -> ACTIVE={step3_counts.get('ACTIVE_DIALOG', 0)}, "
                f"ARCHIVED={step3_counts.get('ARCHIVED_DIALOG', 0)}, "
                f"DELETED_RESOLVED={step3_counts.get('DELETED_CHAT_RESOLVED', 0)}, "
                f"DELETED_UNRESOLVED={step3_counts.get('DELETED_CHAT_UNRESOLVED', 0)}"
            )

            # 4. Collect live media IDs across active + archived dialogs (with +/-14d buffer)
            live_doc_ids: set[int] = set()
            live_photo_ids: set[int] = set()

            since_dt = _parse_date_bound(media_since, end_of_day=False)
            until_dt = _parse_date_bound(media_until, end_of_day=True)
            buf_since = since_dt - timedelta(days=14) if since_dt else None
            buf_until = until_dt + timedelta(days=14) if until_dt else None

            if skip_media:
                log_progress("[4/5] Skipping live media indexing (--skip-media).")
            else:
                eligible_dialogs = [
                    d for d in all_dialogs
                    if not (buf_since and getattr(d, "date", None) and d.date < buf_since)
                ]
                log_progress(
                    f"[4/5] Indexing live media across {len(eligible_dialogs)}/{len(all_dialogs)} "
                    f"eligible dialogs..."
                )
                for idx, dialog in enumerate(eligible_dialogs, 1):
                    if idx == 1 or idx % 10 == 0 or idx == len(eligible_dialogs):
                        log_progress(
                            f"      -> dialog {idx}/{len(eligible_dialogs)} "
                            f"(docs={len(live_doc_ids)}, photos={len(live_photo_ids)})"
                        )
                    for filt in MEDIA_FILTERS:
                        try:
                            async for msg in client.iter_messages(
                                dialog.entity,
                                filter=filt,
                                offset_date=buf_until,
                                limit=500,
                            ):
                                if buf_since and msg.date and msg.date < buf_since:
                                    break
                                media = msg.media
                                if isinstance(media, types.MessageMediaPhoto) and isinstance(media.photo, types.Photo):
                                    live_photo_ids.add(int(media.photo.id))
                                elif isinstance(media, types.MessageMediaDocument) and isinstance(
                                    media.document, types.Document
                                ):
                                    live_doc_ids.add(int(media.document.id))
                        except FloodWaitError as exc:
                            log_progress(f"      -> FloodWait {exc.seconds}s during media scan, waiting...")
                            await asyncio.sleep(exc.seconds + 1)
                        except Exception:
                            continue

            # 5. Merge optional extra-account sync files and diff against ADB artifacts
            log_progress("[5/5] Computing orphan media diff...")
            extra_active_ids: set[int] = set()
            for extra_path_str in extra_sync_paths or []:
                extra_path = Path(extra_path_str)
                if not extra_path.is_file():
                    continue
                extra_data = json.loads(extra_path.read_text(encoding="utf-8"))
                for peer in extra_data.get("resolved_peers", []):
                    if peer.get("status") in ("ACTIVE_DIALOG", "ARCHIVED_DIALOG"):
                        extra_active_ids.add(int(peer["dialog_id"]))
                extra_stats = extra_data.get("stats", {})
                live_doc_ids.update(int(x) for x in extra_stats.get("live_document_ids", []))
                live_photo_ids.update(int(x) for x in extra_stats.get("live_photo_ids", []))

            if extra_active_ids:
                for peer in resolved_peers:
                    if peer.status == "DELETED_CHAT_UNRESOLVED" and peer.dialog_id in extra_active_ids:
                        peer.status = "OTHER_ACCOUNT_ACTIVE"

            artifacts = (adb_scan or {}).get("artifacts", [])
            orphan_media, matched_media_count = compute_orphan_media(
                artifacts=artifacts,
                live_document_ids=live_doc_ids,
                live_photo_ids=live_photo_ids,
                since=media_since,
                until=media_until,
            )

            status_counts = Counter(p.status for p in resolved_peers)
            orphan_buckets = Counter(m.bucket for m in orphan_media)

            return MtprotoSyncResult(
                synced_at=datetime.now().isoformat(timespec="seconds"),
                self_user=self_info,
                adb_scan_path=adb_scan_path,
                media_since=media_since,
                media_until=media_until,
                active_dialogs_count=len(active_keys),
                archived_dialogs_count=len(archived_keys),
                entity_cache_size=len(entity_cache),
                live_document_ids_count=len(live_doc_ids),
                live_photo_ids_count=len(live_photo_ids),
                resolved_peers=resolved_peers,
                orphan_media=orphan_media,
                matched_media_count=matched_media_count,
                stats={
                    "peer_status_counts": dict(status_counts),
                    "orphan_bucket_counts": dict(orphan_buckets.most_common()),
                    "orphan_total_bytes": sum(m.size for m in orphan_media),
                    "live_document_ids": sorted(live_doc_ids),
                    "live_photo_ids": sorted(live_photo_ids),
                },
            )
        finally:
            await client.disconnect()
