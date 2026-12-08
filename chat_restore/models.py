"""Data models for ChatRestore Stage 1 ADB forensics and MTProto recovery."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class DeviceInfo:
    """Connected Android device metadata."""

    serial: str
    model: str
    android_release: str
    sdk_int: str
    fingerprint: str
    is_rooted: bool
    telegram_version: str | None = None
    telegram_version_code: str | None = None
    first_install_time: str | None = None
    last_update_time: str | None = None
    android_users: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class AccountSlot:
    """Telegram multi-account slot inferred from Android account & notification metadata."""

    slot_index: int | None
    display_name: str
    account_id: str | None = None
    channel_group_ids: list[str] = field(default_factory=list)
    confidence: str = "medium"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class RecoveredDialog:
    """Telegram dialog ID recovered from Android system dumps (UsageStats, notifications)."""

    dialog_id: int
    kind: str  # "user_or_bot" | "group_channel_or_secret"
    prefixes: list[str] = field(default_factory=list)
    slot_hints: list[str] = field(default_factory=list)
    event_count: int = 0
    first_event_ts: str | None = None
    last_event_ts: str | None = None
    token_count: int = 0
    min_token: int | None = None
    max_token: int | None = None
    current_pool_index: int | None = None
    in_latest_pool: bool = False
    source: str = "usagestats"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class MediaArtifact:
    """Telegram file or cache entry found on accessible Android storage."""

    path: str
    name: str
    bucket: str
    size: int
    mtime_iso: str
    pattern_type: str  # "dc_doc" | "volume_local" | "local_draft" | "named"
    dc_id: int | None = None
    document_id: int | None = None
    volume_id: int | None = None
    local_id: int | None = None
    extension: str = ""
    magic_type: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class DiagnosticEntry:
    """Availability status of an Android forensic source."""

    source: str
    status: str  # "available" | "restricted" | "disabled" | "empty"
    details: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class AdbScanResult:
    """Complete result of an Android ADB forensic scan."""

    scanned_at: str
    since_filter: str | None
    until_filter: str | None
    device: DeviceInfo
    account_ids: list[str]
    slots: list[AccountSlot]
    dialogs: list[RecoveredDialog]
    artifacts: list[MediaArtifact]
    diagnostics: list[DiagnosticEntry]
    stats: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "scanned_at": self.scanned_at,
            "since_filter": self.since_filter,
            "until_filter": self.until_filter,
            "device": self.device.to_dict(),
            "account_ids": self.account_ids,
            "slots": [s.to_dict() for s in self.slots],
            "dialogs": [d.to_dict() for d in self.dialogs],
            "artifacts": [a.to_dict() for a in self.artifacts],
            "diagnostics": [d.to_dict() for d in self.diagnostics],
            "stats": self.stats,
        }


@dataclass
class ResolvedPeer:
    """Cross-referenced ADB dialog ID resolved via MTProto API."""

    dialog_id: int
    kind: str
    status: str  # "ACTIVE_DIALOG" | "ARCHIVED_DIALOG" | "DELETED_CHAT_RESOLVED" | "DELETED_CHAT_UNRESOLVED"
    name: str | None = None
    username: str | None = None
    phone: str | None = None
    is_bot: bool | None = None
    entity_type: str | None = None  # "user" | "bot" | "chat" | "channel" | "supergroup"
    resolution_source: str | None = None
    deep_link: str | None = None
    slot_hints: list[str] = field(default_factory=list)
    in_latest_pool: bool = False
    event_count: int = 0
    first_event_ts: str | None = None
    last_event_ts: str | None = None
    min_token: int | None = None
    max_token: int | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class OrphanMediaItem:
    """Local Telegram media/cache artifact not matched to any live MTProto dialog message."""

    path: str
    name: str
    bucket: str
    size: int
    mtime_iso: str
    match_key_type: str  # "document_id" | "photo_or_volume_id" | "local_draft" | "named"
    match_key_value: str
    magic_type: str | None = None
    status: str = "ORPHAN_CANDIDATE"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class MtprotoSyncResult:
    """Complete result of MTProto resolution and orphan media diff."""

    synced_at: str
    self_user: dict[str, Any]
    adb_scan_path: str | None
    media_since: str | None
    media_until: str | None
    active_dialogs_count: int
    archived_dialogs_count: int
    entity_cache_size: int
    live_document_ids_count: int
    live_photo_ids_count: int
    resolved_peers: list[ResolvedPeer]
    orphan_media: list[OrphanMediaItem]
    matched_media_count: int
    stats: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "synced_at": self.synced_at,
            "self_user": self.self_user,
            "adb_scan_path": self.adb_scan_path,
            "media_since": self.media_since,
            "media_until": self.media_until,
            "active_dialogs_count": self.active_dialogs_count,
            "archived_dialogs_count": self.archived_dialogs_count,
            "entity_cache_size": self.entity_cache_size,
            "live_document_ids_count": self.live_document_ids_count,
            "live_photo_ids_count": self.live_photo_ids_count,
            "resolved_peers": [p.to_dict() for p in self.resolved_peers],
            "orphan_media": [m.to_dict() for m in self.orphan_media],
            "matched_media_count": self.matched_media_count,
            "stats": self.stats,
        }
