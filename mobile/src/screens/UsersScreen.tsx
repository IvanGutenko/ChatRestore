import React, { useMemo, useState } from "react";
import {
  FlatList,
  Pressable,
  ScrollView,
  StyleSheet,
  Text,
  TextInput,
  View,
} from "react-native";

import { filterUsers } from "../services/importers";
import { COLORS, MONO_FONT } from "../theme";
import { RecoveredUser } from "../types";

interface Props {
  users: RecoveredUser[];
  accounts: string[];
  onSelectUser: (user: RecoveredUser) => void;
  onGoToScan: () => void;
  onLoadSample: () => void;
}

const FILTERS = [
  { id: "ALL", label: "All" },
  { id: "DELETED_CHAT_RESOLVED", label: "Deleted resolved" },
  { id: "CAPTURED_NOTIFICATION", label: "Notifications" },
  { id: "DELETED_CHAT_UNRESOLVED", label: "Unresolved IDs" },
  { id: "ACTIVE_DIALOG", label: "Active" },
  { id: "ARCHIVED_DIALOG", label: "Archived" },
  { id: "IMPORTED_CONTACT", label: "Imported" },
];

export function UsersScreen({
  users,
  accounts,
  onSelectUser,
  onGoToScan,
  onLoadSample,
}: Props) {
  const [query, setQuery] = useState("");
  const [statusFilter, setStatusFilter] = useState("ALL");
  const [accountFilter, setAccountFilter] = useState("ALL");

  const filtered = useMemo(
    () => filterUsers(users, query, statusFilter, accountFilter),
    [users, query, statusFilter, accountFilter]
  );

  const stats = useMemo(() => {
    const resolved = users.filter((u) => u.status === "DELETED_CHAT_RESOLVED").length;
    const unresolved = users.filter((u) => u.status === "DELETED_CHAT_UNRESOLVED").length;
    return { total: users.length, resolved, unresolved };
  }, [users]);

  const statusBadgeStyle = (status: RecoveredUser["status"]) => {
    if (status === "DELETED_CHAT_RESOLVED" || status === "CAPTURED_NOTIFICATION") {
      return { bg: COLORS.recoveredSoft, fg: COLORS.recovered, label: status === "CAPTURED_NOTIFICATION" ? "Notification" : "Deleted resolved" };
    }
    if (status === "DELETED_CHAT_UNRESOLVED") {
      return { bg: COLORS.cautionSoft, fg: COLORS.caution, label: "Unresolved ID" };
    }
    return { bg: COLORS.neutralSoft, fg: COLORS.neutralBadge, label: status.replace("_DIALOG", "").toLowerCase() };
  };

  if (users.length === 0) {
    return (
      <View style={styles.emptyWrap}>
        <Text style={styles.emptyTitle}>No recovered users yet</Text>
        <Text style={styles.emptyBody}>
          Sign in with your Telegram account, run an on-device Android scan, or import a ChatRestore / Telegram Export JSON file.
        </Text>
        <Pressable style={styles.primaryBtn} onPress={onGoToScan}>
          <Text style={styles.primaryBtnText}>Start scan or import</Text>
        </Pressable>
        <Pressable style={styles.ghostBtn} onPress={onLoadSample}>
          <Text style={styles.ghostBtnText}>Load sample dataset</Text>
        </Pressable>
      </View>
    );
  }

  return (
    <View style={styles.root}>
      <View style={styles.summaryBar}>
        <View style={styles.statCell}>
          <Text style={styles.statNum}>{stats.total}</Text>
          <Text style={styles.statLabel}>Total</Text>
        </View>
        <View style={styles.statDivider} />
        <View style={styles.statCell}>
          <Text style={[styles.statNum, { color: COLORS.recovered }]}>{stats.resolved}</Text>
          <Text style={styles.statLabel}>Deleted resolved</Text>
        </View>
        <View style={styles.statDivider} />
        <View style={styles.statCell}>
          <Text style={[styles.statNum, { color: COLORS.caution }]}>{stats.unresolved}</Text>
          <Text style={styles.statLabel}>Unresolved IDs</Text>
        </View>
      </View>

      <View style={styles.searchWrap}>
        <TextInput
          style={styles.searchInput}
          placeholder="Search name, @username, phone, or User ID"
          placeholderTextColor={COLORS.inkMuted}
          value={query}
          onChangeText={setQuery}
          autoCapitalize="none"
          autoCorrect={false}
          clearButtonMode="while-editing"
        />
      </View>

      <View>
        <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={styles.chipsRow}>
          {FILTERS.map((f) => {
            const active = statusFilter === f.id;
            return (
              <Pressable
                key={f.id}
                onPress={() => setStatusFilter(f.id)}
                style={[styles.chip, active && styles.chipActive]}
              >
                <Text style={[styles.chipText, active && styles.chipTextActive]}>{f.label}</Text>
              </Pressable>
            );
          })}
        </ScrollView>
      </View>

      {accounts.length > 1 ? (
        <View>
          <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={styles.chipsRow}>
            {["ALL", ...accounts].map((acc) => {
              const active = accountFilter === acc;
              return (
                <Pressable
                  key={acc}
                  onPress={() => setAccountFilter(acc)}
                  style={[styles.chipSmall, active && styles.chipActive]}
                >
                  <Text style={[styles.chipText, active && styles.chipTextActive]}>
                    {acc === "ALL" ? "All accounts" : acc}
                  </Text>
                </Pressable>
              );
            })}
          </ScrollView>
        </View>
      ) : null}

      <FlatList
        data={filtered}
        keyExtractor={(item) => item.id}
        contentContainerStyle={styles.listContent}
        renderItem={({ item }) => {
          const badge = statusBadgeStyle(item.status);
          const title = item.name || (item.username ? `@${item.username}` : `Dialog ${item.dialogId}`);
          return (
            <Pressable style={styles.rowCard} onPress={() => onSelectUser(item)}>
              <View style={styles.rowTop}>
                <Text style={styles.rowName} numberOfLines={1}>
                  {title}
                </Text>
                <View style={[styles.badge, { backgroundColor: badge.bg }]}>
                  <Text style={[styles.badgeText, { color: badge.fg }]}>{badge.label}</Text>
                </View>
              </View>
              <View style={styles.rowMeta}>
                {item.username ? <Text style={styles.rowHandle}>@{item.username}</Text> : null}
                {item.phone ? <Text style={styles.rowMono}>{item.phone}</Text> : null}
                <Text style={styles.rowMono}>ID {item.dialogId}</Text>
              </View>
              <View style={styles.rowBottom}>
                <Text style={styles.rowSource} numberOfLines={1}>
                  Source: {item.source || "unknown"}
                </Text>
                {item.accountLabel ? <Text style={styles.rowAccount}>{item.accountLabel}</Text> : null}
              </View>
            </Pressable>
          );
        }}
        ListEmptyComponent={
          <Text style={styles.noMatch}>No users match "{query}" with the selected filter.</Text>
        }
      />
    </View>
  );
}

