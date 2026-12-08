<p align="center">
  <img src="assets/banner.svg" alt="ChatRestore Banner" width="100%" />
</p>

<p align="center">
  <strong>Recover deleted Telegram chats, contacts, <code>@usernames</code>, voice notes, documents, and cached media — even without a prior backup.</strong>
</p>

<p align="center">
  <a href="README.md">English</a> · <a href="README.ru.md">Русский</a>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.11%2B-3776ab?style=flat-square&logo=python&logoColor=white" alt="Python 3.11+" />
  <img src="https://img.shields.io/badge/Platform-Android%20%7C%20iOS-2ea44f?style=flat-square" alt="Android & iOS" />
  <img src="https://img.shields.io/badge/Privacy-100%25%20Local-0ea5e9?style=flat-square" alt="100% Local" />
  <img src="https://img.shields.io/badge/License-MIT-f59e0b?style=flat-square" alt="MIT License" />
  <img src="https://github.com/IvanGutenko/ChatRestore/actions/workflows/ci.yml/badge.svg" alt="CI" />
</p>

---

**ChatRestore** is a local-first digital forensics toolkit built to **recover deleted Telegram chats, identify lost contacts (`@username`, User ID, phone, bio), and surface orphaned media files** (photos, videos, `.ogg` voice notes, and extensionless documents) after a chat has been deleted — including *"Delete for both sides"*, **without requiring a pre-created Telegram export**.

> **100% Local & Read-Only:** Your sessions, phone numbers, API keys, and recovered artifacts never leave your computer.

## Demo

<p align="center">
  <img src="assets/demo.gif" alt="ChatRestore Interactive Demo" width="100%" />
</p>

---

## How It Works (3-Pillar Recovery Engine)

Telegram deletes server-side chat history immediately when a chat is cleared for both participants, and the Telegram MTProto API alone cannot restore vanished messages. **ChatRestore** combines three independent forensic layers so they reinforce each other:

```mermaid
flowchart LR
    A["1. Device Forensics<br/>(Android ADB / iOS Backup)"] --> D["Unified Correlation<br/>&amp; Orphan Diff Engine"]
    B["2. MTProto Client Graph<br/>(Dialogs, Contacts, Blocked,<br/>Calls, Groups, Media IDs)"] --> D
    C["3. SQLite / WAL Carver<br/>(iOS Postbox / Root cache4.db)"] --> D
    D --> E["Offline HTML Dashboard<br/>Contacts CSV &amp; Media Pull"]
```

1. **Device Forensics (No Root Needed):**
   - **Android (ADB):** Extracts multi-year `UsageStatsDatabase` `Token` pools (`ndid_*` / `didN_*` dialog IDs), 24h `SHORTCUT_INVOCATION` + notification channel slot correlation (`0channel_*` vs `3channel_*`), multi-account slots, and full media/cache inventory with **magic-byte classification** for extensionless `Telegram Documents` (detecting MP4, MP3, OGG voice notes, PDF, DOCX/XLSX, `#EXTM3U` HLS manifests, `.tgs` Lottie stickers).
   - **iOS (Local Unencrypted Backup):** Parses `Info.plist`, `Manifest.plist`, and `Manifest.db`, detects multi-account Postbox folders (`telegram-data/account-<id>`), classifies cached Postbox media by magic bytes, inspects `CallHistory.storedata` for Telegram VoIP calls, and carves Postbox `db_sqlite` + `-wal` files.
