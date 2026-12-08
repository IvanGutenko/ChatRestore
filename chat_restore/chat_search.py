"""Message-based dating/acquaintance search and deleted-chat candidate enrichment."""

from __future__ import annotations

import asyncio
import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any

from telethon import TelegramClient
from telethon.errors import FloodWaitError
from telethon.tl import functions, types

from .mtproto_resolver import MtprotoRecoveryRunner

EXPLICIT_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("acquaint", re.compile(r"\b(?:по)?знаком\w*", re.IGNORECASE)),
    ("chat_invite", re.compile(r"\bдавай\s+пообща\w*", re.IGNORECASE)),
    ("can_we_talk", re.compile(r"\b(?:можно|хочу)\s+с\s+тобой\b", re.IGNORECASE)),
]

DATING_APP_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("daivinchik", re.compile(r"\b(?:дайвинч\w*|леонардо|leomatch|дв)\b", re.IGNORECASE)),
    ("mutual_like", re.compile(r"\bвзаимн\w*\s+симпат\w*", re.IGNORECASE)),
    ("liked_you", re.compile(r"\bлайкнул\w*", re.IGNORECASE)),
    ("profile_card", re.compile(r"\bанкет\w*", re.IGNORECASE)),
    ("dating_app", re.compile(r"\b(?:тиндер|баду|мамба|твинби|twinby|badoo|tinder)\b", re.IGNORECASE)),
]

OPENER_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("liked_appearance", re.compile(r"\bпонравил\w*", re.IGNORECASE)),
    ("cute", re.compile(r"\bсимпатичн\w*", re.IGNORECASE)),
    ("beautiful", re.compile(r"\bкрасив\w*", re.IGNORECASE)),
    ("walk_invite", re.compile(r"\bпогуля\w*", re.IGNORECASE)),
    ("meetup_invite", re.compile(r"\bвстрет\w*", re.IGNORECASE)),
    ("ask_name", re.compile(r"\bкак\s+тебя\s+зовут\b", re.IGNORECASE)),
    ("ask_age", re.compile(r"\bсколько\s+тебе\s+лет\b", re.IGNORECASE)),
    ("ask_location", re.compile(r"\bоткуда\s+ты\b", re.IGNORECASE)),
    ("ask_single", re.compile(r"\bты\s+свобод\w*", re.IGNORECASE)),
    ("ask_partner", re.compile(r"\bесть\s+(?:девушка|парень)\b", re.IGNORECASE)),
]

DATING_BOT_NAME_RE = re.compile(
    r"(?:leo|match|date|знаком|дайвинч|anon|flirt|love|twin|bibinto)", re.IGNORECASE
)
MENTION_OR_LINK_RE = re.compile(r"(?:@[A-Za-z0-9_]{4,32}|https?://t\.me/[A-Za-z0-9_/+]+)")
SERVICE_USER_IDS = {777000, 489000}


def match_dating_intent(text: str) -> tuple[list[str], str | None]:
    """Return (matched_tags, confidence) if text signals acquaintance or dating intent."""
    if not text or not text.strip():
        return [], None

    explicit_hits = [tag for tag, pat in EXPLICIT_PATTERNS if pat.search(text)]
    app_hits = [tag for tag, pat in DATING_APP_PATTERNS if pat.search(text)]
    opener_hits = [tag for tag, pat in OPENER_PATTERNS if pat.search(text)]

    all_tags = explicit_hits + app_hits + opener_hits
    if not all_tags:
        return [], None

    if explicit_hits or app_hits:
        return all_tags, "high"
    if len(opener_hits) >= 2:
        return all_tags, "medium"
    return all_tags, "low"


def _clean_snippet(text: str, limit: int = 160) -> str:
    collapsed = " ".join(text.split())
    if len(collapsed) <= limit:
        return collapsed
    return collapsed[: limit - 1] + "…"


def _escape_md(val: str | None) -> str:
    if not val:
        return "—"
    return val.replace("|", "\\|").replace("\n", " ")


