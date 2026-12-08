"""Read-only Android ADB forensic scanner for Telegram metadata and local media."""

from __future__ import annotations

import re
import subprocess
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any

from .models import (
    AccountSlot,
    AdbScanResult,
    DeviceInfo,
    DiagnosticEntry,
    MediaArtifact,
    RecoveredDialog,
)

TELEGRAM_SCAN_DIRS = (
    "/sdcard/Android/data/org.telegram.messenger/cache",
    "/sdcard/Android/data/org.telegram.messenger/files",
    "/sdcard/Android/media/org.telegram.messenger",
    "/sdcard/Pictures/Telegram",
    "/sdcard/Movies/Telegram",
    "/sdcard/Download/Telegram",
)

DC_DOC_EXT_RE = re.compile(r"^(\d+)_(\d+)(?:_\d+(?:_\w+)?)?\.([A-Za-z0-9_-]+)$")
DC_DOC_NOEXT_RE = re.compile(r"^(\d+)_(\d+)$")
VOL_LOCAL_RE = re.compile(r"^(-?\d+)_(-?\d+)\.([A-Za-z0-9_-]+)$")


class AdbError(RuntimeError):
    """Raised when ADB device communication fails."""


class AdbClient:
    """Thin read-only wrapper around the `adb` CLI."""

    def __init__(self, serial: str | None = None) -> None:
        self.serial = serial

    def _base_cmd(self) -> list[str]:
        return ["adb", "-s", self.serial] if self.serial else ["adb"]

    def get_connected_serial(self) -> str:
        """Return the active ADB device serial or raise AdbError."""
        proc = subprocess.run(
            ["adb", "devices"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=15,
        )
        if proc.returncode != 0:
            raise AdbError(proc.stderr.strip() or "adb devices failed")
        devices = []
        for line in proc.stdout.splitlines()[1:]:
            parts = line.split()
            if len(parts) >= 2 and parts[1] == "device":
                devices.append(parts[0])
        if not devices:
            raise AdbError("No authorized ADB device connected.")
        if self.serial:
            if self.serial not in devices:
                raise AdbError(f"Requested device {self.serial} not connected (found: {devices}).")
            return self.serial
        return devices[0]

    def shell(self, command: str, timeout: int = 90) -> str:
        """Execute a read-only `adb shell` command and return stdout."""
        proc = subprocess.run(
            [*self._base_cmd(), "shell", command],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )
        if proc.returncode != 0 and not proc.stdout:
            raise AdbError(proc.stderr.strip() or f"adb shell failed ({proc.returncode})")
        return proc.stdout

    def pull(self, remote_path: str, local_path: Path, timeout: int = 60) -> None:
        """Pull a single file from the device to local_path."""
        local_path.parent.mkdir(parents=True, exist_ok=True)
        proc = subprocess.run(
            [*self._base_cmd(), "pull", remote_path, str(local_path)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )
        if proc.returncode != 0:
            raise AdbError(proc.stderr.strip() or f"adb pull failed for {remote_path}")


def classify_magic_hex(hex_str: str) -> str:
    """Classify a file type from the hex representation of its header bytes."""
    h = hex_str.lower().replace(" ", "")
    if not h:
        return "empty"
    if h.startswith("ffd8ff"):
        return "JPEG image"
    if h.startswith("89504e470d0a1a0a"):
        return "PNG image"
    if h.startswith("47494638"):
        return "GIF image"
    if h.startswith("52494646") and len(h) >= 24 and h[16:24] == "57454250":
        return "WebP image"
    if h.startswith("1f8b08"):
        return "GZIP / TGS animated sticker"
    if h.startswith("255044462d"):
        return "PDF document"
    if h.startswith("504b0304") or h.startswith("504b0506"):
        return "ZIP / Office (DOCX/XLSX)"
    if h.startswith("4f676753"):
        return "OGG audio"
    if len(h) >= 16 and h[8:16] == "66747970":
        return "MP4 / MOV / M4A"
    if h.startswith("1a45dfa3"):
        return "WebM / MKV"
    if h.startswith("494433") or h.startswith("fffb") or h.startswith("fff3"):
        return "MP3 audio"
    if h.startswith("52617221"):
        return "RAR archive"
    if h.startswith("377abcaf271c"):
        return "7z archive"
    if h.startswith("234558544d3355"):
        return "HLS playlist (#EXTM3U)"
    if h.startswith("3c21444f") or h.startswith("3c68746d") or h.startswith("3c3f786d"):
        return "HTML / XML"
    try:
        raw = bytes.fromhex(h)
        if raw.startswith(b"{") and (b'"tgs"' in raw or b'"v":' in raw):
            return "Lottie JSON (.tgs)"
        if all((32 <= b <= 126) or b in (9, 10, 13) or b >= 0xC0 for b in raw):
            return "Text / UTF-8 / JSON"
    except ValueError:
        pass
    return f"Binary ({h[:8]})"


def _bucket_for_path(path: str) -> str:
    """Map an Android filesystem path to a canonical Telegram storage bucket."""
    if "/cache/acache/" in path:
        return "cache/acache"
    if "/cache/sharing/" in path:
        return "cache/sharing"
    if "/cache/" in path:
        return "cache"
    for folder in (
        "Telegram Images",
        "Telegram Video",
        "Telegram Documents",
        "Telegram Audio",
        "Telegram Files",
        "Telegram Stories",
    ):
        if f"/{folder}/" in path:
            return folder
    if "/Pictures/Telegram/" in path:
        return "Pictures/Telegram"
    if "/Movies/Telegram/" in path:
        return "Movies/Telegram"
    if "/Download/Telegram/" in path:
        return "Download/Telegram"
    return "other"


def parse_telegram_filename(path: str, size: int, mtime_iso: str) -> MediaArtifact:
    """Parse a Telegram file path into a structured MediaArtifact."""
    name = path.rsplit("/", 1)[-1]
    bucket = _bucket_for_path(path)
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""

    if name.startswith("-2147483648_"):
        vol_m = VOL_LOCAL_RE.match(name)
        return MediaArtifact(
            path=path,
            name=name,
            bucket=bucket,
            size=size,
            mtime_iso=mtime_iso,
            pattern_type="local_draft",
            volume_id=-2147483648,
            local_id=int(vol_m.group(2)) if vol_m else None,
            extension=ext,
        )

    m_dc = DC_DOC_EXT_RE.match(name)
    if m_dc:
        return MediaArtifact(
            path=path,
            name=name,
            bucket=bucket,
            size=size,
            mtime_iso=mtime_iso,
            pattern_type="dc_doc",
            dc_id=int(m_dc.group(1)),
            document_id=int(m_dc.group(2)),
            extension=m_dc.group(3).lower(),
        )

    m_dc_noext = DC_DOC_NOEXT_RE.match(name)
    if m_dc_noext:
        return MediaArtifact(
            path=path,
            name=name,
            bucket=bucket,
            size=size,
            mtime_iso=mtime_iso,
            pattern_type="dc_doc",
            dc_id=int(m_dc_noext.group(1)),
            document_id=int(m_dc_noext.group(2)),
            extension="",
        )

    m_vol = VOL_LOCAL_RE.match(name)
    if m_vol:
        return MediaArtifact(
            path=path,
            name=name,
            bucket=bucket,
            size=size,
            mtime_iso=mtime_iso,
            pattern_type="volume_local",
            volume_id=int(m_vol.group(1)),
            local_id=int(m_vol.group(2)),
            extension=m_vol.group(3).lower(),
        )

    return MediaArtifact(
        path=path,
        name=name,
        bucket=bucket,
        size=size,
        mtime_iso=mtime_iso,
        pattern_type="named",
        extension=ext,
    )


def parse_accounts_and_slots(account_dump: str, notification_dump: str) -> tuple[list[str], list[AccountSlot]]:
    """Extract Telegram account IDs and multi-account notification slots."""
    account_ids = sorted(
        set(re.findall(r"Account\s+\{name=([^,}]+),\s*type=org\.telegram\.messenger\}", account_dump))
    )

    lines = notification_dump.splitlines()
    in_tg = False
    slot_groups: dict[int, list[str]] = {}
    slot_names: dict[int, str] = {}

    for line in lines:
        if "AppSettings: org.telegram.messenger" in line:
            in_tg = True
            continue
        if in_tg and line.strip().startswith("AppSettings:"):
            break
        if not in_tg:
            continue

        gm = re.search(r"NotificationChannelGroup\{mId='([^']+)',\s*mName=([^,]+)", line)
        if not gm:
            continue
        gid, gname = gm.group(1), gm.group(2).strip()
        idx_m = re.search(r"(\d+)$", gid)
        if not idx_m:
            continue
        slot_idx = int(idx_m.group(1))
        slot_groups.setdefault(slot_idx, []).append(gid)
        # Group names look like "Private Chats (DisplayName)"
        paren = re.search(r"\(([^)]+)\)\s*$", gname)
        if paren and slot_idx not in slot_names:
            slot_names[slot_idx] = paren.group(1).strip()

    slots = [
        AccountSlot(
            slot_index=idx,
            display_name=slot_names.get(idx, f"Slot {idx}"),
            channel_group_ids=sorted(gids),
            confidence="high" if idx in slot_names else "medium",
        )
        for idx, gids in sorted(slot_groups.items())
    ]
    return account_ids, slots


def _parse_event_ts(ts_str: str) -> datetime | None:
    try:
        return datetime.strptime(ts_str, "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return None


def parse_usagestats_dialogs(usagestats_text: str) -> tuple[list[RecoveredDialog], dict[str, Any]]:
    """Parse Telegram dialog IDs from UsageStats 24h events and UsageStatsDatabase Token pools."""
    tg_lines = [line for line in usagestats_text.splitlines() if "org.telegram.messenger" in line]

    # 1. Extract recent events (time, type, shortcutId, channelId) to correlate slots
    events: list[dict[str, Any]] = []
    time_re = re.compile(r'time="([^"]+)"')
    type_re = re.compile(r"type=([A-Z0-9_]+)")
    sc_re = re.compile(r"shortcutId=([^\s]+)")
    ch_re = re.compile(r"channelId=([^\s]+)")

    for line in tg_lines:
        tm = time_re.search(line)
        tym = type_re.search(line)
        if not tm or not tym:
            continue
        events.append(
            {
                "ts_str": tm.group(1),
                "dt": _parse_event_ts(tm.group(1)),
                "type": tym.group(1),
                "shortcut_id": sc_re.search(line).group(1) if sc_re.search(line) else None,
                "channel_id": ch_re.search(line).group(1) if ch_re.search(line) else None,
            }
        )

    by_id: dict[int, dict[str, Any]] = {}

    def ensure_entry(dialog_id: int) -> dict[str, Any]:
        return by_id.setdefault(
            dialog_id,
            {
                "dialog_id": dialog_id,
                "kind": "user_or_bot" if dialog_id > 0 else "group_channel_or_secret",
                "prefixes": set(),
                "slot_hints": set(),
                "event_count": 0,
                "first_event_ts": None,
                "last_event_ts": None,
                "token_count": 0,
                "min_token": None,
                "max_token": None,
                "current_pool_index": None,
            },
        )

    for idx, ev in enumerate(events):
        sc_id = ev["shortcut_id"]
        if not sc_id:
            continue
        m = re.match(r"^(n?did\d*)_(-?\d+)$", sc_id)
        if not m:
            continue
        prefix, num = m.group(1), int(m.group(2))
        entry = ensure_entry(num)
        entry["prefixes"].add(prefix)
        entry["event_count"] += 1
        ts = ev["ts_str"]
        if entry["first_event_ts"] is None or ts < entry["first_event_ts"]:
            entry["first_event_ts"] = ts
        if entry["last_event_ts"] is None or ts > entry["last_event_ts"]:
            entry["last_event_ts"] = ts

        # Correlate adjacent NOTIFICATION_INTERRUPTION within +/-3s to identify account slot
        if ev["dt"] is not None:
            for offset in (-2, -1, 1, 2, 3):
                j = idx + offset
                if 0 <= j < len(events):
                    nb = events[j]
                    if nb["type"] == "NOTIFICATION_INTERRUPTION" and nb["channel_id"] and nb["dt"]:
                        if abs((nb["dt"] - ev["dt"]).total_seconds()) <= 3:
                            cm = re.match(r"^(\d+)channel_", nb["channel_id"])
                            if cm:
                                entry["slot_hints"].add(f"slot_{cm.group(1)}")

    # 2. Extract historical Token pools from UsageStatsDatabase
    token_lines: list[tuple[int, str]] = []
    for line in tg_lines:
        tm = re.search(r"Token\s+(\d+):", line)
        if tm:
            token_lines.append((int(tm.group(1)), line))

    max_token_id = max((t for t, _ in token_lines), default=None)

    for token_id, line in token_lines:
        ids_in_line = re.findall(r"\b(n?did\d*)_(-?\d+)\b", line)
        for pos, (prefix, num_s) in enumerate(ids_in_line):
            num = int(num_s)
            entry = ensure_entry(num)
            entry["prefixes"].add(prefix)
            slot_m = re.match(r"^did(\d+)$", prefix)
            if slot_m:
                entry["slot_hints"].add(f"slot_{slot_m.group(1)}")
            entry["token_count"] += 1
            entry["min_token"] = token_id if entry["min_token"] is None else min(entry["min_token"], token_id)
            entry["max_token"] = token_id if entry["max_token"] is None else max(entry["max_token"], token_id)
            if token_id == max_token_id and entry["current_pool_index"] is None:
                entry["current_pool_index"] = pos

    dialogs: list[RecoveredDialog] = []
    for num, info in sorted(
        by_id.items(),
        key=lambda kv: (-kv[1]["event_count"], -(kv[1]["max_token"] or 0), -kv[1]["token_count"], kv[0]),
    ):
        dialogs.append(
            RecoveredDialog(
                dialog_id=num,
                kind=info["kind"],
                prefixes=sorted(info["prefixes"]),
                slot_hints=sorted(info["slot_hints"]),
                event_count=info["event_count"],
                first_event_ts=info["first_event_ts"],
                last_event_ts=info["last_event_ts"],
                token_count=info["token_count"],
                min_token=info["min_token"],
                max_token=info["max_token"],
                current_pool_index=info["current_pool_index"],
                in_latest_pool=(info["max_token"] == max_token_id and max_token_id is not None),
            )
        )

    # Extract yearly interval summary if present
    yearly_summary = None
    for line in tg_lines:
        if 'package=org.telegram.messenger' in line and 'appLaunchCount=' in line:
            yearly_summary = line.strip()

    meta = {
        "max_token_id": max_token_id,
        "token_snapshots_with_tg": len(token_lines),
        "latest_pool_count": sum(1 for d in dialogs if d.in_latest_pool),
        "historical_only_count": sum(1 for d in dialogs if not d.in_latest_pool),
        "yearly_interval_line": yearly_summary,
    }
    return dialogs, meta


def _parse_manifest_output(manifest_out: str) -> list[MediaArtifact]:
    artifacts: list[MediaArtifact] = []
    for line in manifest_out.splitlines():
        parts = line.split("\t", 2)
        if len(parts) != 3:
            continue
        try:
            size = int(parts[0])
            mtime = int(float(parts[1]))
        except ValueError:
            continue
        path = parts[2]
        mtime_iso = datetime.fromtimestamp(mtime).isoformat(timespec="seconds")
        artifacts.append(parse_telegram_filename(path, size, mtime_iso))
    return artifacts


def _filter_date(mtime_iso: str, since: str | None, until: str | None) -> bool:
    day = mtime_iso[:10]
    if since and day < since:
        return False
    if until and day > until:
        return False
    return True


def scan_device(
    serial: str | None = None,
    since: str | None = None,
    until: str | None = None,
    classify_docs: bool = True,
) -> AdbScanResult:
    """Run a comprehensive read-only ADB forensic scan of the connected Android device."""
    adb = AdbClient(serial=serial)
    active_serial = adb.get_connected_serial()

    # 1. Device & Package info
    dev_out = adb.shell(
        "getprop ro.product.model; echo '---SEP---'; "
        "getprop ro.build.version.release; echo '---SEP---'; "
        "getprop ro.build.version.sdk; echo '---SEP---'; "
        "getprop ro.build.fingerprint; echo '---SEP---'; "
        "which su 2>/dev/null || echo 'no_su'; echo '---SEP---'; "
        "pm list users 2>&1; echo '---SEP---'; "
        "dumpsys package org.telegram.messenger | grep -E 'versionName|versionCode|firstInstallTime|lastUpdateTime' | head -n 10; echo '---SEP---'; "
        "ls -la /data/user/0/org.telegram.messenger 2>&1; echo '---SEP---'; "
        "settings get secure notification_history_enabled 2>&1; echo '---SEP---'; "
        "ls -A /sdcard/Android/data/org.telegram.messenger/files/logs 2>&1 | head -n 5"
    )
    parts = [p.strip() for p in dev_out.split("---SEP---")]
    model = parts[0] if len(parts) > 0 else "unknown"
    release = parts[1] if len(parts) > 1 else "unknown"
    sdk = parts[2] if len(parts) > 2 else "unknown"
    fingerprint = parts[3] if len(parts) > 3 else "unknown"
    is_rooted = len(parts) > 4 and parts[4] != "no_su" and bool(parts[4])
    users_raw = parts[5] if len(parts) > 5 else ""
    pkg_raw = parts[6] if len(parts) > 6 else ""
    sandbox_raw = parts[7] if len(parts) > 7 else ""
    notif_hist_raw = parts[8] if len(parts) > 8 else "null"
    logs_raw = parts[9] if len(parts) > 9 else ""

    ver_m = re.search(r"versionName=([^\s]+)", pkg_raw)
    vcode_m = re.search(r"versionCode=(\d+)", pkg_raw)
    inst_m = re.search(r"firstInstallTime=([^\n]+)", pkg_raw)
    upd_m = re.search(r"lastUpdateTime=([^\n]+)", pkg_raw)

    device = DeviceInfo(
        serial=active_serial,
        model=model,
        android_release=release,
        sdk_int=sdk,
        fingerprint=fingerprint,
        is_rooted=is_rooted,
        telegram_version=ver_m.group(1) if ver_m else None,
        telegram_version_code=vcode_m.group(1) if vcode_m else None,
        first_install_time=inst_m.group(1).strip() if inst_m else None,
        last_update_time=upd_m.group(1).strip() if upd_m else None,
        android_users=[l.strip() for l in users_raw.splitlines() if "UserInfo" in l],
    )

    # 2. Accounts, Notifications, UsageStats
    account_dump = adb.shell("dumpsys account | grep -i -C 2 telegram || true", timeout=30)
    notif_dump = adb.shell("dumpsys notification --noredact", timeout=60)
    account_ids, slots = parse_accounts_and_slots(account_dump, notif_dump)

    usage_dump = adb.shell("dumpsys usagestats", timeout=90)
    dialogs, usage_meta = parse_usagestats_dialogs(usage_dump)

    # 3. External storage manifest
    dirs_quoted = " ".join(f'"{d}"' for d in TELEGRAM_SCAN_DIRS)
    manifest_out = adb.shell(
        f'for d in {dirs_quoted}; do '
        'if [ -d "$d" ]; then find "$d" -type f -printf "%s\\t%T@\\t%p\\n" 2>/dev/null; fi; '
        "done",
        timeout=120,
    )
    all_artifacts = _parse_manifest_output(manifest_out)

    # 4. Magic-byte classification for Telegram Documents
    magic_map: dict[str, str] = {}
    if classify_docs:
        magic_out = adb.shell(
            'for f in "/sdcard/Android/data/org.telegram.messenger/files/Telegram/Telegram Documents"/*; do '
            '[ -f "$f" ] || continue; '
            'h=$(dd if="$f" bs=16 count=1 2>/dev/null | od -An -tx1 | tr -d " \\n"); '
            'printf "%s\\t%s\\n" "$h" "$f"; '
            "done",
            timeout=120,
        )
        for line in magic_out.splitlines():
            if "\t" not in line:
                continue
            hex_h, fpath = line.split("\t", 1)
            magic_map[fpath] = classify_magic_hex(hex_h)

    for art in all_artifacts:
        if art.path in magic_map:
            art.magic_type = magic_map[art.path]

    filtered_artifacts = [a for a in all_artifacts if _filter_date(a.mtime_iso, since, until)]

    # 5. Compute stats & diagnostics
    bucket_counts = Counter(a.bucket for a in filtered_artifacts)
    bucket_bytes = Counter()
    monthly_counts = Counter(a.mtime_iso[:7] for a in all_artifacts)
    for a in filtered_artifacts:
        bucket_bytes[a.bucket] += a.size

    diagnostics = [
        DiagnosticEntry(
            source="dumpsys usagestats (UsageStatsDatabase + 24h events)",
            status="available",
            details=(
                f"Recovered {len(dialogs)} unique dialog IDs "
                f"({sum(1 for d in dialogs if d.dialog_id > 0)} users/bots, "
                f"{sum(1 for d in dialogs if d.dialog_id < 0)} groups/channels/secret). "
                f"Latest pool Token {usage_meta.get('max_token_id')} has {usage_meta.get('latest_pool_count')} IDs."
            ),
        ),
        DiagnosticEntry(
            source="dumpsys account & notification --noredact",
            status="available",
            details=f"Accounts: {', '.join(account_ids) or 'none'}; Slots: {', '.join(s.display_name for s in slots)}",
        ),
        DiagnosticEntry(
            source="Telegram external storage & cache (/sdcard/Android/data/...)",
            status="available",
            details=f"Total accessible files: {len(all_artifacts)} ({len(filtered_artifacts)} matching date filter).",
        ),
        DiagnosticEntry(
            source="Android Notification History (notification_history_enabled)",
            status="disabled" if notif_hist_raw in ("null", "0", "") else "available",
            details=f"Setting value: {notif_hist_raw}",
        ),
        DiagnosticEntry(
            source="/data/user/0/org.telegram.messenger/ (cache4.db / tgnet.dat)",
            status="restricted" if ("Permission denied" in sandbox_raw or not is_rooted) else "available",
            details=sandbox_raw.splitlines()[0] if sandbox_raw else "Restricted by Android 13 sandbox",
        ),
        DiagnosticEntry(
            source="Telegram client logs (/sdcard/.../files/logs)",
            status="empty" if not logs_raw else "available",
            details="No log files present." if not logs_raw else f"Found logs: {logs_raw}",
        ),
    ]

    stats = {
        "total_device_files": len(all_artifacts),
        "filtered_files": len(filtered_artifacts),
        "filtered_bytes": sum(a.size for a in filtered_artifacts),
        "bucket_counts": dict(bucket_counts.most_common()),
        "bucket_bytes": dict(bucket_bytes.most_common()),
        "monthly_counts_all": dict(sorted(monthly_counts.items())),
        "unique_dc_document_ids": len({a.document_id for a in filtered_artifacts if a.document_id is not None}),
        "unique_volume_ids": len({a.volume_id for a in filtered_artifacts if a.volume_id is not None}),
        "usagestats_meta": usage_meta,
    }

    return AdbScanResult(
        scanned_at=datetime.now().isoformat(timespec="seconds"),
        since_filter=since,
        until_filter=until,
        device=device,
        account_ids=account_ids,
        slots=slots,
        dialogs=dialogs,
        artifacts=filtered_artifacts,
        diagnostics=diagnostics,
        stats=stats,
    )
