import { NativeModules, Platform } from "react-native";

import { DiagnosticItem, RecoveredUser } from "../types";

interface AndroidForensicsNative {
  hasUsageStatsPermission(): Promise<boolean>;
  openUsageStatsSettings(): Promise<void>;
  hasNotificationPermission(): Promise<boolean>;
  openNotificationSettings(): Promise<void>;
  scanTelegramUsageStats(): Promise<
    Array<{
      dialogId: number;
      firstSeen: string;
      lastSeen: string;
      eventCount: number;
      channelHint: string;
    }>
  >;
  getCapturedNotifications(): Promise<
    Array<{
      title: string;
      text: string;
      shortcutId: string;
      channelId: string;
      timestamp: string;
    }>
  >;
  clearCapturedNotifications(): Promise<void>;
}

const nativeMod = NativeModules.AndroidForensics as AndroidForensicsNative | undefined;

export async function getPlatformCapabilities(): Promise<{
  isAndroidNative: boolean;
  hasUsageStats: boolean;
  hasNotificationListener: boolean;
}> {
  if (Platform.OS !== "android" || !nativeMod) {
    return {
      isAndroidNative: false,
      hasUsageStats: false,
      hasNotificationListener: false,
    };
  }
  const [hasUsageStats, hasNotificationListener] = await Promise.all([
    nativeMod.hasUsageStatsPermission().catch(() => false),
    nativeMod.hasNotificationPermission().catch(() => false),
  ]);
  return {
    isAndroidNative: true,
    hasUsageStats,
    hasNotificationListener,
  };
}

export async function openUsageStatsPermission(): Promise<void> {
  if (Platform.OS === "android" && nativeMod) {
    await nativeMod.openUsageStatsSettings();
  }
}

export async function openNotificationListenerPermission(): Promise<void> {
  if (Platform.OS === "android" && nativeMod) {
    await nativeMod.openNotificationSettings();
  }
}

export async function scanOnDeviceAndroid(): Promise<{
  users: RecoveredUser[];
  diagnostics: DiagnosticItem[];
}> {
  if (Platform.OS !== "android") {
    return {
      users: [],
      diagnostics: [
        {
          source: "iOS App Container Sandbox",
          status: "restricted",
          details:
            "Apple isolates Telegram's internal database from other apps. Use Direct MTProto Scan above or import an unencrypted iOS backup scan.",
        },
      ],
    };
  }

  if (!nativeMod) {
    return {
      users: [],
      diagnostics: [
        {
          source: "Android Native Bridge (Expo Go mode)",
          status: "restricted",
          details:
            "On-device UsageStats & Notification capture require the installed ChatRestore APK build (not Expo Go). Use Direct MTProto Scan or JSON import.",
        },
      ],
    };
  }

  const users: RecoveredUser[] = [];
  const diagnostics: DiagnosticItem[] = [];

  const hasUsage = await nativeMod.hasUsageStatsPermission().catch(() => false);
  if (hasUsage) {
    const events = await nativeMod.scanTelegramUsageStats();
    for (const ev of events) {
      const slotHint = ev.channelHint ? `Slot ${ev.channelHint}` : "Android";
      users.push({
        id: `tg_${ev.dialogId}`,
        dialogId: ev.dialogId,
        status: "DELETED_CHAT_UNRESOLVED",
        entityType: ev.dialogId > 0 ? "user_or_bot" : "group_channel_or_secret",
        name: "",
        previousNames: [],
        username: "",
        phone: "",
        bio: "",
        accountLabel: slotHint,
        source: "android_usagestats",
        confidence: "low",
        deepLink: ev.dialogId > 0 ? `tg://openmessage?user_id=${ev.dialogId}` : "",
        firstSeen: ev.firstSeen,
        lastSeen: ev.lastSeen,
        relatedMediaCount: 0,
        notes: `${ev.eventCount} UsageStats shortcut events on device.`,
      });
    }
    diagnostics.push({
      source: "Android UsageStatsManager (On-Device)",
      status: "available",
      details: `Extracted ${events.length} Telegram dialog IDs directly from system usage events.`,
    });
  } else {
    diagnostics.push({
      source: "Android UsageStatsManager (On-Device)",
      status: "disabled",
      details: "Grant Usage Access permission in Scan settings to read Telegram dialog shortcuts on-device.",
    });
  }

  const hasNotif = await nativeMod.hasNotificationPermission().catch(() => false);
  if (hasNotif) {
    const notifs = await nativeMod.getCapturedNotifications();
    for (const n of notifs) {
      const m = n.shortcutId.match(/^(?:n?did\d*)_(-?\d+)$/);
      const did = m ? Number(m[1]) : 0;
      if (!did && !n.title) continue;
      users.push({
        id: did ? `tg_${did}` : `notif_${n.title.toLowerCase()}`,
        dialogId: did,
        status: "CAPTURED_NOTIFICATION",
        entityType: did < 0 ? "group_or_channel" : "user",
        name: n.title,
        previousNames: [],
        username: "",
        phone: "",
        bio: "",
        accountLabel: n.channelId.startsWith("3") ? "Slot 3" : n.channelId.startsWith("0") ? "Slot 0" : "Android",
        source: "notification_listener",
        confidence: "high",
        deepLink: did > 0 ? `tg://openmessage?user_id=${did}` : "",
        firstSeen: n.timestamp,
        lastSeen: n.timestamp,
        relatedMediaCount: 0,
        notes: n.text ? `Captured notification: ${n.text.slice(0, 100)}` : "Captured notification header.",
      });
    }
    diagnostics.push({
      source: "ChatRestore Notification Capture",
      status: "available",
      details: `${notifs.length} Telegram notifications preserved locally (survives Delete for Both).`,
    });
  } else {
    diagnostics.push({
      source: "ChatRestore Notification Capture",
      status: "disabled",
      details: "Enable Notification Access so future incoming messages stay saved locally even if deleted.",
    });
  }

  return { users, diagnostics };
}
