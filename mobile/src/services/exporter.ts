import * as FileSystem from "expo-file-system";
import * as Sharing from "expo-sharing";

import { RecoveredUser } from "../types";

function escapeCsv(val: string): string {
  const needsQuotes = /[",\n\r]/.test(val);
  const safe = val.replace(/"/g, '""');
  return needsQuotes ? `"${safe}"` : safe;
}

export function buildContactsCsv(users: RecoveredUser[]): string {
  const header = [
    "dialog_id",
    "status",
    "entity_type",
    "name",
    "previous_names",
    "username",
    "phone",
    "account",
    "source",
    "confidence",
    "deep_link",
    "last_seen",
  ].join(",");

  const rows = users.map((u) =>
    [
      String(u.dialogId),
      u.status,
      u.entityType,
      u.name,
      u.previousNames.join("; "),
      u.username ? `@${u.username}` : "",
      u.phone,
      u.accountLabel,
      u.source,
      u.confidence,
      u.deepLink,
      u.lastSeen,
    ]
      .map(escapeCsv)
      .join(",")
  );

  return "\uFEFF" + [header, ...rows].join("\n");
}

export async function shareContactsCsv(users: RecoveredUser[]): Promise<void> {
  const csv = buildContactsCsv(users);
  const target = `${FileSystem.cacheDirectory}chatrestore_contacts.csv`;
  await FileSystem.writeAsStringAsync(target, csv, {
    encoding: FileSystem.EncodingType.UTF8,
  });
  const canShare = await Sharing.isAvailableAsync();
  if (!canShare) {
    throw new Error("Sharing is unavailable on this device.");
  }
  await Sharing.shareAsync(target, {
    mimeType: "text/csv",
    dialogTitle: "Export ChatRestore Contacts",
  });
}
