import "../polyfills";

import { Api, TelegramClient } from "telegram";
import { StringSession } from "telegram/sessions";

import { DiagnosticItem, RecoveredUser, UserStatus } from "../types";

export interface MtprotoScanOutput {
  accountLabel: string;
  users: RecoveredUser[];
  diagnostics: DiagnosticItem[];
}

interface PendingAuth {
  client: TelegramClient;
  apiId: number;
  apiHash: string;
  phone: string;
  phoneCodeHash: string;
}

let pendingAuth: PendingAuth | null = null;

function extractUserEntity(
  ent: Api.User,
  status: UserStatus,
  source: string,
  accountLabel: string
): RecoveredUser {
  const did = Number(ent.id);
  const fullName = [ent.firstName, ent.lastName].filter(Boolean).join(" ").trim() || (ent.deleted ? "(Deleted Account)" : "");
  const uname = ent.username || "";
  return {
    id: `tg_${did}`,
    dialogId: did,
    status,
    entityType: ent.bot ? "bot" : "user",
    name: fullName,
    previousNames: [],
    username: uname,
    phone: ent.phone || "",
    bio: "",
    accountLabel,
    source,
    confidence: status === "DELETED_CHAT_UNRESOLVED" ? "low" : "high",
    deepLink: uname ? `https://t.me/${uname}` : `tg://openmessage?user_id=${did}`,
    firstSeen: "",
    lastSeen: "",
    relatedMediaCount: 0,
    notes: "",
  };
}

export async function sendLoginCode(apiIdRaw: string, apiHashRaw: string, phoneRaw: string): Promise<void> {
  const apiId = Number(apiIdRaw.trim());
  const apiHash = apiHashRaw.trim();
  const phone = phoneRaw.trim();
  if (!apiId || !apiHash || !phone) {
    throw new Error("Enter API ID, API Hash, and phone number.");
  }

  const client = new TelegramClient(new StringSession(""), apiId, apiHash, {
    connectionRetries: 3,
    useWSS: true,
  });
  await client.connect();
  const res = await client.sendCode({ apiId, apiHash }, phone);
  pendingAuth = {
    client,
    apiId,
    apiHash,
    phone,
    phoneCodeHash: res.phoneCodeHash,
  };
}

export async function completeLogin(codeRaw: string, passwordRaw?: string): Promise<string> {
  if (!pendingAuth) {
    throw new Error("No pending login session. Request a login code first.");
  }
  const { client, apiId, apiHash, phone, phoneCodeHash } = pendingAuth;
  const code = codeRaw.trim();
  if (!code) {
    throw new Error("Enter the verification code sent to Telegram.");
  }

  try {
    await client.invoke(
      new Api.auth.SignIn({
        phoneNumber: phone,
        phoneCodeHash,
        phoneCode: code,
      })
    );
  } catch (err: unknown) {
    const msg = err instanceof Error ? err.message : String(err);
    if (msg.includes("SESSION_PASSWORD_NEEDED")) {
      if (!passwordRaw || !passwordRaw.trim()) {
        throw new Error("2FA_REQUIRED");
      }
      await client.signInWithPassword(
        { apiId, apiHash },
        {
          password: async () => passwordRaw.trim(),
          onError: (pwErr: Error) => {
            throw pwErr;
          },
        }
      );
    } else {
      throw err;
    }
  }

  const sessionStr = String(client.session.save());
  await client.disconnect();
  pendingAuth = null;
  return sessionStr;
}

