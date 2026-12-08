import { Platform } from "react-native";

export const COLORS = {
  bg: "#F6F7F9",
  surface: "#FFFFFF",
  surfaceAlt: "#EEF1F5",
  border: "#E2E6EC",
  ink: "#141923",
  inkMuted: "#5A6577",
  accent: "#1D6FE2",
  accentSoft: "#EAF2FD",
  recovered: "#15803D",
  recoveredSoft: "#DCFCE7",
  caution: "#B45309",
  cautionSoft: "#FEF3C7",
  neutralBadge: "#475569",
  neutralSoft: "#F1F5F9",
  danger: "#B91C1C",
  dangerSoft: "#FEE2E2",
};

export const MONO_FONT = Platform.select({
  ios: "Menlo",
  android: "monospace",
  default: "monospace",
});
