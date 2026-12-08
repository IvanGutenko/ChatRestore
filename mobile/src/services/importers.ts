import {
  ConfidenceLevel,
  DiagnosticItem,
  MediaCandidate,
  RecoveredUser,
  UserStatus,
} from "../types";

export interface ParsedImportBundle {
  format: "mtproto_sync" | "adb_scan" | "ios_scan" | "telegram_export";
  users: RecoveredUser[];
  media: MediaCandidate[];
  diagnostics: DiagnosticItem[];
  accounts: string[];
}

const STATUS_PRIORITY: Record<UserStatus, number> = {
  DELETED_CHAT_RESOLVED: 6,
  CAPTURED_NOTIFICATION: 5,
  IMPORTED_CONTACT: 4,
  ACTIVE_DIALOG: 3,
  ARCHIVED_DIALOG: 2,
  DELETED_CHAT_UNRESOLVED: 1,
};

const CONF_PRIORITY: Record<ConfidenceLevel, number> = {
  high: 3,
  medium: 2,
  low: 1,
};

function cleanUsername(raw: unknown): string {
  if (typeof raw !== "string") return "";
  return raw.trim().replace(/^@+/, "");
}

function buildDeepLink(dialogId: number, username: string): string {
  if (username) return `https://t.me/${username}`;
  if (dialogId > 0) return `tg://openmessage?user_id=${dialogId}`;
  return "";
}

function normalizeStatus(raw: unknown): UserStatus {
  const val = String(raw || "");
  if (
    val === "DELETED_CHAT_RESOLVED" ||
    val === "DELETED_CHAT_UNRESOLVED" ||
    val === "ACTIVE_DIALOG" ||
    val === "ARCHIVED_DIALOG" ||
    val === "CAPTURED_NOTIFICATION" ||
    val === "IMPORTED_CONTACT"
  ) {
    return val;
  }
  return "DELETED_CHAT_UNRESOLVED";
}

function confidenceForStatus(status: UserStatus, hasIdentity: boolean): ConfidenceLevel {
  if (status === "DELETED_CHAT_RESOLVED" || status === "ACTIVE_DIALOG" || status === "ARCHIVED_DIALOG") {
    return "high";
  }
  if (hasIdentity) return "medium";
  return "low";
}

export function mergeUsers(existing: RecoveredUser[], incoming: RecoveredUser[]): RecoveredUser[] {
  const byKey = new Map<string, RecoveredUser>();

  const keyFor = (u: RecoveredUser): string => {
    if (u.dialogId !== 0) return `id:${u.dialogId}`;
    if (u.username) return `u:${u.username.toLowerCase()}`;
    return `id:${u.id}`;
  };

  for (const item of existing) {
    byKey.set(keyFor(item), { ...item, previousNames: [...(item.previousNames || [])] });
  }

  for (const inc of incoming) {
    const key = keyFor(inc);
    const prev = byKey.get(key);
    if (!prev) {
      byKey.set(key, { ...inc, previousNames: [...(inc.previousNames || [])] });
      continue;
    }

    const prevNames = new Set(prev.previousNames || []);
    if (prev.name && inc.name && prev.name !== inc.name) {
      prevNames.add(prev.name);
    }
    for (const pn of inc.previousNames || []) {
      if (pn && pn !== (inc.name || prev.name)) prevNames.add(pn);
    }

    const chosenStatus =
      STATUS_PRIORITY[inc.status] >= STATUS_PRIORITY[prev.status] ? inc.status : prev.status;
    const chosenName = inc.name || prev.name;
    const chosenUsername = inc.username || prev.username;
    const chosenPhone = inc.phone || prev.phone;
    const chosenBio = inc.bio || prev.bio;
    const chosenAccount = inc.accountLabel || prev.accountLabel;
    const sources = new Set(
      [prev.source, inc.source].flatMap((s) => (s ? s.split(", ").filter(Boolean) : []))
    );
    const chosenConf =
      CONF_PRIORITY[inc.confidence] >= CONF_PRIORITY[prev.confidence]
        ? inc.confidence
        : prev.confidence;

    const firstSeen =
      prev.firstSeen && inc.firstSeen
        ? prev.firstSeen < inc.firstSeen
          ? prev.firstSeen
          : inc.firstSeen
        : prev.firstSeen || inc.firstSeen;
    const lastSeen =
      prev.lastSeen && inc.lastSeen
        ? prev.lastSeen > inc.lastSeen
          ? prev.lastSeen
          : inc.lastSeen
        : prev.lastSeen || inc.lastSeen;

    byKey.set(key, {
      ...prev,
      status: chosenStatus,
      entityType: inc.entityType && inc.entityType !== "unknown" ? inc.entityType : prev.entityType,
      name: chosenName,
      previousNames: Array.from(prevNames),
      username: chosenUsername,
      phone: chosenPhone,
      bio: chosenBio,
      accountLabel: chosenAccount,
      source: Array.from(sources).join(", "),
      confidence: chosenConf,
      deepLink: buildDeepLink(prev.dialogId || inc.dialogId, chosenUsername) || inc.deepLink || prev.deepLink,
      firstSeen,
      lastSeen,
      relatedMediaCount: Math.max(prev.relatedMediaCount, inc.relatedMediaCount),
      notes: inc.notes || prev.notes,
    });
  }

  return Array.from(byKey.values()).sort((a, b) => {
    const pDiff = STATUS_PRIORITY[b.status] - STATUS_PRIORITY[a.status];
    if (pDiff !== 0) return pDiff;
    const aHasName = a.name ? 1 : 0;
    const bHasName = b.name ? 1 : 0;
    if (aHasName !== bHasName) return bHasName - aHasName;
    return (b.lastSeen || "").localeCompare(a.lastSeen || "");
  });
}