export async function runDirectMtprotoScan(
  apiIdRaw: string,
  apiHashRaw: string,
  sessionString: string,
  existingUsers: RecoveredUser[],
  onProgress: (line: string) => void
): Promise<MtprotoScanOutput> {
  const apiId = Number(apiIdRaw.trim());
  const apiHash = apiHashRaw.trim();
  if (!apiId || !apiHash || !sessionString) {
    throw new Error("Telegram session not found. Sign in first.");
  }

  const client = new TelegramClient(new StringSession(sessionString), apiId, apiHash, {
    connectionRetries: 3,
    useWSS: true,
  });

  try {
    onProgress("Connecting to Telegram MTProto over TLS WebSocket...");
    await client.connect();
    const authorized = await client.isUserAuthorized();
    if (!authorized) {
      throw new Error("Session expired or unauthorized. Please sign in again.");
    }

    const me = (await client.getMe()) as Api.User;
    const accountLabel = me.username ? `@${me.username}` : String(me.id);
    onProgress(`Signed in as ${me.firstName || ""} (${accountLabel}).`);

    const activeUserIds = new Set<number>();
    const archivedUserIds = new Set<number>();
    const entityMap = new Map<number, { user: Api.User; source: string }>();

    const registerUser = (u: unknown, source: string) => {
      if (!(u instanceof Api.User)) return;
      const uid = Number(u.id);
      if (uid === Number(me.id) || uid === 777000 || uid === 489000) return;
      if (!entityMap.has(uid)) {
        entityMap.set(uid, { user: u, source });
      }
    };

    onProgress("Fetching active & archived dialogs...");
    const activeDialogs = await client.getDialogs({ limit: 150, folder: 0 });
    for (const d of activeDialogs) {
      if (d.entity instanceof Api.User) {
        activeUserIds.add(Number(d.entity.id));
        registerUser(d.entity, "active_dialogs");
      }
    }

    const archivedDialogs = await client.getDialogs({ limit: 100, folder: 1 });
    for (const d of archivedDialogs) {
      if (d.entity instanceof Api.User) {
        archivedUserIds.add(Number(d.entity.id));
        registerUser(d.entity, "archived_dialogs");
      }
    }
    onProgress(`Loaded ${activeDialogs.length} active + ${archivedDialogs.length} archived dialogs.`);

    onProgress("Fetching contacts & blocklist...");
    const contactsRes = await client.invoke(new Api.contacts.GetContacts({ hash: 0 as unknown as Api.long }));
    if (contactsRes instanceof Api.contacts.Contacts) {
      for (const u of contactsRes.users) {
        registerUser(u, "contacts");
      }
    }

    try {
      const blockedRes = await client.invoke(new Api.contacts.GetBlocked({ offset: 0, limit: 200 }));
      for (const u of blockedRes.users) {
        registerUser(u, "blocked");
      }
    } catch {
      // Ignore optional blocklist rate limit
    }

    try {
      onProgress("Fetching call history & Saved Messages forwards...");
      const calls = await client.getMessages(undefined, {
        filter: new Api.InputMessagesFilterPhoneCalls({}),
        limit: 100,
      });
      for (const msg of calls) {
        if (msg.sender instanceof Api.User) {
          registerUser(msg.sender, "call_history");
        }
      }
    } catch {
      // Ignore if call history filter is unavailable
    }

    // Build set of locally discovered IDs (from Android UsageStats / Notifications / Import)
    const knownLocalIds = new Set<number>(existingUsers.map((u) => u.dialogId).filter((id) => id > 0));
    const discoveredUsers: RecoveredUser[] = [];

    for (const [uid, info] of entityMap.entries()) {
      let status: UserStatus;
      if (activeUserIds.has(uid)) {
        status = "ACTIVE_DIALOG";
      } else if (archivedUserIds.has(uid)) {
        status = "ARCHIVED_DIALOG";
      } else {
        // User is in contacts / blocked / call history, NOT in active or archived dialogs -> deleted chat candidate!
        status = "DELETED_CHAT_RESOLVED";
      }
      const userObj = extractUserEntity(info.user, status, info.source, accountLabel);
      if (knownLocalIds.has(uid) && status === "DELETED_CHAT_RESOLVED") {
        userObj.notes = "Matched locally captured ID against MTProto graph.";
      } else if (status === "DELETED_CHAT_RESOLVED") {
        userObj.notes = "Present in contacts/blocked/calls with no active chat.";
      }
      discoveredUsers.push(userObj);
    }

    onProgress(`Found ${discoveredUsers.length} user entities (${discoveredUsers.filter((u) => u.status === "DELETED_CHAT_RESOLVED").length} deleted-chat candidates).`);

    return {
      accountLabel,
      users: discoveredUsers,
      diagnostics: [
        {
          source: "Direct MTProto Graph (Mobile)",
          status: "available",
          details: `Account ${accountLabel}: ${activeDialogs.length} active, ${archivedDialogs.length} archived, ${entityMap.size} unique users indexed.`,
        },
      ],
    };
  } finally {
    await client.disconnect();
  }
}