async def _scan_dm_dialog(
    client: TelegramClient,
    entity: types.User,
    folder_label: str,
) -> dict[str, Any] | None:
    """Inspect opening and recent messages in a private DM for dating/acquaintance intent."""
    msg_by_id: dict[int, Any] = {}

    # Fetch first 30 messages (who initiated + opening lines)
    try:
        async for msg in client.iter_messages(entity, reverse=True, limit=30):
            msg_by_id[msg.id] = msg
        # Also fetch latest 30 messages (covers cleared-then-restarted chats)
        async for msg in client.iter_messages(entity, limit=30):
            msg_by_id.setdefault(msg.id, msg)
    except FloodWaitError as exc:
        await asyncio.sleep(exc.seconds + 1)
        return None
    except Exception:
        return None

    if not msg_by_id:
        return None

    ordered = sorted(msg_by_id.values(), key=lambda m: m.id)
    first_msg = ordered[0]
    initiated_by = "me" if getattr(first_msg, "out", False) else "them"
    chat_started_at = first_msg.date.isoformat(timespec="seconds") if first_msg.date else None

    matched_tags: set[str] = set()
    best_conf: str | None = None
    conf_rank = {"high": 3, "medium": 2, "low": 1}
    incoming_matches = 0
    total_matches = 0
    snippets: list[dict[str, Any]] = []

    for msg in ordered:
        text = getattr(msg, "message", None) or ""
        tags, conf = match_dating_intent(text)
        if not tags or conf is None:
            continue
        total_matches += 1
        is_incoming = not bool(getattr(msg, "out", False))
        if is_incoming:
            incoming_matches += 1
        matched_tags.update(tags)
        if best_conf is None or conf_rank[conf] > conf_rank[best_conf]:
            best_conf = conf
        if len(snippets) < 5:
            snippets.append(
                {
                    "date": msg.date.isoformat(timespec="seconds") if msg.date else None,
                    "direction": "<-" if is_incoming else "->",
                    "tags": tags,
                    "text": _clean_snippet(text),
                }
            )

    if total_matches == 0 or best_conf is None:
        return None

    full_name = " ".join(p for p in (entity.first_name, entity.last_name) if p).strip() or "(No name)"
    return {
        "user_id": int(entity.id),
        "name": full_name,
        "username": entity.username,
        "phone": entity.phone,
        "folder": folder_label,
        "chat_started_at": chat_started_at,
        "initiated_by": initiated_by,
        "incoming_match_count": incoming_matches,
        "total_match_count": total_matches,
        "confidence": best_conf,
        "matched_tags": sorted(matched_tags),
        "snippets": snippets,
    }