export function filterUsers(
  users: RecoveredUser[],
  query: string,
  statusFilter: string,
  accountFilter: string = "ALL"
): RecoveredUser[] {
  const q = query.trim().toLowerCase().replace(/^@/, "");
  return users.filter((u) => {
    if (statusFilter && statusFilter !== "ALL" && u.status !== statusFilter) {
      return false;
    }
    if (accountFilter && accountFilter !== "ALL" && u.accountLabel !== accountFilter) {
      return false;
    }
    if (!q) return true;
    const haystack = [
      u.name,
      ...(u.previousNames || []),
      u.username,
      u.phone,
      String(u.dialogId),
      u.source,
      u.bio,
    ]
      .join(" ")
      .toLowerCase();
    return haystack.includes(q);
  });
}

function parseMtprotoSyncJson(data: Record<string, unknown>): ParsedImportBundle {
  const selfUser = (data.self_user || {}) as Record<string, unknown>;
  const accountLabel = selfUser.username
    ? `@${selfUser.username}`
    : selfUser.id
      ? String(selfUser.id)
      : "Primary";

  const rawPeers = Array.isArray(data.resolved_peers) ? data.resolved_peers : [];
  const users: RecoveredUser[] = rawPeers.map((raw) => {
    const p = raw as Record<string, unknown>;
    const did = Number(p.dialog_id || 0);
    const uname = cleanUsername(p.username);
    const status = normalizeStatus(p.status);
    const name = typeof p.name === "string" ? p.name : "";
    return {
      id: `tg_${did}`,
      dialogId: did,
      status,
      entityType: String(p.entity_type || p.kind || "unknown"),
      name,
      previousNames: [],
      username: uname,
      phone: typeof p.phone === "string" ? p.phone : "",
      bio: "",
      accountLabel,
      source: String(p.resolution_source || "mtproto_sync"),
      confidence: confidenceForStatus(status, Boolean(name || uname)),
      deepLink: typeof p.deep_link === "string" ? p.deep_link : buildDeepLink(did, uname),
      firstSeen: typeof p.first_event_ts === "string" ? p.first_event_ts : "",
      lastSeen: typeof p.last_event_ts === "string" ? p.last_event_ts : "",
      relatedMediaCount: 0,
      notes: "",
    };
  });

  const rawOrphans = Array.isArray(data.orphan_media) ? data.orphan_media : [];
  const media: MediaCandidate[] = rawOrphans.map((raw, idx) => {
    const m = raw as Record<string, unknown>;
    return {
      id: `orphan_${idx}_${String(m.name || "")}`,
      name: String(m.name || ""),
      bucket: String(m.bucket || ""),
      size: Number(m.size || 0),
      mtimeIso: String(m.mtime_iso || ""),
      magicType: String(m.magic_type || "Unknown"),
      status: String(m.status || "ORPHAN_CANDIDATE"),
    };
  });

  return {
    format: "mtproto_sync",
    users,
    media,
    diagnostics: [],
    accounts: accountLabel ? [accountLabel] : [],
  };
}

