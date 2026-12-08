"""Offline CSV and interactive HTML dashboard exporters for ChatRestore."""

from __future__ import annotations

import csv
import html
import json
from pathlib import Path
from typing import Any


def export_contacts_csv(peers: list[dict[str, Any]], csv_path: Path) -> Path:
    """Export recovered contacts and dialog IDs to a UTF-8 BOM CSV file."""
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = [
        "dialog_id",
        "status",
        "entity_type",
        "name",
        "username",
        "phone",
        "resolution_source",
        "deep_link",
        "slot_hints",
        "in_latest_pool",
        "min_token",
        "max_token",
    ]
    with csv_path.open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        for p in peers:
            writer.writerow(
                {
                    "dialog_id": p.get("dialog_id"),
                    "status": p.get("status", "ADB_ONLY"),
                    "entity_type": p.get("entity_type") or p.get("kind", ""),
                    "name": p.get("name") or "",
                    "username": f"@{p['username']}" if p.get("username") else "",
                    "phone": p.get("phone") or "",
                    "resolution_source": p.get("resolution_source") or p.get("source", ""),
                    "deep_link": p.get("deep_link") or "",
                    "slot_hints": ", ".join(p.get("slot_hints") or []),
                    "in_latest_pool": p.get("in_latest_pool", ""),
                    "min_token": p.get("min_token") or "",
                    "max_token": p.get("max_token") or "",
                }
            )
    return csv_path


