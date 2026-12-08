export type UserStatus =
  | "DELETED_CHAT_RESOLVED"
  | "DELETED_CHAT_UNRESOLVED"
  | "ACTIVE_DIALOG"
  | "ARCHIVED_DIALOG"
  | "CAPTURED_NOTIFICATION"
  | "IMPORTED_CONTACT";

export type ConfidenceLevel = "high" | "medium" | "low";

export interface RecoveredUser {
  id: string;
  dialogId: number;
  status: UserStatus;
  entityType: string;
  name: string;
  previousNames: string[];
  username: string;
  phone: string;
  bio: string;
  accountLabel: string;
  source: string;
  confidence: ConfidenceLevel;
  deepLink: string;
  firstSeen: string;
  lastSeen: string;
  relatedMediaCount: number;
  notes: string;
}

export interface MediaCandidate {
  id: string;
  name: string;
  bucket: string;
  size: number;
  mtimeIso: string;
  magicType: string;
  status: string;
}

export interface DiagnosticItem {
  source: string;
  status: "available" | "restricted" | "disabled" | "empty";
  details: string;
}

export interface WorkspaceState {
  updatedAt: string;
  users: RecoveredUser[];
  media: MediaCandidate[];
  diagnostics: DiagnosticItem[];
  accounts: string[];
}

export interface MtprotoCredentials {
  apiId: string;
  apiHash: string;
  phone: string;
  sessionString: string;
}