2. **MTProto Graph & Orphan Media Diff:**
   - Cross-references every recovered numeric dialog ID against your live/archived dialogs, address book contacts, blocked users, top peers, call history, Saved Messages forwards, and shared group members/senders.
   - Surfaces `DELETED_CHAT_RESOLVED` contacts (name, `@username`, phone, bio, profile link) and `DELETED_CHAT_UNRESOLVED` IDs (`tg://openmessage?user_id=...`).
   - Indexes live `document.id` and `photo.id` (including Android's `-<photo_id>` cache naming) and subtracts them from local storage to flag **orphan media candidates** belonging to deleted chats.
3. **Read-Only SQLite & WAL Carving:**
   - Safely scans readable tables plus raw/unallocated WAL bytes in iOS Postbox DBs or rooted Android `cache4.db` / `cache4.db-wal` for `@usernames`, `t.me/` links, phone numbers, and text fragments.

---

## Honest Capability Matrix

Different operating systems enforce different sandbox rules. ChatRestore includes built-in **Recovery Diagnostics** so you always know what was accessible and why:

| Source / Capability | Android (Non-Root, API 11+) | Android (Root / Emulator) | iOS (Unencrypted Local Backup) |
| :--- | :---: | :---: | :---: |
| Recover User / Group / Channel IDs from OS dumps | Yes (`UsageStats` multi-year pools) | Yes | Partial (from Postbox DB / CallHistory) |
| Resolve deleted contacts (`@username`, name, phone) via MTProto | Yes | Yes | Yes |
| Recover cached photos, videos, `.ogg` voice notes & documents | Yes (`/sdcard/Android/data/...`) | Yes | Yes (`postbox/media/`) |
| Identify orphan media from deleted chats | Yes (Cache − Live MTProto Diff) | Yes | Yes |
| Multi-account slot separation | Yes (`0channel_*` / `didN_*` / `--extra-sync`) | Yes | Yes (`account-<id>`) |
| Recover raw text of deleted messages from `cache4.db` / WAL | Blocked by OS sandbox | Yes (`sqlite-carve`) | Partial (`postbox/db_sqlite` + `-wal`) |

---

## Quickstart

### Prerequisites
- Python **3.11+**
- **For Android:** `adb` installed and USB Debugging enabled on your phone
- **For iOS:** An unencrypted local backup created via Finder (macOS), Apple Devices / iTunes (Windows), or `idevicebackup2` (Linux)
- **For MTProto resolution:** Free `api_id` and `api_hash` from [my.telegram.org/apps](https://my.telegram.org/apps)

### Installation

```bash
git clone https://github.com/IvanGutenko/ChatRestore.git
cd ChatRestore
python3 -m venv .venv
source .venv/bin/activate  # On Windows: .venv\Scripts\activate
pip install -e .
```

Copy `.env.example` to `.env` if you plan to run MTProto resolution:

```bash
cp .env.example .env
# Edit .env and add TG_API_ID and TG_API_HASH
```

---

### 1. Android Recovery (ADB + MTProto + Orphan Diff)

```bash
# Scan connected Android phone (all dates, or filter e.g. --since 2025-09-01 --until 2025-09-30)
chat-restore adb-scan --out output/adb_scan

# Resolve recovered dialog IDs & find orphan media via MTProto API
chat-restore mtproto-sync \
  --adb-json output/adb_scan/adb_scan.json \
  --media-since 2025-09-01 \
  --scan-groups \
  --out output/mtproto_sync
```

> **Multi-account tip:** If you use multiple Telegram accounts on one phone, sync the second account separately and pass `--extra-sync output/account2/mtproto_sync.json` to filter out its live dialogs and media.

### 2. iOS Local Backup Recovery

```bash
chat-restore ios-scan \
  --backup-dir /path/to/ios-backup-udid \
  --out output/ios_scan
```

### 3. Search Existing Chats by Intent (e.g., Dating / Acquaintance)

```bash
chat-restore search-chats \
  --preset dating \
  --adb-json output/adb_scan/adb_scan.json \
  --mtproto-json output/mtproto_sync/mtproto_sync.json \
  --out output/dating_search
```

### 4. SQLite / WAL Forensic Carving (iOS Postbox or Rooted Android `cache4.db`)

```bash
chat-restore sqlite-carve --db /path/to/cache4.db --out output/sqlite_carve
```

### 5. Selective Media Pull & Offline HTML Dashboard

```bash
# Pull only orphan voice notes from a specific date window
chat-restore pull-media \
  --orphans-json output/mtproto_sync/mtproto_sync.json \
  --category audio --since 2025-09-01 --until 2025-09-30 \
  --out output/pulled_audio

# Generate combined offline HTML dashboard + contacts CSV
chat-restore export \
  --adb-json output/adb_scan/adb_scan.json \
  --mtproto-json output/mtproto_sync/mtproto_sync.json \
  --out output/export
```

Open `output/export/dashboard.html` in any browser to search, filter, and open recovered profiles (`https://t.me/...` or `tg://openmessage?user_id=...`) completely offline.

---

## Mobile App (Android & iOS)

The `mobile/` workspace contains the cross-platform React Native (Expo + TypeScript) mobile client so you can browse recovered users and run Telegram recovery directly on your phone:

- **Found Users screen inside ChatRestore:** Search across names, `@usernames`, phone numbers, and numeric IDs; filter by recovery status (`Resolved`, `Active`, `Archived`, `Unresolved`) and Telegram account slot; inspect full profile details, provenance sources, `Open in Telegram` deep-links (`https://t.me/...` / `tg://openmessage?user_id=...`), copy actions, and CSV export.
- **Direct MTProto recovery:** Sign in with your own `my.telegram.org` `api_id` / `api_hash` (stored locally via `expo-secure-store`) to resolve contacts, active/archived dialogs, blocklist peers, and call logs over TLS WebSockets.
- **JSON & Official Telegram Export import:** Load `mtproto_sync.json`, `adb_scan.json`, `ios_scan.json`, or Telegram Desktop/Mobile `result.json` straight into the app (`Scan` tab) or try the synthetic demo dataset.
- **Android on-device hooks:** Includes a custom native Kotlin module (`PACKAGE_USAGE_STATS` for Telegram shortcut events and an opt-in `NotificationListenerService` for incoming Telegram sender captures). On iOS, OS sandboxing blocks background access to Telegram's container, so Direct MTProto + JSON import work natively without jailbreak.

**Install or run on your phone:**
- **Android APK:** Download the `ChatRestore-android-apk` artifact from the [**GitHub Actions (`Mobile Android APK`)**](https://github.com/IvanGutenko/ChatRestore/actions/workflows/mobile-android.yml) workflow runs (or attached to GitHub Releases on `v*` tags) and sideload it onto your Android phone.
- **iOS & Android from source (Expo):**
  ```bash
  cd mobile
  npm install
  npx expo start
  ```

---

## Roadmap

- **Stage 1 (Current MVP):** Android ADB (`UsageStats` + Storage + Magic Bytes), iOS unencrypted backup scanner, MTProto ID resolution & orphan media diff, SQLite/WAL carver, offline HTML dashboard & CSV export.
- **Stage 2:** Desktop forensics (Telegram Desktop `tdata` & `web.telegram.org` IndexedDB), multi-device catalog merging, local voice message transcription (Whisper), and natural-language smart search.
- **Stage 3:** Cross-platform desktop UI (Windows, macOS, Linux) and automated encrypted Smart Backup.

---

## Privacy, Security & Responsible Use

Read [SECURITY.md](SECURITY.md) before using or contributing. ChatRestore is built strictly for recovering data on **your own devices and accounts**. Never unlock bootloaders or wipe a device before extracting accessible data first — unlocking a bootloader triggers a factory reset on most Android phones (including Samsung Knox devices) and destroys `/data`.

---

## Contributing & License

Pull requests, new forensic signatures, and platform adapters are welcome! See [CONTRIBUTING.md](CONTRIBUTING.md).

Released under the [MIT License](LICENSE). If ChatRestore helped you recover lost contacts or files, consider giving the repository a **Star**!
