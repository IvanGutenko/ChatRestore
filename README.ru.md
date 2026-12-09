<p align="center">
  <img src="assets/banner.svg" alt="ChatRestore Banner" width="100%" />
</p>

<p align="center">
  <strong>Восстановление удалённых чатов, контактов, <code>@username</code>, голосовых сообщений и медиафайлов Telegram — даже без заранее созданной резервной копии.</strong>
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

**ChatRestore** — локальная утилита цифровой криминалистики для **восстановления информации об удалённых переписках Telegram, идентификации собеседников (`@username`, User ID, телефон, bio) и поиска «сиротских» медиафайлов** (фото, видео, голосовые `.ogg`, документы без расширений), в том числе после удаления чата у обоих участников **без предварительного бэкапа**.

> **100% локально и read-only:** ваши сессии, API-ключи, контакты и отчёты никогда не покидают ваш компьютер.

## Демонстрация

<p align="center">
  <img src="assets/demo.gif" alt="Демонстрация ChatRestore" width="100%" />
</p>

---

## Как это работает (3 уровня восстановления)

Когда переписка удаляется для обоих собеседников, серверный MTProto API сам по себе не возвращает удалённые сообщения. **ChatRestore** объединяет три независимых источника данных:

1. **Криминалистика устройства (без root):**
   - **Android (ADB):** парсит многолетние пулы `UsageStatsDatabase` (`ndid_*` / `didN_*`), сопоставляет недавние события с каналами уведомлений (`0channel_*` / `3channel_*`) для разделения мультиаккаунтов и инвентаризирует кеш и медиа с определением реального типа файлов по **magic bytes** (`Telegram Documents` без расширений, `#EXTM3U`, `.ogg`, `.tgs`, PDF, DOCX/XLSX).
   - **iOS (локальная резервная копия без шифрования):** разбирает `Info.plist`, `Manifest.plist` и `Manifest.db`, определяет аккаунты (`telegram-data/account-<id>`), классифицирует медиа из `postbox/media/` по magic bytes, проверяет `CallHistory.storedata` на звонки Telegram и сканирует `postbox/db/db_sqlite` + `-wal`.
2. **MTProto-граф аккаунта и дельта-поиск «сиротских» медиа:**
   - Сверяет каждый найденный числовой ID с активными и архивными диалогами, контактами, чёрным списком, top peers, историей звонков, пересылками в «Избранном» и участниками/авторами общих групп.
   - Помечает восстановленных собеседников из удалённых переписок (`DELETED_CHAT_RESOLVED`: имя, `@username`, телефон, bio) и формирует `tg://openmessage?user_id=...` для неразрешённых ID.
   - Индексирует живые `document.id` и `photo.id` (с учётом формата кеша Android `-<photo_id>`) и вычитает их из локальных файлов, чтобы выделить медиа из удалённых чатов.
3. **Read-only карвинг SQLite и WAL (`sqlite-carve`):**
   - Извлекает `@username`, ссылки `t.me/`, номера телефонов и текстовые фрагменты из баз iOS Postbox или `cache4.db` / `cache4.db-wal` (на root-устройствах Android).

---

## Быстрый старт

```bash
git clone https://github.com/IvanGutenko/ChatRestore.git
cd ChatRestore
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
cp .env.example .env
# Укажите TG_API_ID и TG_API_HASH с https://my.telegram.org/apps
```

### Основные команды

```bash
# 1. Android: скан телефона по USB (ADB)
chat-restore adb-scan --out output/adb_scan

# 2. MTProto: резолв ID собеседников и поиск «сиротских» медиа
chat-restore mtproto-sync \
  --adb-json output/adb_scan/adb_scan.json \
  --media-since 2025-09-01 \
  --scan-groups \
  --out output/mtproto_sync

# 3. iOS: скан локальной незашифрованной резервной копии
chat-restore ios-scan --backup-dir /path/to/ios-backup --out output/ios_scan

# 4. Поиск по перепискам (например, знакомства)
chat-restore search-chats \
  --preset dating \
  --adb-json output/adb_scan/adb_scan.json \
  --mtproto-json output/mtproto_sync/mtproto_sync.json \
  --out output/dating_search

# 5. Карвинг SQLite + WAL (iOS db_sqlite или root Android cache4.db)
chat-restore sqlite-carve --db /path/to/cache4.db --out output/sqlite_carve

# 6. Выборочное извлечение голосовых/медиа и оффлайн HTML-дашборд
chat-restore pull-media --orphans-json output/mtproto_sync/mtproto_sync.json --category audio --out output/audio
chat-restore export --adb-json output/adb_scan/adb_scan.json --mtproto-json output/mtproto_sync/mtproto_sync.json --out output/export
```

Откройте `output/export/dashboard.html` в браузере для удобного поиска и фильтрации контактов и медиа полностью оффлайн.

---

## Мобильное приложение (Android и iOS)

> **Скачать на Android:** [**ChatRestore-v0.2.0-android.apk**](https://github.com/IvanGutenko/ChatRestore/releases/latest/download/ChatRestore-v0.2.0-android.apk) · [**Страница релиза (`v0.2.0`)**](https://github.com/IvanGutenko/ChatRestore/releases/tag/v0.2.0)

ChatRestore развивается по модели **Open-Core**:

- **Открытое ядро (этот репозиторий, MIT):** консольный Python-инструментарий (`adb-scan`, `ios-scan`, `mtproto-sync`, `pull-media`, `export`) и оффлайн HTML-отчёт полностью открыты для аудита и локального запуска с ПК.
- **Мобильное приложение ChatRestore (Android `.apk` / iOS):** отдельное мобильное приложение с экраном **«Найденные пользователи»** прямо внутри ChatRestore, прямым MTProto-сканером, нативными модулями Android (`UsageStats` + перехват уведомлений) и импортом JSON.
  - **Бесплатный просмотр:** автоматически выбирает и открывает **3 самых сложных находки**, которые пользователь не смог бы найти вручную (совпадения Android `UsageStats`, уведомления до удаления, пересылки в «Избранном», общие группы, скрытые `top_peers`).
  - **Разблокировка Pro и доступ к iOS:** пишите в Telegram [**@wertdxq**](https://t.me/wertdxq).

---

## Важное предупреждение перед получением root

**Не разблокируйте загрузчик на Android ради восстановления текущих данных!** На большинстве смартфонов (включая Samsung) разблокировка загрузчика принудительно запускает **Factory Reset** и стирает `/data` ещё до появления root-прав. Сначала всегда снимайте всё доступное без root через `adb-scan` и `mtproto-sync`.

## Лицензия

Проект распространяется по лицензии [MIT](LICENSE). Если проект помог — поставьте репозиторию **Star** на GitHub!