async def _scan_dating_bots_and_saved(
    client: TelegramClient,
    bot_dialogs: list[Any],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Scan dating-related bots and Saved Messages for @username / t.me traces."""
    bot_traces: list[dict[str, Any]] = []
    for dialog in bot_dialogs:
        ent = dialog.entity
        title_or_user = f"{getattr(ent, 'first_name', '')} {getattr(ent, 'username', '')}"
        if not DATING_BOT_NAME_RE.search(title_or_user):
            continue
        mentions: set[str] = set()
        sample_msgs: list[str] = []
        try:
            async for msg in client.iter_messages(ent, limit=200):
                text = getattr(msg, "message", None) or ""
                found = MENTION_OR_LINK_RE.findall(text)
                if found:
                    mentions.update(found)
                    if len(sample_msgs) < 5:
                        sample_msgs.append(_clean_snippet(text, 140))
        except Exception:
            continue
        bot_traces.append(
            {
                "bot_id": int(ent.id),
                "bot_name": getattr(ent, "first_name", None),
                "bot_username": getattr(ent, "username", None),
                "mentions_found": sorted(mentions),
                "sample_messages": sample_msgs,
            }
        )

    saved_traces: list[dict[str, Any]] = []
    try:
        async for msg in client.iter_messages("me", limit=300):
            text = getattr(msg, "message", None) or ""
            tags, conf = match_dating_intent(text)
            mentions = MENTION_OR_LINK_RE.findall(text)
            if tags or (mentions and DATING_BOT_NAME_RE.search(text)):
                saved_traces.append(
                    {
                        "date": msg.date.isoformat(timespec="seconds") if msg.date else None,
                        "tags": tags,
                        "confidence": conf,
                        "mentions": sorted(set(mentions)),
                        "text": _clean_snippet(text),
                    }
                )
    except Exception:
        pass

    return bot_traces, saved_traces


async def _enrich_deleted_candidates(
    client: TelegramClient,
    adb_scan_path: str | None,
    mtproto_json_path: str | None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Extract deleted-chat human candidates from MTProto sync JSON and fetch profile bios."""
    if not mtproto_json_path or not Path(mtproto_json_path).is_file():
        return [], []

    mt_data = json.loads(Path(mtproto_json_path).read_text(encoding="utf-8"))
    pool_idx_by_id: dict[int, int | None] = {}
    if adb_scan_path and Path(adb_scan_path).is_file():
        adb_data = json.loads(Path(adb_scan_path).read_text(encoding="utf-8"))
        for d in adb_data.get("dialogs", []):
            pool_idx_by_id[int(d["dialog_id"])] = d.get("current_pool_index")

    priority_candidates: list[dict[str, Any]] = []
    secondary_candidates: list[dict[str, Any]] = []

    for peer in mt_data.get("resolved_peers", []):
        if peer.get("status") != "DELETED_CHAT_RESOLVED" or peer.get("entity_type") != "user":
            continue
        src = peer.get("resolution_source") or ""
        in_latest = bool(peer.get("in_latest_pool"))
        item = {
            "user_id": int(peer["dialog_id"]),
            "name": peer.get("name"),
            "username": peer.get("username"),
            "phone": peer.get("phone"),
            "resolution_source": src,
            "in_latest_pool": in_latest,
            "current_pool_index": pool_idx_by_id.get(int(peer["dialog_id"])),
            "slot_hints": peer.get("slot_hints", []),
            "bio": None,
        }
        is_school_group = src.startswith("group_member:")
        if in_latest and not is_school_group:
            priority_candidates.append(item)
        else:
            secondary_candidates.append(item)

    # Fetch profile bio for priority candidates (small count, capped safely)
    for item in priority_candidates[:25]:
        try:
            full = await client(functions.users.GetFullUserRequest(item["user_id"]))
            about = getattr(getattr(full, "full_user", None), "about", None)
            if about:
                item["bio"] = _clean_snippet(about, 120)
        except FloodWaitError as exc:
            await asyncio.sleep(exc.seconds + 1)
        except Exception:
            continue

    return priority_candidates, secondary_candidates


async def run_dating_search(
    adb_scan_path: str | None = None,
    mtproto_json_path: str | None = None,
    session_path: Path | None = None,
) -> dict[str, Any]:
    """Run message-based dating/acquaintance search across live DMs, bots, Saved Messages, and deleted candidates."""
    runner = MtprotoRecoveryRunner(session_path=session_path)
    client = TelegramClient(str(runner.session_path), runner.api_id, runner.api_hash)
    try:
        await client.connect()
        if not await client.is_user_authorized():
            raise RuntimeError("Telegram session is not authorized. Run `mtproto-sync` first.")

        me = await client.get_me()
        self_id = int(me.id)

        dm_matches: list[dict[str, Any]] = []
        bot_dialogs: list[Any] = []
        scanned_dm_count = 0

        for folder_id, folder_label in ((0, "active"), (1, "archived")):
            async for dialog in client.iter_dialogs(folder=folder_id):
                ent = dialog.entity
                if not isinstance(ent, types.User):
                    continue
                if int(ent.id) == self_id or int(ent.id) in SERVICE_USER_IDS:
                    continue
                if ent.bot:
                    bot_dialogs.append(dialog)
                    continue
                scanned_dm_count += 1
                match = await _scan_dm_dialog(client, ent, folder_label)
                if match:
                    dm_matches.append(match)

        conf_order = {"high": 0, "medium": 1, "low": 2}
        dm_matches.sort(
            key=lambda m: (
                conf_order.get(m["confidence"], 9),
                0 if m["initiated_by"] == "them" else 1,
                -m["incoming_match_count"],
                -(m["total_match_count"]),
            )
        )

        bot_traces, saved_traces = await _scan_dating_bots_and_saved(client, bot_dialogs)
        priority_deleted, secondary_deleted = await _enrich_deleted_candidates(
            client, adb_scan_path=adb_scan_path, mtproto_json_path=mtproto_json_path
        )

        return {
            "searched_at": datetime.now().isoformat(timespec="seconds"),
            "self_user": {
                "id": self_id,
                "username": me.username,
                "first_name": me.first_name,
            },
            "scanned_dm_count": scanned_dm_count,
            "dm_matches": dm_matches,
            "dating_bot_traces": bot_traces,
            "saved_messages_traces": saved_traces,
            "deleted_priority_candidates": priority_deleted,
            "deleted_secondary_count": len(secondary_deleted),
            "deleted_secondary_candidates": secondary_deleted,
        }
    finally:
        await client.disconnect()


def write_dating_report(result: dict[str, Any], out_dir: Path) -> tuple[Path, Path]:
    """Write dating_search.json and dating_report.md to out_dir."""
    out_dir.mkdir(parents=True, exist_ok=True)
    json_path = out_dir / "dating_search.json"
    md_path = out_dir / "dating_report.md"

    json_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")

    lines: list[str] = []
    self_u = result.get("self_user", {})
    lines.append("# Поиск переписок с целью знакомства (ChatRestore)\n")
    lines.append(f"- **Дата поиска**: `{result['searched_at']}`")
    lines.append(
        f"- **Аккаунт**: `{self_u.get('id')}` ({_escape_md(self_u.get('first_name'))} "
        f"{'@' + self_u['username'] if self_u.get('username') else ''})"
    )
    lines.append(f"- **Проверено личных переписок (DM)**: `{result['scanned_dm_count']}`")
    lines.append(f"- **Найдено совпадений по текстам сообщений**: `{len(result['dm_matches'])}`\n")

    lines.append("## 1. Собеседники из активных/архивных переписок (фильтр по сообщениям)\n")
    if result["dm_matches"]:
        lines.append("| Уверенность | Имя | Username | Инициатор | Начало чата | Вход. совп. | Примеры фраз |")
        lines.append("| :---: | :--- | :--- | :---: | :--- | :---: | :--- |")
        for m in result["dm_matches"]:
            uname = f"@{m['username']}" if m.get("username") else "—"
            init_ru = "Написал(а) мне" if m["initiated_by"] == "them" else "Я написал(а)"
            snippets_str = " / ".join(
                f"[{s['direction']} {s['date'][:10] if s.get('date') else ''}] {_escape_md(s['text'])}"
                for s in m["snippets"][:3]
            )
            lines.append(
                f"| `{m['confidence']}` | {_escape_md(m['name'])} | {uname} | {init_ru} | "
                f"`{(m.get('chat_started_at') or '—')[:10]}` | {m['incoming_match_count']} | {snippets_str} |"
            )
    else:
        lines.append("В активных и архивных переписках сообщений с признаками знакомства не обнаружено.")
    lines.append("")

    if result["dating_bot_traces"] or result["saved_messages_traces"]:
        lines.append("## 2. Следы в ботах знакомств и «Избранном»\n")
        for b in result["dating_bot_traces"]:
            lines.append(
                f"- Бот **{_escape_md(b['bot_name'])}** (@{b.get('bot_username') or '—'}): "
                f"упоминания {', '.join(b['mentions_found']) or 'не найдены'}"
            )
        for s in result["saved_messages_traces"]:
            lines.append(f"- Избранное `{s.get('date')}`: {_escape_md(s['text'])}")
        lines.append("")

    lines.append(
        f"## 3. Кандидаты среди удалённых переписок (`{len(result['deleted_priority_candidates'])}` из `Token 38106`, май 2025 – дек 2026)\n"
    )
    lines.append(
        "> [!NOTE]\n"
        "> Тексты уже удалённых чатов без root-доступа к `cache4.db` на Android 13 отфильтровать нельзя — "
        "ниже приведены люди из актуального пула `Token 38106` (исключая ботов, одноклассников из школьных групп и старые рабочие контакты), "
        "которые были в переписке, но сейчас их чат удалён.\n"
    )
    if result["deleted_priority_candidates"]:
        lines.append("| ID | Имя | Username | Источник | Индекс в пуле | Bio профиля |")
        lines.append("| :--- | :--- | :--- | :--- | :---: | :--- |")
        for c in result["deleted_priority_candidates"]:
            uname = f"@{c['username']}" if c.get("username") else "—"
            idx_s = str(c["current_pool_index"]) if c.get("current_pool_index") is not None else "—"
            lines.append(
                f"| `{c['user_id']}` | {_escape_md(c.get('name'))} | {uname} | "
                f"`{c['resolution_source']}` | {idx_s} | {_escape_md(c.get('bio'))} |"
            )
    lines.append("")

    md_path.write_text("\n".join(lines), encoding="utf-8")
    return json_path, md_path