def export_html_dashboard(
    adb_data: dict[str, Any] | None,
    mtproto_data: dict[str, Any] | None,
    ios_data: dict[str, Any] | None,
    html_path: Path,
) -> Path:
    """Generate a self-contained offline HTML dashboard for recovered contacts, media, and diagnostics."""
    html_path.parent.mkdir(parents=True, exist_ok=True)

    peers: list[dict[str, Any]] = []
    if mtproto_data:
        peers = mtproto_data.get("resolved_peers", [])
    elif adb_data:
        peers = [
            {
                "dialog_id": d["dialog_id"],
                "status": "ADB_ONLY",
                "entity_type": d.get("kind"),
                "name": "",
                "username": "",
                "phone": "",
                "resolution_source": d.get("source", "usagestats"),
                "deep_link": f"tg://openmessage?user_id={d['dialog_id']}" if int(d["dialog_id"]) > 0 else "",
                "slot_hints": d.get("slot_hints", []),
            }
            for d in adb_data.get("dialogs", [])
        ]

    orphans: list[dict[str, Any]] = []
    if mtproto_data:
        orphans = mtproto_data.get("orphan_media", [])
    elif adb_data:
        orphans = adb_data.get("artifacts", [])
    elif ios_data:
        orphans = ios_data.get("media_artifacts", [])

    diagnostics: list[dict[str, Any]] = []
    if adb_data:
        diagnostics.extend(adb_data.get("diagnostics", []))
    if ios_data:
        diagnostics.extend(ios_data.get("diagnostics", []))

    deleted_resolved_cnt = sum(1 for p in peers if p.get("status") == "DELETED_CHAT_RESOLVED")
    unresolved_cnt = sum(1 for p in peers if p.get("status") in ("DELETED_CHAT_UNRESOLVED", "ADB_ONLY"))

    peer_rows_html = []
    for p in peers:
        did = html.escape(str(p.get("dialog_id", "")))
        status = html.escape(str(p.get("status", "")))
        etype = html.escape(str(p.get("entity_type") or p.get("kind") or ""))
        name = html.escape(str(p.get("name") or "—"))
        uname_raw = p.get("username") or ""
        uname = html.escape(f"@{uname_raw}" if uname_raw else "—")
        phone = html.escape(str(p.get("phone") or "—"))
        src = html.escape(str(p.get("resolution_source") or "—"))
        link_raw = p.get("deep_link") or ""
        if link_raw.startswith(("https://t.me/", "tg://openmessage?user_id=")):
            link_cell = f'<a href="{html.escape(link_raw)}" target="_blank" rel="noopener">Open</a>'
        else:
            link_cell = "—"
        peer_rows_html.append(
            f'<tr data-status="{status}">'
            f"<td><code>{did}</code></td>"
            f'<td><span class="badge {status}">{status}</span></td>'
            f"<td>{etype}</td><td>{name}</td><td>{uname}</td><td>{phone}</td>"
            f"<td><code>{src}</code></td><td>{link_cell}</td>"
            f"</tr>"
        )

    media_rows_html = []
    for m in orphans[:200]:
        dt = html.escape(str(m.get("mtime_iso") or ""))
        bucket = html.escape(str(m.get("bucket") or m.get("domain") or ""))
        mname = html.escape(str(m.get("name") or ""))
        size = int(m.get("size", 0))
        mtype = html.escape(str(m.get("magic_type") or "—"))
        mstatus = html.escape(str(m.get("status") or "LOCAL"))
        media_rows_html.append(
            f"<tr><td><code>{dt}</code></td><td><code>{bucket}</code></td>"
            f"<td>{mname}</td><td>{size:,} B</td><td>{mtype}</td><td><code>{mstatus}</code></td></tr>"
        )

    diag_rows_html = []
    for d in diagnostics:
        diag_rows_html.append(
            f"<tr><td><code>{html.escape(str(d.get('source', '')))}</code></td>"
            f"<td><code>{html.escape(str(d.get('status', '')))}</code></td>"
            f"<td>{html.escape(str(d.get('details', '')))}</td></tr>"
        )

    doc_html = f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>ChatRestore — Offline Recovery Dashboard</title>
  <style>
    :root {{ --bg:#0d1117; --card:#161b22; --border:#30363d; --fg:#e6edf3; --muted:#8b949e; --accent:#58a6ff; --ok:#3fb950; --warn:#d29922; }}
    body {{ font-family: system-ui, -apple-system, sans-serif; background: var(--bg); color: var(--fg); margin: 0; padding: 24px; line-height: 1.5; }}
    .wrap {{ max-width: 1200px; margin: 0 auto; }}
    h1, h2 {{ margin: 0 0 12px; }}
    .cards {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap: 12px; margin: 16px 0 24px; }}
    .card {{ background: var(--card); border: 1px solid var(--border); border-radius: 8px; padding: 14px; }}
    .card .num {{ font-size: 26px; font-weight: 700; color: var(--accent); }}
    .controls {{ display: flex; gap: 10px; flex-wrap: wrap; margin-bottom: 12px; }}
    input, select {{ background: var(--card); color: var(--fg); border: 1px solid var(--border); border-radius: 6px; padding: 8px 12px; }}
    input {{ flex: 1; min-width: 240px; }}
    table {{ width: 100%; border-collapse: collapse; background: var(--card); border: 1px solid var(--border); margin-bottom: 28px; font-size: 13px; }}
    th, td {{ padding: 8px 10px; border-bottom: 1px solid var(--border); text-align: left; }}
    th {{ background: #1c2128; position: sticky; top: 0; }}
    a {{ color: var(--accent); }}
    .badge {{ padding: 2px 6px; border-radius: 4px; font-size: 11px; border: 1px solid var(--border); }}
    .badge.DELETED_CHAT_RESOLVED {{ color: var(--ok); border-color: var(--ok); }}
    .badge.DELETED_CHAT_UNRESOLVED {{ color: var(--warn); border-color: var(--warn); }}
  </style>
</head>
<body>
<div class="wrap">
  <h1>ChatRestore — Offline Recovery Report</h1>
  <p style="color:var(--muted)">100% local forensic report. No data leaves your machine.</p>
  <div class="cards">
    <div class="card"><div>Total Recovered IDs</div><div class="num">{len(peers)}</div></div>
    <div class="card"><div>Deleted Chats Resolved</div><div class="num">{deleted_resolved_cnt}</div></div>
    <div class="card"><div>Unresolved IDs</div><div class="num">{unresolved_cnt}</div></div>
    <div class="card"><div>Media / Orphan Candidates</div><div class="num">{len(orphans)}</div></div>
  </div>

  <h2>Contacts & Dialogs</h2>
  <div class="controls">
    <input id="q" type="search" placeholder="Search by name, @username, phone, ID, or source..." oninput="filterRows()">
    <select id="st" onchange="filterRows()">
      <option value="">All statuses</option>
      <option value="DELETED_CHAT_RESOLVED">DELETED_CHAT_RESOLVED</option>
      <option value="DELETED_CHAT_UNRESOLVED">DELETED_CHAT_UNRESOLVED</option>
      <option value="ACTIVE_DIALOG">ACTIVE_DIALOG</option>
      <option value="ARCHIVED_DIALOG">ARCHIVED_DIALOG</option>
      <option value="OTHER_ACCOUNT_ACTIVE">OTHER_ACCOUNT_ACTIVE</option>
    </select>
  </div>
  <table id="peers">
    <thead><tr><th>ID</th><th>Status</th><th>Type</th><th>Name</th><th>Username</th><th>Phone</th><th>Source</th><th>Profile</th></tr></thead>
    <tbody>{''.join(peer_rows_html) or '<tr><td colspan="8">No dialog entries</td></tr>'}</tbody>
  </table>

  <h2>Media & Orphan Candidates (showing up to 200)</h2>
  <table>
    <thead><tr><th>Modified</th><th>Folder / Domain</th><th>File</th><th>Size</th><th>Type</th><th>Status</th></tr></thead>
    <tbody>{''.join(media_rows_html) or '<tr><td colspan="6">No media entries</td></tr>'}</tbody>
  </table>

  <h2>Recovery Diagnostics</h2>
  <table>
    <thead><tr><th>Source</th><th>Status</th><th>Details</th></tr></thead>
    <tbody>{''.join(diag_rows_html) or '<tr><td colspan="3">No diagnostics</td></tr>'}</tbody>
  </table>
</div>
<script>
function filterRows() {{
  const q = document.getElementById('q').value.toLowerCase();
  const st = document.getElementById('st').value;
  for (const tr of document.querySelectorAll('#peers tbody tr')) {{
    const rowSt = tr.getAttribute('data-status') || '';
    const txt = tr.innerText.toLowerCase();
    const okQ = !q || txt.includes(q);
    const okS = !st || rowSt === st;
    tr.style.display = (okQ && okS) ? '' : 'none';
  }}
}}
</script>
</body>
</html>
"""
    html_path.write_text(doc_html, encoding="utf-8")
    return html_path
