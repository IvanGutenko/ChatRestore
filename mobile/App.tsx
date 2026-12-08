import "./src/polyfills";

import { StatusBar } from "expo-status-bar";
import React, { useEffect, useState } from "react";
import { Pressable, StyleSheet, Text, View } from "react-native";
import { SafeAreaProvider, SafeAreaView } from "react-native-safe-area-context";

import { UserDetailModal } from "./src/components/UserDetailModal";
import { DiagnosticsScreen } from "./src/screens/DiagnosticsScreen";
import { ScanScreen } from "./src/screens/ScanScreen";
import { UsersScreen } from "./src/screens/UsersScreen";
import {
  createSampleDataset,
  mergeUsers,
  ParsedImportBundle,
} from "./src/services/importers";
import {
  clearWorkspace,
  EMPTY_WORKSPACE,
  loadWorkspace,
  saveWorkspace,
} from "./src/storage/localStore";
import { COLORS } from "./src/theme";
import { RecoveredUser, WorkspaceState } from "./src/types";

type TabId = "users" | "scan" | "diagnostics";

export default function App() {
  const [tab, setTab] = useState<TabId>("users");
  const [workspace, setWorkspace] = useState<WorkspaceState>(EMPTY_WORKSPACE);
  const [selectedUser, setSelectedUser] = useState<RecoveredUser | null>(null);

  useEffect(() => {
    loadWorkspace().then(setWorkspace);
  }, []);

  const applyBundle = (bundle: ParsedImportBundle) => {
    setWorkspace((prev) => {
      const mergedUsers = mergeUsers(prev.users, bundle.users);
      const mergedMedia =
        bundle.media.length > 0 ? bundle.media : prev.media;
      const diagBySrc = new Map(prev.diagnostics.map((d) => [d.source, d]));
      for (const d of bundle.diagnostics) {
        diagBySrc.set(d.source, d);
      }
      const accounts = Array.from(new Set([...prev.accounts, ...bundle.accounts].filter(Boolean)));
      const next: WorkspaceState = {
        updatedAt: new Date().toISOString().slice(0, 19).replace("T", " "),
        users: mergedUsers,
        media: mergedMedia,
        diagnostics: Array.from(diagBySrc.values()),
        accounts,
      };
      saveWorkspace(next);
      return next;
    });
  };

  const handleClearAll = async () => {
    await clearWorkspace();
    setWorkspace(EMPTY_WORKSPACE);
  };

  return (
    <SafeAreaProvider>
      <SafeAreaView style={styles.root} edges={["top", "bottom"]}>
        <StatusBar style="dark" />
        <View style={styles.topBar}>
          <Text style={styles.brand}>ChatRestore</Text>
          <Text style={styles.subtitle}>Found users &amp; forensics</Text>
        </View>

        <View style={styles.body}>
          {tab === "users" ? (
            <UsersScreen
              users={workspace.users}
              accounts={workspace.accounts}
              onSelectUser={setSelectedUser}
              onGoToScan={() => setTab("scan")}
              onLoadSample={() => applyBundle(createSampleDataset())}
            />
          ) : tab === "scan" ? (
            <ScanScreen
              existingUsers={workspace.users}
              onApplyBundle={applyBundle}
              onScanCompleteNavigateUsers={() => setTab("users")}
            />
          ) : (
            <DiagnosticsScreen
              users={workspace.users}
              media={workspace.media}
              diagnostics={workspace.diagnostics}
              updatedAt={workspace.updatedAt}
              onClearAll={handleClearAll}
            />
          )}
        </View>

        <View style={styles.tabBar}>
          <TabButton
            label={`Users (${workspace.users.length})`}
            active={tab === "users"}
            onPress={() => setTab("users")}
          />
          <TabButton
            label="Scan & import"
            active={tab === "scan"}
            onPress={() => setTab("scan")}
          />
          <TabButton
            label="Diagnostics"
            active={tab === "diagnostics"}
            onPress={() => setTab("diagnostics")}
          />
        </View>

        <UserDetailModal user={selectedUser} onClose={() => setSelectedUser(null)} />
      </SafeAreaView>
    </SafeAreaProvider>
  );
}

function TabButton({
  label,
  active,
  onPress,
}: {
  label: string;
  active: boolean;
  onPress: () => void;
}) {
  return (
    <Pressable style={styles.tabItem} onPress={onPress}>
      <Text style={[styles.tabLabel, active && styles.tabLabelActive]}>{label}</Text>
      {active ? <View style={styles.tabIndicator} /> : null}
    </Pressable>
  );
}

const styles = StyleSheet.create({
  root: { flex: 1, backgroundColor: COLORS.surface },
  topBar: {
    flexDirection: "row",
    alignItems: "baseline",
    justifyContent: "space-between",
    paddingHorizontal: 16,
    paddingVertical: 12,
    backgroundColor: COLORS.surface,
    borderBottomWidth: 1,
    borderBottomColor: COLORS.border,
  },
  brand: { fontSize: 19, fontWeight: "800", color: COLORS.ink },
  subtitle: { fontSize: 13, color: COLORS.inkMuted, fontWeight: "500" },
  body: { flex: 1, backgroundColor: COLORS.bg },
  tabBar: {
    flexDirection: "row",
    backgroundColor: COLORS.surface,
    borderTopWidth: 1,
    borderTopColor: COLORS.border,
  },
  tabItem: {
    flex: 1,
    alignItems: "center",
    paddingVertical: 12,
    position: "relative",
  },
  tabLabel: { fontSize: 13.5, fontWeight: "600", color: COLORS.inkMuted },
  tabLabelActive: { color: COLORS.accent },
  tabIndicator: {
    position: "absolute",
    top: 0,
    left: "25%",
    right: "25%",
    height: 2.5,
    backgroundColor: COLORS.accent,
    borderRadius: 2,
  },
});