function parseAdbScanJson(data: Record<string, unknown>): ParsedImportBundle {
  const slots = Array.isArray(data.slots) ? (data.slots as Array<Record<string, unknown>>) : [];
  const slotMap = new Map<string, string>();
  for (const s of slots) {
    if (s.slot_index !== undefined && s.display_name) {
      slotMap.set(`slot_${s.slot_index}`, String(s.display_name));
    }
  }

  const rawDialogs = Array.isArray(data.dialogs) ? data.dialogs : [];
  const users: RecoveredUser[] = rawDialogs.map((raw) => {
    const d = raw as Record<string, unknown>;
    const did = Number(d.dialog_id || 0);
    const hints = Array.isArray(d.slot_hints) ? d.slot_hints.map(String) : [];
    const accountLabel =
      hints.map((h) => slotMap.get(h) || h).join(", ") ||
      (Array.isArray(data.account_ids) && data.account_ids.length === 1
        ? String(data.account_ids[0])
        : "Android");

    return {
      id: `tg_${did}`,
      dialogId: did,
      status: "DELETED_CHAT_UNRESOLVED",
      entityType: String(d.kind || "unknown"),
      name: "",
      previousNames: [],
      username: "",
      phone: "",
      bio: "",
      accountLabel,
      source: String(d.source || "usagestats"),
      confidence: "low",
      deepLink: buildDeepLink(did, ""),
      firstSeen: typeof d.first_event_ts === "string" ? d.first_event_ts : "",
      lastSeen: typeof d.last_event_ts === "string" ? d.last_event_ts : "",
      relatedMediaCount: 0,
      notes: d.in_latest_pool ? "Active UsageStats pool" : "Older historical UsageStats pool",
    };
  });

  const rawArtifacts = Array.isArray(data.artifacts) ? data.artifacts : [];
  const media: MediaCandidate[] = rawArtifacts.slice(0, 300).map((raw, idx) => {
    const a = raw as Record<string, unknown>;
    return {
      id: `adb_${idx}_${String(a.name || "")}`,
      name: String(a.name || ""),
      bucket: String(a.bucket || ""),
      size: Number(a.size || 0),
      mtimeIso: String(a.mtime_iso || ""),
      magicType: String(a.magic_type || a.extension || "file"),
      status: "LOCAL_CACHE",
    };
  });

  const rawDiag = Array.isArray(data.diagnostics) ? data.diagnostics : [];
  const diagnostics: DiagnosticItem[] = rawDiag.map((d) => {
    const item = d as Record<string, unknown>;
    return {
      source: String(item.source || ""),
      status: (item.status as DiagnosticItem["status"]) || "available",
      details: String(item.details || ""),
    };
  });

  const accounts = Array.isArray(data.account_ids) ? data.account_ids.map(String) : [];
  return { format: "adb_scan", users, media, diagnostics, accounts };
}

function parseIosScanJson(data: Record<string, unknown>): ParsedImportBundle {
  const accounts = Array.isArray(data.account_ids) ? data.account_ids.map(String) : [];
  const accountLabel = accounts[0] || "iOS Backup";
  const users: RecoveredUser[] = [];

  const usernames = Array.isArray(data.recovered_usernames) ? data.recovered_usernames : [];
  usernames.forEach((raw, idx) => {
    const uname = cleanUsername(raw);
    if (!uname) return;
    users.push({
      id: `ios_u_${uname.toLowerCase()}`,
      dialogId: -(9000000 + idx),
      status: "DELETED_CHAT_RESOLVED",
      entityType: "user",
      name: `@${uname}`,
      previousNames: [],
      username: uname,
      phone: "",
      bio: "",
      accountLabel,
      source: "ios_postbox_carving",
      confidence: "medium",
      deepLink: `https://t.me/${uname}`,
      firstSeen: "",
      lastSeen: "",
      relatedMediaCount: 0,
      notes: "Carved from iOS Postbox SQLite/WAL",
    });
  });

  const calls = Array.isArray(data.call_history_telegram) ? data.call_history_telegram : [];
  calls.forEach((raw, idx) => {
    const c = raw as Record<string, unknown>;
    const addr = cleanUsername(c.ZADDRESS);
    const name = typeof c.ZNAME === "string" ? c.ZNAME : addr || "Telegram Call";
    users.push({
      id: `ios_call_${idx}_${addr || name}`,
      dialogId: -(9100000 + idx),
      status: "DELETED_CHAT_RESOLVED",
      entityType: "user",
      name,
      previousNames: [],
      username: addr,
      phone: "",
      bio: "",
      accountLabel,
      source: "ios_call_history",
      confidence: "high",
      deepLink: addr ? `https://t.me/${addr}` : "",
      firstSeen: "",
      lastSeen: "",
      relatedMediaCount: 0,
      notes: "iOS CallHistory.storedata",
    });
  });

  const rawMedia = Array.isArray(data.media_artifacts) ? data.media_artifacts : [];
  const media: MediaCandidate[] = rawMedia.slice(0, 300).map((raw, idx) => {
    const m = raw as Record<string, unknown>;
    return {
      id: `ios_m_${idx}`,
      name: String(m.name || ""),
      bucket: String(m.domain || "iOS Postbox"),
      size: Number(m.size || 0),
      mtimeIso: String(m.mtime_iso || ""),
      magicType: String(m.magic_type || "file"),
      status: "IOS_BACKUP_MEDIA",
    };
  });

  const rawDiag = Array.isArray(data.diagnostics) ? data.diagnostics : [];
  const diagnostics: DiagnosticItem[] = rawDiag.map((d) => {
    const item = d as Record<string, unknown>;
    return {
      source: String(item.source || ""),
      status: (item.status as DiagnosticItem["status"]) || "available",
      details: String(item.details || ""),
    };
  });

  return { format: "ios_scan", users, media, diagnostics, accounts };
}

