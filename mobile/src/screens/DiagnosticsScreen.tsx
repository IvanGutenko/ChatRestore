import React, { useState } from "react";
import { Pressable, ScrollView, StyleSheet, Text, View } from "react-native";

import { shareContactsCsv } from "../services/exporter";
import { COLORS, MONO_FONT } from "../theme";
import { DiagnosticItem, MediaCandidate, RecoveredUser } from "../types";

interface Props {
  users: RecoveredUser[];
  media: MediaCandidate[];
  diagnostics: DiagnosticItem[];
  updatedAt: string;
  onClearAll: () => void;
}

export function DiagnosticsScreen({
  users,
  media,
  diagnostics,
  updatedAt,
  onClearAll,
}: Props) {
  const [statusMsg, setStatusMsg] = useState("");

  const handleExport = async () => {
    setStatusMsg("");
    try {
      await shareContactsCsv(users);
    } catch (err: unknown) {
      setStatusMsg(err instanceof Error ? err.message : String(err));
    }
  };

  const badgeStyle = (st: DiagnosticItem["status"]) => {
    if (st === "available") return { bg: COLORS.recoveredSoft, fg: COLORS.recovered };
    if (st === "restricted" || st === "disabled") return { bg: COLORS.cautionSoft, fg: COLORS.caution };
    return { bg: COLORS.neutralSoft, fg: COLORS.neutralBadge };
  };

  return (
    <ScrollView style={styles.root} contentContainerStyle={styles.content}>
      <View style={styles.card}>
        <Text style={styles.cardTitle}>Export & local storage</Text>
        <Text style={styles.metaLine}>
          Last updated: {updatedAt || "Not scanned yet"}
        </Text>
        <Text style={styles.metaLine}>
          Users: {users.length}  •  Media candidates: {media.length}
        </Text>
        <Pressable
          style={[styles.primaryBtn, users.length === 0 && styles.disabledBtn]}
          disabled={users.length === 0}
          onPress={handleExport}
        >
          <Text style={styles.primaryBtnText}>Export contacts CSV</Text>
        </Pressable>
        <Pressable style={styles.dangerBtn} onPress={onClearAll}>
          <Text style={styles.dangerBtnText}>Clear local workspace</Text>
        </Pressable>
        {statusMsg ? <Text style={styles.statusText}>{statusMsg}</Text> : null}
      </View>

      <View style={styles.card}>
        <Text style={styles.cardTitle}>Recovery diagnostics</Text>
        {diagnostics.length === 0 ? (
          <Text style={styles.emptyText}>
            Run a scan or import a JSON report to view source availability.
          </Text>
        ) : (
          diagnostics.map((d, i) => {
            const b = badgeStyle(d.status);
            return (
              <View key={`${d.source}_${i}`} style={styles.diagRow}>
                <View style={styles.diagTop}>
                  <Text style={styles.diagSource}>{d.source}</Text>
                  <View style={[styles.badge, { backgroundColor: b.bg }]}>
                    <Text style={[styles.badgeText, { color: b.fg }]}>{d.status}</Text>
                  </View>
                </View>
                <Text style={styles.diagDetails}>{d.details}</Text>
              </View>
            );
          })
        )}
      </View>

      {media.length > 0 ? (
        <View style={styles.card}>
          <Text style={styles.cardTitle}>Orphan media & cache preview ({media.length})</Text>
          {media.slice(0, 25).map((m) => (
            <View key={m.id} style={styles.mediaRow}>
              <Text style={styles.mediaName} numberOfLines={1}>
                {m.name}
              </Text>
              <Text style={styles.mediaMeta}>
                {m.bucket} • {m.magicType} • {m.size} B
              </Text>
            </View>
          ))}
        </View>
      ) : null}
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  root: { flex: 1, backgroundColor: COLORS.bg },
  content: { padding: 14, gap: 14 },
  card: {
    backgroundColor: COLORS.surface,
    borderWidth: 1,
    borderColor: COLORS.border,
    borderRadius: 12,
    padding: 16,
    gap: 10,
  },
  cardTitle: { fontSize: 16, fontWeight: "700", color: COLORS.ink },
  metaLine: { fontSize: 13, color: COLORS.inkMuted, fontVariant: ["tabular-nums"] },
  primaryBtn: {
    backgroundColor: COLORS.accent,
    borderRadius: 9,
    paddingVertical: 12,
    alignItems: "center",
    marginTop: 4,
  },
  disabledBtn: { opacity: 0.45 },
  primaryBtnText: { color: "#FFFFFF", fontSize: 15, fontWeight: "600" },
  dangerBtn: {
    backgroundColor: COLORS.dangerSoft,
    borderRadius: 9,
    paddingVertical: 11,
    alignItems: "center",
  },
  dangerBtnText: { color: COLORS.danger, fontSize: 14, fontWeight: "600" },
  statusText: { fontSize: 13, color: COLORS.caution },
  emptyText: { fontSize: 13.5, color: COLORS.inkMuted },
  diagRow: {
    borderTopWidth: 1,
    borderTopColor: COLORS.border,
    paddingTop: 10,
    gap: 4,
  },
  diagTop: { flexDirection: "row", justifyContent: "space-between", alignItems: "center", gap: 8 },
  diagSource: { fontSize: 13.5, fontWeight: "600", color: COLORS.ink, flex: 1 },
  badge: { paddingHorizontal: 8, paddingVertical: 2, borderRadius: 5 },
  badgeText: { fontSize: 11, fontWeight: "600" },
  diagDetails: { fontSize: 13, color: COLORS.inkMuted, lineHeight: 18 },
  mediaRow: {
    borderTopWidth: 1,
    borderTopColor: COLORS.border,
    paddingTop: 8,
  },
  mediaName: { fontSize: 13, fontFamily: MONO_FONT, color: COLORS.ink },
  mediaMeta: { fontSize: 12, color: COLORS.inkMuted, marginTop: 2 },
});
