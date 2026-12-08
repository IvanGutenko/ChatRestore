"""JSON and Markdown report generators for ChatRestore."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any

from .models import AdbScanResult, MtprotoSyncResult


def _fmt_size(num_bytes: int) -> str:
    if num_bytes >= 1024**3:
        return f"{num_bytes / (1024**3):.2f} GiB"
    if num_bytes >= 1024**2:
        return f"{num_bytes / (1024**2):.1f} MiB"
    if num_bytes >= 1024:
        return f"{num_bytes / 1024:.1f} KiB"
    return f"{num_bytes} B"


def _escape_md(val: str | None) -> str:
    if not val:
        return "—"
    return val.replace("|", "\\|").replace("\n", " ")


def write_adb_reports(result: AdbScanResult, out_dir: Path) -> tuple[Path, Path]:
    """Write adb_scan.json and adb_report.md into out_dir."""
    out_dir.mkdir(parents=True, exist_ok=True)
    json_path = out_dir / "adb_scan.json"
    md_path = out_dir / "adb_report.md"

    json_path.write_text(json.dumps(result.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")

    lines: list[str] = []
    window = (
        f"{result.since_filter or '...'} .. {result.until_filter or '...'}"
        if (result.since_filter or result.until_filter)
        else "Весь доступный период"
    )
    lines.append(f"# Отчёт ADB-сканирования ChatRestore ({window})\n")
    lines.append(f"- **Дата сканирования**: `{result.scanned_at}`")
    lines.append(
        f"- **Устройство**: `{result.device.model}` (`{result.device.serial}`), "
        f"Android `{result.device.android_release}` (SDK `{result.device.sdk_int}`), "
        f"root: `{'да' if result.device.is_rooted else 'нет'}`"
    )
    lines.append(
        f"- **Telegram**: `v{result.device.telegram_version}` (`{result.device.telegram_version_code}`), "
        f"установлен `{result.device.first_install_time}`, обновлён `{result.device.last_update_time}`"
    )
    lines.append(f"- **Аккаунты (Android AccountManager)**: {', '.join(f'`{a}`' for a in result.account_ids) or '—'}")
    if result.slots:
        slots_str = ", ".join(f"слот `{s.slot_index}` = **{s.display_name}**" for s in result.slots)
        lines.append(f"- **Слоты уведомлений**: {slots_str}")
    lines.append("")

    # Diagnostics
    lines.append("## 1. Диагностика источников (Recovery Diagnostics)\n")
    lines.append("| Источник | Статус | Детали |")
    lines.append("| :--- | :---: | :--- |")
    for diag in result.diagnostics:
        lines.append(f"| `{diag.source}` | `{diag.status}` | {diag.details} |")
    lines.append("")

    # Dialog IDs summary
    users_cnt = sum(1 for d in result.dialogs if d.dialog_id > 0)
    groups_cnt = sum(1 for d in result.dialogs if d.dialog_id < 0)
    latest_cnt = sum(1 for d in result.dialogs if d.in_latest_pool)
    hist_cnt = sum(1 for d in result.dialogs if not d.in_latest_pool)
    max_tok = result.stats.get("usagestats_meta", {}).get("max_token_id")

    lines.append(f"## 2. Восстановленные ID диалогов (`{len(result.dialogs)}` уникальных)\n")
    lines.append(
        f"- Пользователи/боты (`> 0`): **{users_cnt}** | Группы/каналы/секретные (`< 0`): **{groups_cnt}**"
    )
    lines.append(
        f"- В актуальном пуле `Token {max_tok}` (от `{result.device.first_install_time}` до сегодня, включая сентябрь 2025): **{latest_cnt}**"
    )
    lines.append(f"- Только в более старых пулах `Token < {max_tok}` (архивные/удалённые кандидаты): **{hist_cnt}**\n")

    recent_dialogs = [d for d in result.dialogs if d.event_count > 0]
    if recent_dialogs:
        lines.append("### 2.1. Диалоги с точными метками времени (последние 24ч)\n")
        lines.append("| Dialog ID | Тип | Слот | Событий | Первое | Последнее |")
        lines.append("| :--- | :--- | :--- | :---: | :--- | :--- |")
        for d in recent_dialogs:
            slots_s = ", ".join(d.slot_hints) or "—"
            lines.append(
                f"| `{d.dialog_id}` | {d.kind} | {slots_s} | {d.event_count} | {d.first_event_ts} | {d.last_event_ts} |"
            )
        lines.append("")

    # Storage summary
    lines.append("## 3. Инвентарь файлов и кеша (в рамках фильтра)\n")
    lines.append(
        f"Найдено файлов: **{result.stats.get('filtered_files', 0)}** "
        f"(объём **{_fmt_size(result.stats.get('filtered_bytes', 0))}**) "
        f"из **{result.stats.get('total_device_files', 0)}** всего на устройстве.\n"
    )
    lines.append("| Каталог | Файлов | Объём |")
    lines.append("| :--- | :---: | :---: |")
    bucket_bytes = result.stats.get("bucket_bytes", {})
    for bucket, cnt in result.stats.get("bucket_counts", {}).items():
        lines.append(f"| `{bucket}` | {cnt} | {_fmt_size(bucket_bytes.get(bucket, 0))} |")
    lines.append("")

    # Magic types in Telegram Documents
    doc_magic = Counter(a.magic_type for a in result.artifacts if a.bucket == "Telegram Documents" and a.magic_type)
    if doc_magic:
        lines.append("### 3.1. Типы файлов в `Telegram Documents` (по magic bytes)\n")
        for mtype, cnt in doc_magic.most_common():
            lines.append(f"- **{mtype}**: {cnt}")
        lines.append("")

    # Voice notes & named files in scope
    voices = [a for a in result.artifacts if a.bucket == "Telegram Audio" and a.name != ".nomedia"]
    if voices:
        lines.append(f"### 3.2. Голосовые/аудио в `Telegram Audio` (`{len(voices)}`)\n")
        for v in sorted(voices, key=lambda x: x.mtime_iso, reverse=True)[:30]:
            lines.append(f"- `{v.mtime_iso}` — `{v.name}` ({_fmt_size(v.size)})")
        if len(voices) > 30:
            lines.append(f"- *...и ещё {len(voices) - 30} файлов (см. `adb_scan.json`)*")
        lines.append("")

    named = [a for a in result.artifacts if a.pattern_type == "named" and a.name != ".nomedia"]
    if named:
        lines.append(f"### 3.3. Именованные документы и медиа (`{len(named)}`)\n")
        for n in sorted(named, key=lambda x: x.mtime_iso, reverse=True)[:40]:
            lines.append(f"- `{n.mtime_iso}` — `{n.bucket}/{n.name}` ({_fmt_size(n.size)})")
        if len(named) > 40:
            lines.append(f"- *...и ещё {len(named) - 40} файлов*")
        lines.append("")

    # Monthly overview (all time)
    monthly = result.stats.get("monthly_counts_all", {})
    if monthly:
        lines.append("## 4. Распределение файлов Telegram по месяцам (всего на устройстве)\n")
        lines.append("| Месяц | Файлов |")
        lines.append("| :--- | :---: |")
        for month, cnt in monthly.items():
            mark = " **(целевой период)**" if month == "2025-09" else ""
            lines.append(f"| `{month}`{mark} | {cnt} |")
        lines.append("")

    md_path.write_text("\n".join(lines), encoding="utf-8")
    return json_path, md_path


def write_mtproto_reports(result: MtprotoSyncResult, out_dir: Path) -> tuple[Path, Path]:
    """Write mtproto_sync.json and mtproto_report.md into out_dir."""
    out_dir.mkdir(parents=True, exist_ok=True)
    json_path = out_dir / "mtproto_sync.json"
    md_path = out_dir / "mtproto_report.md"

    json_path.write_text(json.dumps(result.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")

    lines: list[str] = []
    lines.append("# Отчёт MTProto-синхронизации и поиска «сиротских» медиа ChatRestore\n")
    lines.append(f"- **Дата синхронизации**: `{result.synced_at}`")
    uname = result.self_user.get("username")
    lines.append(
        f"- **Аккаунт**: `{result.self_user.get('id')}` "
        f"({result.self_user.get('first_name') or ''} "
        f"{'@' + uname if uname else ''})"
    )
    lines.append(
        f"- **Активных диалогов**: `{result.active_dialogs_count}` | "
        f"**В архиве**: `{result.archived_dialogs_count}` | "
        f"**Известных сущностей в графе**: `{result.entity_cache_size}`"
    )
    lines.append(
        f"- **Индексировано live-медиа**: `{result.live_document_ids_count}` документов, "
        f"`{result.live_photo_ids_count}` фото"
    )
    if result.media_since or result.media_until:
        lines.append(f"- **Окно фильтра медиа**: `{result.media_since or '...'} .. {result.media_until or '...'}`")
    lines.append("")

    lines.append("## 1. Сводка статусов ADB-идентификаторов\n")
    for status, cnt in result.stats.get("peer_status_counts", {}).items():
        lines.append(f"- **{status}**: {cnt}")
    lines.append("")

    deleted_resolved = [p for p in result.resolved_peers if p.status == "DELETED_CHAT_RESOLVED"]
    lines.append(f"## 2. Восстановленные собеседники из удалённых переписок (`{len(deleted_resolved)}`)\n")
    if deleted_resolved:
        lines.append("| ID | Тип | Имя | Username | Телефон | Источник | Слот |")
        lines.append("| :--- | :--- | :--- | :--- | :--- | :--- | :--- |")
        for p in deleted_resolved:
            uname_s = f"@{p.username}" if p.username else "—"
            lines.append(
                f"| `{p.dialog_id}` | {_escape_md(p.entity_type or p.kind)} | {_escape_md(p.name)} | "
                f"{_escape_md(uname_s)} | {_escape_md(p.phone)} | `{_escape_md(p.resolution_source)}` | "
                f"{_escape_md(', '.join(p.slot_hints) or '—')} |"
            )
    else:
        lines.append("Не найдено ID со статусом `DELETED_CHAT_RESOLVED` (см. `DELETED_CHAT_UNRESOLVED` в JSON).")
    lines.append("")

    deleted_unresolved = [p for p in result.resolved_peers if p.status == "DELETED_CHAT_UNRESOLVED"]
    lines.append(f"## 3. Неразрешённые ID удалённых/старых чатов (`{len(deleted_unresolved)}`)\n")
    lines.append(
        "Эти ID отсутствуют в контактах, архиве, звонках и активных чатах. "
        "Для положительных ID сформированы deep-link ссылки `tg://openmessage?user_id=...`.\n"
    )
    for p in deleted_unresolved[:50]:
        link_part = f" — `{p.deep_link}`" if p.deep_link else ""
        slot_part = f" [{', '.join(p.slot_hints)}]" if p.slot_hints else ""
        lines.append(f"- `{p.dialog_id}` ({p.kind}, tokens `{p.min_token}..{p.max_token}`){slot_part}{link_part}")
    if len(deleted_unresolved) > 50:
        lines.append(f"- *...и ещё {len(deleted_unresolved) - 50} ID в `mtproto_sync.json`*")
    lines.append("")

    lines.append(f"## 4. «Сиротские» медиафайлы (`{len(result.orphan_media)}` кандидатов, совпало с живыми чатами: `{result.matched_media_count}`)\n")
    lines.append(f"Объём несовпавших локальных файлов: **{_fmt_size(result.stats.get('orphan_total_bytes', 0))}**\n")
    for bucket, cnt in result.stats.get("orphan_bucket_counts", {}).items():
        lines.append(f"- `{bucket}`: **{cnt}**")
    lines.append("")
    if result.orphan_media:
        lines.append("### Примеры недавних/целевых кандидатов (до 40 записей)\n")
        lines.append("| Дата | Папка | Файл | Размер | Статус | Тип |")
        lines.append("| :--- | :--- | :--- | :---: | :--- | :--- |")
        for m in result.orphan_media[:40]:
            lines.append(
                f"| `{m.mtime_iso}` | `{_escape_md(m.bucket)}` | `{_escape_md(m.name)}` | "
                f"{_fmt_size(m.size)} | `{m.status}` | {_escape_md(m.magic_type)} |"
            )
    lines.append("")

    md_path.write_text("\n".join(lines), encoding="utf-8")
    return json_path, md_path
