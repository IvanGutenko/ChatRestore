import * as Clipboard from "expo-clipboard";
import React, { useState } from "react";
import {
  Linking,
  Modal,
  Pressable,
  SafeAreaView,
  ScrollView,
  StyleSheet,
  Text,
  View,
} from "react-native";

import { COLORS, MONO_FONT } from "../theme";
import { RecoveredUser } from "../types";

interface Props {
  user: RecoveredUser | null;
  onClose: () => void;
}

const STATUS_LABELS: Record<RecoveredUser["status"], string> = {
  DELETED_CHAT_RESOLVED: "Recovered deleted chat",
  DELETED_CHAT_UNRESOLVED: "Unresolved dialog ID",
  ACTIVE_DIALOG: "Active chat",
  ARCHIVED_DIALOG: "Archived chat",
  CAPTURED_NOTIFICATION: "Captured notification",
  IMPORTED_CONTACT: "Imported contact",
};

export function UserDetailModal({ user, onClose }: Props) {
  const [copiedMsg, setCopiedMsg] = useState("");

  if (!user) return null;

  const displayName = user.name || (user.username ? `@${user.username}` : `User ${user.dialogId}`);
  const initials = displayName.replace(/^@/, "").slice(0, 2).toUpperCase();

  const copyText = async (label: string, val: string) => {
    await Clipboard.setStringAsync(val);
    setCopiedMsg(`Copied ${label}`);
    setTimeout(() => setCopiedMsg(""), 1800);
  };

  const openInTelegram = async () => {
    const url =
      user.deepLink ||
      (user.username
        ? `https://t.me/${user.username}`
        : user.dialogId > 0
          ? `tg://openmessage?user_id=${user.dialogId}`
          : "");
    if (!url) return;
    try {
      await Linking.openURL(url);
    } catch {
      if (user.username) {
        await Linking.openURL(`https://t.me/${user.username}`);
      }
    }
  };

  return (
    <Modal visible={Boolean(user)} animationType="slide" presentationStyle="pageSheet" onRequestClose={onClose}>
      <SafeAreaView style={styles.root}>
        <View style={styles.header}>
          <Text style={styles.headerTitle}>User profile</Text>
          <Pressable onPress={onClose} style={styles.closeBtn}>
            <Text style={styles.closeText}>Done</Text>
          </Pressable>
        </View>

        <ScrollView contentContainerStyle={styles.content}>
          <View style={styles.heroCard}>
            <View style={styles.avatar}>
              <Text style={styles.avatarText}>{initials}</Text>
            </View>
            <Text style={styles.name}>{displayName}</Text>
            {user.username ? <Text style={styles.username}>@{user.username}</Text> : null}
            <View style={styles.badgeRow}>
              <View style={[styles.badge, user.status === "DELETED_CHAT_RESOLVED" ? styles.badgeOk : styles.badgeNeutral]}>
                <Text
                  style={[
                    styles.badgeText,
                    user.status === "DELETED_CHAT_RESOLVED" ? styles.badgeOkText : styles.badgeNeutralText,
                  ]}
                >
                  {STATUS_LABELS[user.status]}
                </Text>
              </View>
              <View style={styles.badgeNeutral}>
                <Text style={styles.badgeNeutralText}>Confidence: {user.confidence}</Text>
              </View>
            </View>
          </View>

          {user.deepLink ? (
            <Pressable style={styles.primaryBtn} onPress={openInTelegram}>
              <Text style={styles.primaryBtnText}>Open in Telegram</Text>
            </Pressable>
          ) : null}

          <View style={styles.actionRow}>
            <Pressable style={styles.secondaryBtn} onPress={() => copyText("User ID", String(user.dialogId))}>
              <Text style={styles.secondaryBtnText}>Copy ID</Text>
            </Pressable>
            {user.username ? (
              <Pressable style={styles.secondaryBtn} onPress={() => copyText("username", `@${user.username}`)}>
                <Text style={styles.secondaryBtnText}>Copy @username</Text>
              </Pressable>
            ) : null}
            {user.phone ? (
              <Pressable style={styles.secondaryBtn} onPress={() => copyText("phone", user.phone)}>
                <Text style={styles.secondaryBtnText}>Copy phone</Text>
              </Pressable>
            ) : null}
          </View>
          {copiedMsg ? <Text style={styles.copiedText}>{copiedMsg}</Text> : null}

          <View style={styles.section}>
            <Text style={styles.sectionTitle}>Identity & provenance</Text>
            <DetailRow label="User / Dialog ID" value={String(user.dialogId)} mono />
            <DetailRow label="Entity type" value={user.entityType} />
            <DetailRow label="Phone" value={user.phone || "Not shared"} mono />
            <DetailRow label="Account" value={user.accountLabel || "Primary"} />
            <DetailRow label="Discovery source" value={user.source || "—"} mono />
            <DetailRow
              label="Previous names"
              value={user.previousNames.length ? user.previousNames.join(", ") : "None recorded"}
            />
            <DetailRow label="Bio" value={user.bio || "—"} />
            <DetailRow label="First seen" value={user.firstSeen || "—"} mono />
            <DetailRow label="Last seen" value={user.lastSeen || "—"} mono />
            <DetailRow label="Related media" value={String(user.relatedMediaCount)} mono />
          </View>

          {user.notes ? (
            <View style={styles.section}>
              <Text style={styles.sectionTitle}>Forensic notes</Text>
              <Text style={styles.notesText}>{user.notes}</Text>
            </View>
          ) : null}
        </ScrollView>
      </SafeAreaView>
    </Modal>
  );
}