function parseTelegramExportJson(data: Record<string, unknown>): ParsedImportBundle {
  const users: RecoveredUser[] = [];
  const personal = (data.personal_information || {}) as Record<string, unknown>;
  const accountLabel = cleanUsername(personal.username)
    ? `@${cleanUsername(personal.username)}`
    : String(personal.user_id || "Telegram Export");

  const contactsObj = (data.contacts || {}) as Record<string, unknown>;
  const contactList = Array.isArray(contactsObj.list) ? contactsObj.list : [];
  contactList.forEach((raw, idx) => {
    const c = raw as Record<string, unknown>;
    const name = [c.first_name, c.last_name].filter(Boolean).join(" ").trim();
    const phone = typeof c.phone_number === "string" ? c.phone_number : "";
    const uname = cleanUsername(c.username);
    const did = Number(c.user_id || -(9200000 + idx));
    users.push({
      id: `exp_c_${did}`,
      dialogId: did,
      status: "IMPORTED_CONTACT",
      entityType: "user",
      name: name || phone || "Contact",
      previousNames: [],
      username: uname,
      phone,
      bio: "",
      accountLabel,
      source: "telegram_export_contacts",
      confidence: "high",
      deepLink: buildDeepLink(did, uname),
      firstSeen: typeof c.date === "string" ? c.date : "",
      lastSeen: typeof c.date === "string" ? c.date : "",
      relatedMediaCount: 0,
      notes: "",
    });
  });

  const chatsObj = (data.chats || {}) as Record<string, unknown>;
  const chatList = Array.isArray(chatsObj.list) ? chatsObj.list : [];
  chatList.forEach((raw) => {
    const ch = raw as Record<string, unknown>;
    const did = Number(ch.id || 0);
    if (!did) return;
    const msgs = Array.isArray(ch.messages) ? ch.messages : [];
    const firstDate = msgs[0] && typeof (msgs[0] as Record<string, unknown>).date === "string"
      ? String((msgs[0] as Record<string, unknown>).date)
      : "";
    const lastDate = msgs.length && typeof (msgs[msgs.length - 1] as Record<string, unknown>).date === "string"
      ? String((msgs[msgs.length - 1] as Record<string, unknown>).date)
      : "";
    users.push({
      id: `exp_ch_${did}`,
      dialogId: did,
      status: "IMPORTED_CONTACT",
      entityType: String(ch.type || "chat"),
      name: typeof ch.name === "string" ? ch.name : `Chat ${did}`,
      previousNames: [],
      username: "",
      phone: "",
      bio: "",
      accountLabel,
      source: "telegram_export_chats",
      confidence: "high",
      deepLink: buildDeepLink(did, ""),
      firstSeen: firstDate,
      lastSeen: lastDate,
      relatedMediaCount: msgs.length,
      notes: `${msgs.length} exported messages`,
    });
  });

  return {
    format: "telegram_export",
    users,
    media: [],
    diagnostics: [
      {
        source: "Telegram Desktop Export (result.json)",
        status: "available",
        details: `Imported ${users.length} contacts/chats from official Telegram export.`,
      },
    ],
    accounts: [accountLabel],
  };
}

