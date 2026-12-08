import AsyncStorage from "@react-native-async-storage/async-storage";
import * as SecureStore from "expo-secure-store";
import { Platform } from "react-native";

import { MtprotoCredentials, WorkspaceState } from "../types";

const WORKSPACE_KEY = "@chatrestore/workspace_v1";
const CREDS_KEY = "chatrestore_mtproto_creds_v1";

export const EMPTY_WORKSPACE: WorkspaceState = {
  updatedAt: "",
  users: [],
  media: [],
  diagnostics: [],
  accounts: [],
};

export async function loadWorkspace(): Promise<WorkspaceState> {
  try {
    const raw = await AsyncStorage.getItem(WORKSPACE_KEY);
    if (!raw) return EMPTY_WORKSPACE;
    const parsed = JSON.parse(raw) as Partial<WorkspaceState>;
    return {
      updatedAt: parsed.updatedAt || "",
      users: Array.isArray(parsed.users) ? parsed.users : [],
      media: Array.isArray(parsed.media) ? parsed.media : [],
      diagnostics: Array.isArray(parsed.diagnostics) ? parsed.diagnostics : [],
      accounts: Array.isArray(parsed.accounts) ? parsed.accounts : [],
    };
  } catch {
    return EMPTY_WORKSPACE;
  }
}

export async function saveWorkspace(state: WorkspaceState): Promise<void> {
  await AsyncStorage.setItem(WORKSPACE_KEY, JSON.stringify(state));
}

export async function clearWorkspace(): Promise<void> {
  await AsyncStorage.removeItem(WORKSPACE_KEY);
}

export async function loadCredentials(): Promise<MtprotoCredentials> {
  const empty: MtprotoCredentials = { apiId: "", apiHash: "", phone: "", sessionString: "" };
  try {
    const raw =
      Platform.OS === "web"
        ? await AsyncStorage.getItem(CREDS_KEY)
        : await SecureStore.getItemAsync(CREDS_KEY);
    if (!raw) return empty;
    const parsed = JSON.parse(raw) as Partial<MtprotoCredentials>;
    return {
      apiId: parsed.apiId || "",
      apiHash: parsed.apiHash || "",
      phone: parsed.phone || "",
      sessionString: parsed.sessionString || "",
    };
  } catch {
    return empty;
  }
}

export async function saveCredentials(creds: MtprotoCredentials): Promise<void> {
  const payload = JSON.stringify(creds);
  if (Platform.OS === "web") {
    await AsyncStorage.setItem(CREDS_KEY, payload);
  } else {
    await SecureStore.setItemAsync(CREDS_KEY, payload);
  }
}

export async function clearCredentials(): Promise<void> {
  if (Platform.OS === "web") {
    await AsyncStorage.removeItem(CREDS_KEY);
  } else {
    await SecureStore.deleteItemAsync(CREDS_KEY);
  }
}