function DetailRow({ label, value, mono }: { label: string; value: string; mono?: boolean }) {
  return (
    <View style={styles.row}>
      <Text style={styles.rowLabel}>{label}</Text>
      <Text style={[styles.rowValue, mono && styles.mono]} selectable>
        {value}
      </Text>
    </View>
  );
}

const styles = StyleSheet.create({
  root: { flex: 1, backgroundColor: COLORS.bg },
  header: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    paddingHorizontal: 18,
    paddingVertical: 14,
    backgroundColor: COLORS.surface,
    borderBottomWidth: 1,
    borderBottomColor: COLORS.border,
  },
  headerTitle: { fontSize: 17, fontWeight: "700", color: COLORS.ink },
  closeBtn: { paddingHorizontal: 10, paddingVertical: 4 },
  closeText: { fontSize: 16, fontWeight: "600", color: COLORS.accent },
  content: { padding: 16, gap: 14 },
  heroCard: {
    backgroundColor: COLORS.surface,
    borderWidth: 1,
    borderColor: COLORS.border,
    borderRadius: 12,
    padding: 18,
    alignItems: "center",
  },
  avatar: {
    width: 60,
    height: 60,
    borderRadius: 30,
    backgroundColor: COLORS.accentSoft,
    alignItems: "center",
    justifyContent: "center",
    marginBottom: 10,
  },
  avatarText: { fontSize: 20, fontWeight: "700", color: COLORS.accent },
  name: { fontSize: 20, fontWeight: "700", color: COLORS.ink, textAlign: "center" },
  username: { fontSize: 15, color: COLORS.accent, marginTop: 2, fontWeight: "500" },
  badgeRow: { flexDirection: "row", gap: 8, marginTop: 12, flexWrap: "wrap", justifyContent: "center" },
  badge: { paddingHorizontal: 10, paddingVertical: 4, borderRadius: 6 },
  badgeOk: { backgroundColor: COLORS.recoveredSoft },
  badgeOkText: { color: COLORS.recovered, fontSize: 12, fontWeight: "600" },
  badgeNeutral: { backgroundColor: COLORS.neutralSoft, paddingHorizontal: 10, paddingVertical: 4, borderRadius: 6 },
  badgeNeutralText: { color: COLORS.neutralBadge, fontSize: 12, fontWeight: "600" },
  badgeText: { fontSize: 12, fontWeight: "600" },
  primaryBtn: {
    backgroundColor: COLORS.accent,
    borderRadius: 10,
    paddingVertical: 13,
    alignItems: "center",
  },
  primaryBtnText: { color: "#FFFFFF", fontSize: 16, fontWeight: "600" },
  actionRow: { flexDirection: "row", gap: 8, flexWrap: "wrap" },
  secondaryBtn: {
    flex: 1,
    minWidth: 100,
    backgroundColor: COLORS.surface,
    borderWidth: 1,
    borderColor: COLORS.border,
    borderRadius: 8,
    paddingVertical: 10,
    alignItems: "center",
  },
  secondaryBtnText: { color: COLORS.ink, fontSize: 13, fontWeight: "600" },
  copiedText: { color: COLORS.recovered, fontSize: 13, textAlign: "center", fontWeight: "600" },
  section: {
    backgroundColor: COLORS.surface,
    borderWidth: 1,
    borderColor: COLORS.border,
    borderRadius: 12,
    paddingHorizontal: 14,
    paddingVertical: 10,
  },
  sectionTitle: { fontSize: 14, fontWeight: "700", color: COLORS.ink, marginBottom: 8 },
  row: {
    paddingVertical: 9,
    borderTopWidth: 1,
    borderTopColor: COLORS.border,
  },
  rowLabel: { fontSize: 12, color: COLORS.inkMuted, marginBottom: 2 },
  rowValue: { fontSize: 14, color: COLORS.ink, fontWeight: "500" },
  mono: { fontFamily: MONO_FONT, fontVariant: ["tabular-nums"] },
  notesText: { fontSize: 14, color: COLORS.inkMuted, lineHeight: 20 },
});