const styles = StyleSheet.create({
  root: { flex: 1, backgroundColor: COLORS.bg },
  summaryBar: {
    flexDirection: "row",
    backgroundColor: COLORS.surface,
    borderBottomWidth: 1,
    borderBottomColor: COLORS.border,
    paddingVertical: 12,
  },
  statCell: { flex: 1, alignItems: "center" },
  statNum: {
    fontSize: 20,
    fontWeight: "700",
    color: COLORS.ink,
    fontVariant: ["tabular-nums"],
  },
  statLabel: { fontSize: 12, color: COLORS.inkMuted, marginTop: 2 },
  statDivider: { width: 1, backgroundColor: COLORS.border },
  searchWrap: { paddingHorizontal: 14, paddingTop: 12, paddingBottom: 8 },
  searchInput: {
    backgroundColor: COLORS.surface,
    borderWidth: 1,
    borderColor: COLORS.border,
    borderRadius: 10,
    paddingHorizontal: 14,
    paddingVertical: 10,
    fontSize: 15,
    color: COLORS.ink,
  },
  chipsRow: { paddingHorizontal: 14, paddingBottom: 8, gap: 8 },
  chip: {
    backgroundColor: COLORS.surface,
    borderWidth: 1,
    borderColor: COLORS.border,
    borderRadius: 16,
    paddingHorizontal: 12,
    paddingVertical: 6,
  },
  chipSmall: {
    backgroundColor: COLORS.surface,
    borderWidth: 1,
    borderColor: COLORS.border,
    borderRadius: 14,
    paddingHorizontal: 10,
    paddingVertical: 4,
  },
  chipActive: { backgroundColor: COLORS.accent, borderColor: COLORS.accent },
  chipText: { fontSize: 13, fontWeight: "600", color: COLORS.inkMuted },
  chipTextActive: { color: "#FFFFFF" },
  listContent: { padding: 14, gap: 10 },
  rowCard: {
    backgroundColor: COLORS.surface,
    borderWidth: 1,
    borderColor: COLORS.border,
    borderRadius: 10,
    padding: 13,
  },
  rowTop: { flexDirection: "row", justifyContent: "space-between", alignItems: "center", gap: 8 },
  rowName: { fontSize: 16, fontWeight: "700", color: COLORS.ink, flex: 1 },
  badge: { paddingHorizontal: 8, paddingVertical: 3, borderRadius: 6 },
  badgeText: { fontSize: 11, fontWeight: "600" },
  rowMeta: { flexDirection: "row", flexWrap: "wrap", gap: 10, marginTop: 5 },
  rowHandle: { fontSize: 13, color: COLORS.accent, fontWeight: "600" },
  rowMono: { fontSize: 12, color: COLORS.inkMuted, fontFamily: MONO_FONT, fontVariant: ["tabular-nums"] },
  rowBottom: { flexDirection: "row", justifyContent: "space-between", marginTop: 6, gap: 8 },
  rowSource: { fontSize: 12, color: COLORS.inkMuted, flex: 1 },
  rowAccount: { fontSize: 12, color: COLORS.ink, fontWeight: "500" },
  noMatch: { textAlign: "center", color: COLORS.inkMuted, marginTop: 32, fontSize: 14 },
  emptyWrap: { flex: 1, justifyContent: "center", padding: 28, alignItems: "center" },
  emptyTitle: { fontSize: 20, fontWeight: "700", color: COLORS.ink, marginBottom: 8 },
  emptyBody: { fontSize: 14, color: COLORS.inkMuted, textAlign: "center", lineHeight: 20, marginBottom: 20 },
  primaryBtn: {
    backgroundColor: COLORS.accent,
    paddingHorizontal: 22,
    paddingVertical: 12,
    borderRadius: 10,
    width: "100%",
    alignItems: "center",
    marginBottom: 10,
  },
  primaryBtnText: { color: "#FFFFFF", fontSize: 15, fontWeight: "600" },
  ghostBtn: {
    backgroundColor: COLORS.surface,
    borderWidth: 1,
    borderColor: COLORS.border,
    paddingHorizontal: 22,
    paddingVertical: 11,
    borderRadius: 10,
    width: "100%",
    alignItems: "center",
  },
  ghostBtnText: { color: COLORS.ink, fontSize: 14, fontWeight: "600" },
});