export function parseImportedJson(rawText: string): ParsedImportBundle {
  const data = JSON.parse(rawText) as Record<string, unknown>;
  if (Array.isArray(data.resolved_peers)) {
    return parseMtprotoSyncJson(data);
  }
  if (Array.isArray(data.dialogs) && data.device) {
    return parseAdbScanJson(data);
  }
  if (Array.isArray(data.telegram_domains) || Array.isArray(data.recovered_usernames)) {
    return parseIosScanJson(data);
  }
  if (data.chats || data.contacts || data.personal_information) {
    return parseTelegramExportJson(data);
  }
  throw new Error(
    "Unrecognized JSON format. Supported: mtproto_sync.json, adb_scan.json, ios_scan.json, or Telegram result.json."
  );
}

export function createSampleDataset(): ParsedImportBundle {
  return {
    format: "mtproto_sync",
    accounts: ["@demo_account"],
    users: [
      {
        id: "tg_5012345678",
        dialogId: 5012345678,
        status: "DELETED_CHAT_RESOLVED",
        entityType: "user",
        name: "Elena K.",
        previousNames: ["Lena Design"],
        username: "elena_design",
        phone: "+15550148821",
        bio: "Product designer • Berlin",
        accountLabel: "@demo_account",
        source: "contacts, usagestats",
        confidence: "high",
        deepLink: "https://t.me/elena_design",
        firstSeen: "2025-09-04 14:20:00",
        lastSeen: "2025-09-29 19:15:10",
        relatedMediaCount: 3,
        notes: "Chat deleted on both sides; resolved via address book + UsageStats.",
      },
      {
        id: "tg_6098765432",
        dialogId: 6098765432,
        status: "DELETED_CHAT_RESOLVED",
        entityType: "user",
        name: "Marcus Vance",
        previousNames: [],
        username: "mvance_dev",
        phone: "",
        bio: "Distributed systems & Rust",
        accountLabel: "@demo_account",
        source: "blocked, usagestats",
        confidence: "high",
        deepLink: "https://t.me/mvance_dev",
        firstSeen: "2025-09-11 09:05:12",
        lastSeen: "2025-09-18 22:41:00",
        relatedMediaCount: 1,
        notes: "Found in Telegram blocklist + UsageStats pool.",
      },
      {
        id: "tg_1445566778",
        dialogId: 1445566778,
        status: "DELETED_CHAT_RESOLVED",
        entityType: "user",
        name: "Daria M.",
        previousNames: [],
        username: "daria_photo",
        phone: "+15550193304",
        bio: "35mm street photography",
        accountLabel: "@demo_account",
        source: "group_member:Design_Club",
        confidence: "medium",
        deepLink: "https://t.me/daria_photo",
        firstSeen: "2025-09-15 17:10:00",
        lastSeen: "2025-09-21 12:30:45",
        relatedMediaCount: 2,
        notes: "Resolved via shared group participant graph.",
      },
      {
        id: "tg_7711223344",
        dialogId: 7711223344,
        status: "DELETED_CHAT_UNRESOLVED",
        entityType: "user_or_bot",
        name: "",
        previousNames: [],
        username: "",
        phone: "",
        bio: "",
        accountLabel: "@demo_account",
        source: "usagestats",
        confidence: "low",
        deepLink: "tg://openmessage?user_id=7711223344",
        firstSeen: "2025-09-22 20:01:14",
        lastSeen: "2025-09-22 20:08:50",
        relatedMediaCount: 0,
        notes: "Not in contacts or shared groups; use Open in Telegram deep-link.",
      },
    ],
    media: [
      {
        id: "sample_ogg_1",
        name: "2_5393356975239103305.ogg",
        bucket: "Telegram Audio",
        size: 88224,
        mtimeIso: "2025-09-29T16:35:42",
        magicType: "OGG audio",
        status: "ORPHAN_CANDIDATE",
      },
      {
        id: "sample_pdf_1",
        name: "2_5242360695504284438",
        bucket: "Telegram Documents",
        size: 148320,
        mtimeIso: "2025-09-12T14:11:05",
        magicType: "PDF document",
        status: "ORPHAN_CANDIDATE",
      },
    ],
    diagnostics: [
      {
        source: "Demo Mode (Synthetic Dataset)",
        status: "available",
        details: "Loaded synthetic sample data. Connect your Telegram account or import a scan JSON for real results.",
      },
    ],
  };
}
