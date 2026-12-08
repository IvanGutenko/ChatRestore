import {
  createSampleDataset,
  filterUsers,
  mergeUsers,
  parseImportedJson,
} from "../src/services/importers";
import { buildContactsCsv } from "../src/services/exporter";

describe("ChatRestore mobile importers & filters", () => {
  it("parses mtproto_sync.json and preserves resolved peers + orphan media", () => {
    const raw = JSON.stringify({
      self_user: { id: 100, username: "alice_owner" },
      resolved_peers: [
        {
          dialog_id: 5012345678,
          status: "DELETED_CHAT_RESOLVED",
          entity_type: "user",
          name: "Elena K.",
          username: "elena_design",
          phone: "+15550148821",
          resolution_source: "contacts",
          deep_link: "https://t.me/elena_design",
        },
      ],
      orphan_media: [
        {
          name: "2_5393356975239103305.ogg",
          bucket: "Telegram Audio",
          size: 88224,
          mtime_iso: "2025-09-29T16:35:42",
          magic_type: "OGG audio",
          status: "ORPHAN_CANDIDATE",
        },
      ],
    });
    const parsed = parseImportedJson(raw);
    expect(parsed.format).toBe("mtproto_sync");
    expect(parsed.users).toHaveLength(1);
    expect(parsed.users[0].username).toBe("elena_design");
    expect(parsed.media).toHaveLength(1);
  });

  it("parses adb_scan.json, ios_scan.json, and official Telegram result.json", () => {
    const adb = parseImportedJson(
      JSON.stringify({
        device: { model: "Pixel" },
        account_ids: ["111"],
        slots: [{ slot_index: 0, display_name: "Personal" }],
        dialogs: [{ dialog_id: 7711223344, kind: "user_or_bot", slot_hints: ["slot_0"], in_latest_pool: true }],
        artifacts: [],
        diagnostics: [{ source: "usagestats", status: "available", details: "ok" }],
      })
    );
    expect(adb.format).toBe("adb_scan");
    expect(adb.users[0].accountLabel).toBe("Personal");

    const ios = parseImportedJson(
      JSON.stringify({
        account_ids: ["222"],
        telegram_domains: ["AppDomainGroup-group.ph.telegra.Telegraph"],
        recovered_usernames: ["@ios_user_1"],
        call_history_telegram: [{ ZADDRESS: "@ios_caller", ZNAME: "Caller" }],
        media_artifacts: [],
        diagnostics: [],
      })
    );
    expect(ios.format).toBe("ios_scan");
    expect(ios.users.length).toBe(2);

    const tgExp = parseImportedJson(
      JSON.stringify({
        personal_information: { user_id: 1, username: "me_user" },
        contacts: { list: [{ first_name: "Bob", phone_number: "+15550001111", user_id: 901 }] },
        chats: { list: [{ id: 902, type: "personal_chat", name: "Carol", messages: [{ date: "2025-09-10T10:00:00" }] }] },
      })
    );
    expect(tgExp.format).toBe("telegram_export");
    expect(tgExp.users).toHaveLength(2);
  });

  it("merges users, upgrades unresolved IDs, and tracks previous names", () => {
    const adbBundle = parseImportedJson(
      JSON.stringify({
        device: { model: "Pixel" },
        dialogs: [{ dialog_id: 5012345678, kind: "user_or_bot", in_latest_pool: true }],
        artifacts: [],
      })
    );
    const mtBundle = parseImportedJson(
      JSON.stringify({
        self_user: { id: 1, username: "owner" },
        resolved_peers: [
          {
            dialog_id: 5012345678,
            status: "DELETED_CHAT_RESOLVED",
            entity_type: "user",
            name: "Elena K.",
            username: "elena_design",
            resolution_source: "contacts",
          },
        ],
      })
    );
    const merged = mergeUsers(adbBundle.users, mtBundle.users);
    expect(merged).toHaveLength(1);
    expect(merged[0].status).toBe("DELETED_CHAT_RESOLVED");
    expect(merged[0].name).toBe("Elena K.");

    const renamed = mergeUsers(merged, [{ ...merged[0], name: "Elena New" }]);
    expect(renamed[0].name).toBe("Elena New");
    expect(renamed[0].previousNames).toContain("Elena K.");
  });

  it("filters users by name, @username, phone, ID, and builds CSV", () => {
    const sample = createSampleDataset();
    expect(filterUsers(sample.users, "@elena_design", "ALL")).toHaveLength(1);
    expect(filterUsers(sample.users, "7711223344", "ALL")).toHaveLength(1);
    expect(filterUsers(sample.users, "+15550193304", "ALL")).toHaveLength(1);
    expect(filterUsers(sample.users, "Lena Design", "ALL")).toHaveLength(1);
    expect(filterUsers(sample.users, "", "DELETED_CHAT_RESOLVED")).toHaveLength(3);

    const csv = buildContactsCsv(sample.users);
    expect(csv).toContain("@elena_design");
    expect(csv).toContain("5012345678");
  });
});
