import * as DocumentPicker from "expo-document-picker";
import * as FileSystem from "expo-file-system";
import React, { useEffect, useState } from "react";
import {
  ActivityIndicator,
  Platform,
  Pressable,
  ScrollView,
  StyleSheet,
  Text,
  TextInput,
  View,
} from "react-native";

import {
  getPlatformCapabilities,
  openNotificationListenerPermission,
  openUsageStatsPermission,
  scanOnDeviceAndroid,
} from "../services/androidForensics";
import {
  createSampleDataset,
  parseImportedJson,
  ParsedImportBundle,
} from "../services/importers";
import {
  completeLogin,
  runDirectMtprotoScan,
  sendLoginCode,
} from "../services/mtprotoService";
import {
  clearCredentials,
  loadCredentials,
  saveCredentials,
} from "../storage/localStore";
import { COLORS, MONO_FONT } from "../theme";
import { DiagnosticItem, MtprotoCredentials, RecoveredUser } from "../types";

interface Props {
  existingUsers: RecoveredUser[];
  onApplyBundle: (bundle: ParsedImportBundle) => void;
  onScanCompleteNavigateUsers: () => void;
}

export function ScanScreen({
  existingUsers,
  onApplyBundle,
  onScanCompleteNavigateUsers,
}: Props) {
  const [creds, setCreds] = useState<MtprotoCredentials>({
    apiId: "",
    apiHash: "",
    phone: "",
    sessionString: "",
  });
  const [authStep, setAuthStep] = useState<"idle" | "code_sent" | "needs_2fa">("idle");
  const [code, setCode] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [logs, setLogs] = useState<string[]>([]);
  const [errorMsg, setErrorMsg] = useState("");

  const [androidCaps, setAndroidCaps] = useState({
    isAndroidNative: false,
    hasUsageStats: false,
    hasNotificationListener: false,
  });

  useEffect(() => {
    loadCredentials().then(setCreds);
    getPlatformCapabilities().then(setAndroidCaps);
  }, []);

  const appendLog = (line: string) => {
    setLogs((prev) => [...prev.slice(-14), line]);
  };

  const handleSendCode = async () => {
    setErrorMsg("");
    setBusy(true);
    try {
      await sendLoginCode(creds.apiId, creds.apiHash, creds.phone);
      await saveCredentials(creds);
      setAuthStep("code_sent");
      appendLog("Verification code requested from Telegram.");
    } catch (err: unknown) {
      setErrorMsg(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  const handleVerifyCode = async () => {
    setErrorMsg("");
    setBusy(true);
    try {
      const sessionString = await completeLogin(code, password);
      const nextCreds = { ...creds, sessionString };
      setCreds(nextCreds);
      await saveCredentials(nextCreds);
      setAuthStep("idle");
      setCode("");
      setPassword("");
      appendLog("Telegram session saved securely on device.");
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : String(err);
      if (msg === "2FA_REQUIRED") {
        setAuthStep("needs_2fa");
        setErrorMsg("Two-step verification enabled. Enter your Telegram cloud password.");
      } else {
        setErrorMsg(msg);
      }
    } finally {
      setBusy(false);
    }
  };

  const handleMtprotoScan = async () => {
    setErrorMsg("");
    setBusy(true);
    setLogs([]);
    try {
      const out = await runDirectMtprotoScan(
        creds.apiId,
        creds.apiHash,
        creds.sessionString,
        existingUsers,
        appendLog
      );
      onApplyBundle({
        format: "mtproto_sync",
        users: out.users,
        media: [],
        diagnostics: out.diagnostics,
        accounts: [out.accountLabel],
      });
      onScanCompleteNavigateUsers();
    } catch (err: unknown) {
      setErrorMsg(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  const handleSignOut = async () => {
    await clearCredentials();
    setCreds({ apiId: "", apiHash: "", phone: "", sessionString: "" });
    setAuthStep("idle");
    appendLog("Cleared Telegram session from SecureStore.");
  };

  const handleAndroidScan = async () => {
    setErrorMsg("");
    setBusy(true);
    try {
      const res = await scanOnDeviceAndroid();
      onApplyBundle({
        format: "adb_scan",
        users: res.users,
        media: [],
        diagnostics: res.diagnostics,
        accounts: [],
      });
      await getPlatformCapabilities().then(setAndroidCaps);
      appendLog(`Android scan added ${res.users.length} device records.`);
      if (res.users.length > 0) {
        onScanCompleteNavigateUsers();
      }
    } catch (err: unknown) {
      setErrorMsg(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  const handleImportJson = async () => {
    setErrorMsg("");
    try {
      const res = await DocumentPicker.getDocumentAsync({
        type: ["application/json", "text/plain", "*/*"],
        copyToCacheDirectory: true,
      });
      if (res.canceled || !res.assets?.length) return;
      const fileUri = res.assets[0].uri;
      const content = await FileSystem.readAsStringAsync(fileUri, {
        encoding: FileSystem.EncodingType.UTF8,
      });
      const bundle = parseImportedJson(content);
      onApplyBundle(bundle);
      appendLog(`Imported ${bundle.users.length} users (${bundle.format}).`);
      onScanCompleteNavigateUsers();
    } catch (err: unknown) {
      setErrorMsg(err instanceof Error ? err.message : String(err));
    }
  };

  const handleLoadSample = () => {
    const sample = createSampleDataset();
    onApplyBundle(sample);
    onScanCompleteNavigateUsers();
  };

  return (
    <ScrollView style={styles.root} contentContainerStyle={styles.content}>
      {/* 1. Direct Telegram MTProto Scan */}
      <View style={styles.card}>
        <Text style={styles.cardTitle}>Direct Telegram account scan</Text>
        <Text style={styles.cardDesc}>
          Connects directly to Telegram servers over TLS. Resolves deleted contacts from your address book, blocklist, and call logs. Credentials stay in device SecureStore.
        </Text>

        {creds.sessionString ? (
          <View style={styles.sessionBox}>
            <Text style={styles.sessionOk}>Session active for {creds.phone || "Telegram account"}</Text>
            <Pressable style={styles.primaryBtn} onPress={handleMtprotoScan} disabled={busy}>
              {busy ? (
                <ActivityIndicator color="#FFFFFF" />
              ) : (
                <Text style={styles.primaryBtnText}>Scan Telegram account</Text>
              )}
            </Pressable>
            <Pressable style={styles.textBtn} onPress={handleSignOut} disabled={busy}>
              <Text style={styles.textBtnLabel}>Sign out and remove session</Text>
            </Pressable>
          </View>
        ) : (
          <View style={styles.form}>
            <TextInput
              style={styles.input}
              placeholder="API ID (from my.telegram.org/apps)"
              placeholderTextColor={COLORS.inkMuted}
              keyboardType="number-pad"
              value={creds.apiId}
              onChangeText={(v) => setCreds((c) => ({ ...c, apiId: v }))}
            />
            <TextInput
              style={styles.input}
              placeholder="API Hash"
              placeholderTextColor={COLORS.inkMuted}
              autoCapitalize="none"
              autoCorrect={false}
              value={creds.apiHash}
              onChangeText={(v) => setCreds((c) => ({ ...c, apiHash: v }))}
            />
            <TextInput
              style={styles.input}
              placeholder="Phone number (e.g. +15550100000)"
              placeholderTextColor={COLORS.inkMuted}
              keyboardType="phone-pad"
              value={creds.phone}
              onChangeText={(v) => setCreds((c) => ({ ...c, phone: v }))}
            />

            {authStep === "idle" ? (
              <Pressable style={styles.primaryBtn} onPress={handleSendCode} disabled={busy}>
                {busy ? (
                  <ActivityIndicator color="#FFFFFF" />
                ) : (
                  <Text style={styles.primaryBtnText}>Send login code</Text>
                )}
              </Pressable>
            ) : (
              <>
                <TextInput
                  style={styles.input}
                  placeholder="Login code from Telegram"
                  placeholderTextColor={COLORS.inkMuted}
                  keyboardType="number-pad"
                  value={code}
                  onChangeText={setCode}
                />
                {authStep === "needs_2fa" ? (
                  <TextInput
                    style={styles.input}
                    placeholder="2FA cloud password"
                    placeholderTextColor={COLORS.inkMuted}
                    secureTextEntry
                    value={password}
                    onChangeText={setPassword}
                  />
                ) : null}
                <Pressable style={styles.primaryBtn} onPress={handleVerifyCode} disabled={busy}>
                  {busy ? (
                    <ActivityIndicator color="#FFFFFF" />
                  ) : (
                    <Text style={styles.primaryBtnText}>Verify and save session</Text>
                  )}
                </Pressable>
              </>
            )}
          </View>
        )}
      </View>

      {/* 2. On-Device Platform Scan */}
      <View style={styles.card}>
        <Text style={styles.cardTitle}>
          {Platform.OS === "android" ? "On-device Android forensics" : "iOS sandbox capabilities"}
        </Text>
        {Platform.OS === "android" ? (
          <>
            <Text style={styles.cardDesc}>
              Extracts Telegram dialog shortcuts from Android UsageStats and preserves incoming notifications locally so they survive "Delete for both".
            </Text>
            <View style={styles.permRow}>
              <Pressable style={styles.secondaryBtn} onPress={openUsageStatsPermission}>
                <Text style={styles.secondaryBtnText}>
                  {androidCaps.hasUsageStats ? "Usage access: Granted" : "Grant Usage Access"}
                </Text>
              </Pressable>
              <Pressable style={styles.secondaryBtn} onPress={openNotificationListenerPermission}>
                <Text style={styles.secondaryBtnText}>
                  {androidCaps.hasNotificationListener ? "Notifications: Active" : "Enable Notif Capture"}
                </Text>
              </Pressable>
            </View>
            <Pressable style={styles.primaryBtn} onPress={handleAndroidScan} disabled={busy}>
              <Text style={styles.primaryBtnText}>Scan Android device</Text>
            </Pressable>
          </>
        ) : (
          <Text style={styles.cardDesc}>
            iOS isolates Telegram's internal database from third-party apps. Use Direct Telegram scan above or import an unencrypted iTunes/Finder backup scan (`ios_scan.json`).
          </Text>
        )}
      </View>

      {/* 3. Import Scan or Telegram Export */}
      <View style={styles.card}>
        <Text style={styles.cardTitle}>Import scan or Telegram export</Text>
        <Text style={styles.cardDesc}>
          Supports ChatRestore desktop scans (mtproto_sync.json, adb_scan.json, ios_scan.json) and official Telegram Export (result.json).
        </Text>
        <Pressable style={styles.secondaryBtnFull} onPress={handleImportJson}>
          <Text style={styles.secondaryBtnText}>Import JSON file</Text>
        </Pressable>
        <Pressable style={styles.textBtn} onPress={handleLoadSample}>
          <Text style={styles.textBtnLabel}>Load sample dataset</Text>
        </Pressable>
      </View>

      {errorMsg ? (
        <View style={styles.errorBox}>
          <Text style={styles.errorText}>{errorMsg}</Text>
        </View>
      ) : null}

      {logs.length > 0 ? (
        <View style={styles.logBox}>
          <Text style={styles.logTitle}>Activity log</Text>
          {logs.map((l, i) => (
            <Text key={i} style={styles.logLine}>
              {l}
            </Text>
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
  cardDesc: { fontSize: 13.5, color: COLORS.inkMuted, lineHeight: 19 },
  form: { gap: 10, marginTop: 4 },
  sessionBox: { gap: 10, marginTop: 4 },
  sessionOk: { fontSize: 13.5, color: COLORS.recovered, fontWeight: "600" },
  input: {
    backgroundColor: COLORS.bg,
    borderWidth: 1,
    borderColor: COLORS.border,
    borderRadius: 8,
    paddingHorizontal: 12,
    paddingVertical: 10,
    fontSize: 14,
    color: COLORS.ink,
  },
  primaryBtn: {
    backgroundColor: COLORS.accent,
    borderRadius: 9,
    paddingVertical: 12,
    alignItems: "center",
  },
  primaryBtnText: { color: "#FFFFFF", fontSize: 15, fontWeight: "600" },
  permRow: { flexDirection: "row", gap: 8 },
  secondaryBtn: {
    flex: 1,
    backgroundColor: COLORS.bg,
    borderWidth: 1,
    borderColor: COLORS.border,
    borderRadius: 8,
    paddingVertical: 10,
    paddingHorizontal: 8,
    alignItems: "center",
  },
  secondaryBtnFull: {
    backgroundColor: COLORS.bg,
    borderWidth: 1,
    borderColor: COLORS.border,
    borderRadius: 9,
    paddingVertical: 12,
    alignItems: "center",
  },
  secondaryBtnText: { color: COLORS.ink, fontSize: 13, fontWeight: "600", textAlign: "center" },
  textBtn: { alignItems: "center", paddingVertical: 6 },
  textBtnLabel: { color: COLORS.accent, fontSize: 13.5, fontWeight: "600" },
  errorBox: {
    backgroundColor: COLORS.dangerSoft,
    borderRadius: 10,
    padding: 12,
  },
  errorText: { color: COLORS.danger, fontSize: 13.5, fontWeight: "500" },
  logBox: {
    backgroundColor: COLORS.surface,
    borderWidth: 1,
    borderColor: COLORS.border,
    borderRadius: 10,
    padding: 12,
    gap: 4,
  },
  logTitle: { fontSize: 13, fontWeight: "700", color: COLORS.ink, marginBottom: 2 },
  logLine: { fontSize: 12, color: COLORS.inkMuted, fontFamily: MONO_FONT },
});
