const fs = require("fs");
const path = require("path");
const {
  withAndroidManifest,
  withDangerousMod,
  withMainApplication,
} = require("expo/config-plugins");

const PACKAGE_NAME = "com.chatrestore.app";

const NOTIFICATION_LISTENER_KT = `package ${PACKAGE_NAME}.forensics

import android.app.Notification
import android.content.Context
import android.service.notification.NotificationListenerService
import android.service.notification.StatusBarNotification
import org.json.JSONArray
import org.json.JSONObject
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

class TelegramNotificationListener : NotificationListenerService() {
    companion object {
        private const val PREFS_NAME = "chatrestore_notif_store"
        private const val KEY_ITEMS = "items"
        private const val MAX_ITEMS = 500
        private val TELEGRAM_PACKAGES = setOf(
            "org.telegram.messenger",
            "org.telegram.messenger.web",
            "org.thunderdog.challegram"
        )

        fun getStored(context: Context): JSONArray {
            val prefs = context.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
            val raw = prefs.getString(KEY_ITEMS, "[]") ?: "[]"
            return try {
                JSONArray(raw)
            } catch (_: Exception) {
                JSONArray()
            }
        }

        fun clearStored(context: Context) {
            context.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
                .edit()
                .putString(KEY_ITEMS, "[]")
                .apply()
        }
    }

    override fun onNotificationPosted(sbn: StatusBarNotification?) {
        if (sbn == null || sbn.packageName !in TELEGRAM_PACKAGES) return
        val extras = sbn.notification?.extras ?: return
        val title = extras.getCharSequence(Notification.EXTRA_TITLE)?.toString()?.trim().orEmpty()
        val text = extras.getCharSequence(Notification.EXTRA_TEXT)?.toString()?.trim().orEmpty()
        if (title.isEmpty() && text.isEmpty()) return

        val shortcutId = if (android.os.Build.VERSION.SDK_INT >= android.os.Build.VERSION_CODES.O) {
            sbn.notification.shortcutId ?: ""
        } else {
            ""
        }
        val channelId = if (android.os.Build.VERSION.SDK_INT >= android.os.Build.VERSION_CODES.O) {
            sbn.notification.channelId ?: ""
        } else {
            ""
        }
        val fmt = SimpleDateFormat("yyyy-MM-dd HH:mm:ss", Locale.US)
        val ts = fmt.format(Date(sbn.postTime))

        val entry = JSONObject().apply {
            put("title", title)
            put("text", text)
            put("shortcutId", shortcutId)
            put("channelId", channelId)
            put("timestamp", ts)
        }

        val current = getStored(applicationContext)
        val next = JSONArray()
        next.put(entry)
        val limit = minOf(current.length(), MAX_ITEMS - 1)
        for (i in 0 until limit) {
            next.put(current.get(i))
        }
        applicationContext.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
            .edit()
            .putString(KEY_ITEMS, next.toString())
            .apply()
    }
}
`;

const FORENSICS_MODULE_KT = `package ${PACKAGE_NAME}.forensics

import android.app.AppOpsManager
import android.app.usage.UsageEvents
import android.app.usage.UsageStatsManager
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.os.Build
import android.os.Process
import android.provider.Settings
import com.facebook.react.bridge.Arguments
import com.facebook.react.bridge.Promise
import com.facebook.react.bridge.ReactApplicationContext
import com.facebook.react.bridge.ReactContextBaseJavaModule
import com.facebook.react.bridge.ReactMethod
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

class AndroidForensicsModule(private val reactContext: ReactApplicationContext) :
    ReactContextBaseJavaModule(reactContext) {

    override fun getName(): String = "AndroidForensics"

    @ReactMethod
    fun hasUsageStatsPermission(promise: Promise) {
        try {
            val appOps = reactContext.getSystemService(Context.APP_OPS_SERVICE) as AppOpsManager
            val mode = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
                appOps.unsafeCheckOpNoThrow(
                    AppOpsManager.OPSTR_GET_USAGE_STATS,
                    Process.myUid(),
                    reactContext.packageName
                )
            } else {
                @Suppress("DEPRECATION")
                appOps.checkOpNoThrow(
                    AppOpsManager.OPSTR_GET_USAGE_STATS,
                    Process.myUid(),
                    reactContext.packageName
                )
            }
            promise.resolve(mode == AppOpsManager.MODE_ALLOWED)
        } catch (e: Exception) {
            promise.resolve(false)
        }
    }

    @ReactMethod
    fun openUsageStatsSettings(promise: Promise) {
        try {
            val intent = Intent(Settings.ACTION_USAGE_ACCESS_SETTINGS).apply {
                addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            }
            reactContext.startActivity(intent)
            promise.resolve(null)
        } catch (e: Exception) {
            promise.reject("ERR_SETTINGS", e)
        }
    }

    @ReactMethod
    fun hasNotificationPermission(promise: Promise) {
        try {
            val flat = Settings.Secure.getString(
                reactContext.contentResolver,
                "enabled_notification_listeners"
            ).orEmpty()
            val expected = ComponentName(reactContext, TelegramNotificationListener::class.java).flattenToString()
            promise.resolve(flat.contains(expected) || flat.contains(reactContext.packageName))
        } catch (e: Exception) {
            promise.resolve(false)
        }
    }

    @ReactMethod
    fun openNotificationSettings(promise: Promise) {
        try {
            val intent = Intent(Settings.ACTION_NOTIFICATION_LISTENER_SETTINGS).apply {
                addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            }
            reactContext.startActivity(intent)
            promise.resolve(null)
        } catch (e: Exception) {
            promise.reject("ERR_SETTINGS", e)
        }
    }

    @ReactMethod
    fun scanTelegramUsageStats(promise: Promise) {
        try {
            val usm = reactContext.getSystemService(Context.USAGE_STATS_SERVICE) as UsageStatsManager
            val now = System.currentTimeMillis()
            val start = now - 1000L * 60 * 60 * 24 * 30 // last 30 days available via API
            val events = usm.queryEvents(start, now)
            val event = UsageEvents.Event()
            val fmt = SimpleDateFormat("yyyy-MM-dd HH:mm:ss", Locale.US)

            val dialogMap = mutableMapOf<Long, MutableMap<String, Any>>()
            val idPattern = Regex("^(?:n?did\\\\d*)_(-?\\\\d+)$")

            while (events.hasNextEvent()) {
                events.getNextEvent(event)
                if (event.packageName != "org.telegram.messenger" &&
                    event.packageName != "org.telegram.messenger.web"
                ) {
                    continue
                }
                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.N_MR1 &&
                    event.eventType == UsageEvents.Event.SHORTCUT_INVOCATION
                ) {
                    val scId = event.shortcutId ?: continue
                    val match = idPattern.find(scId) ?: continue
                    val did = match.groupValues[1].toLongOrNull() ?: continue
                    val tsStr = fmt.format(Date(event.timeStamp))
                    val existing = dialogMap[did]
                    if (existing == null) {
                        dialogMap[did] = mutableMapOf(
                            "dialogId" to did.toDouble(),
                            "firstSeen" to tsStr,
                            "lastSeen" to tsStr,
                            "eventCount" to 1,
                            "channelHint" to ""
                        )
                    } else {
                        existing["lastSeen"] = tsStr
                        existing["eventCount"] = (existing["eventCount"] as Int) + 1
                    }
                }
            }

            val arr = Arguments.createArray()
            for (item in dialogMap.values) {
                val map = Arguments.createMap().apply {
                    putDouble("dialogId", item["dialogId"] as Double)
                    putString("firstSeen", item["firstSeen"] as String)
                    putString("lastSeen", item["lastSeen"] as String)
                    putInt("eventCount", item["eventCount"] as Int)
                    putString("channelHint", item["channelHint"] as String)
                }
                arr.pushMap(map)
            }
            promise.resolve(arr)
        } catch (e: Exception) {
            promise.reject("ERR_USAGESTATS", e)
        }
    }

    @ReactMethod
    fun getCapturedNotifications(promise: Promise) {
        try {
            val stored = TelegramNotificationListener.getStored(reactContext)
            val arr = Arguments.createArray()
            for (i in 0 until stored.length()) {
                val obj = stored.getJSONObject(i)
                val map = Arguments.createMap().apply {
                    putString("title", obj.optString("title", ""))
                    putString("text", obj.optString("text", ""))
                    putString("shortcutId", obj.optString("shortcutId", ""))
                    putString("channelId", obj.optString("channelId", ""))
                    putString("timestamp", obj.optString("timestamp", ""))
                }
                arr.pushMap(map)
            }
            promise.resolve(arr)
        } catch (e: Exception) {
            promise.reject("ERR_NOTIFS", e)
        }
    }

    @ReactMethod
    fun clearCapturedNotifications(promise: Promise) {
        TelegramNotificationListener.clearStored(reactContext)
        promise.resolve(null)
    }
}
`;

const FORENSICS_PACKAGE_KT = `package ${PACKAGE_NAME}.forensics

import com.facebook.react.ReactPackage
import com.facebook.react.bridge.NativeModule
import com.facebook.react.bridge.ReactApplicationContext
import com.facebook.react.uimanager.ViewManager

class AndroidForensicsPackage : ReactPackage {
    override fun createNativeModules(reactContext: ReactApplicationContext): List<NativeModule> =
        listOf(AndroidForensicsModule(reactContext))

    override fun createViewManagers(reactContext: ReactApplicationContext): List<ViewManager<*, *>> =
        emptyList()
}
`;

function withAndroidForensics(config) {
  config = withAndroidManifest(config, (cfg) => {
    const manifest = cfg.modResults;
    manifest.manifest.$ = manifest.manifest.$ || {};
    manifest.manifest.$["xmlns:tools"] =
      manifest.manifest.$["xmlns:tools"] || "http://schemas.android.com/tools";

    const perms = manifest.manifest["uses-permission"] || [];
    const hasUsagePerm = perms.some(
      (p) => p.$?.["android:name"] === "android.permission.PACKAGE_USAGE_STATS"
    );
    if (!hasUsagePerm) {
      perms.push({
        $: {
          "android:name": "android.permission.PACKAGE_USAGE_STATS",
          "tools:ignore": "ProtectedPermissions",
        },
      });
    }
    manifest.manifest["uses-permission"] = perms;

    manifest.manifest.queries = manifest.manifest.queries || [{}];
    const queryRoot = manifest.manifest.queries[0];
    queryRoot.intent = queryRoot.intent || [];
    const hasTgQuery = queryRoot.intent.some((it) =>
      (it.data || []).some((d) => d.$?.["android:scheme"] === "tg")
    );
    if (!hasTgQuery) {
      queryRoot.intent.push({
        action: [{ $: { "android:name": "android.intent.action.VIEW" } }],
        data: [{ $: { "android:scheme": "tg" } }],
      });
    }

    const app = manifest.manifest.application?.[0];
    if (app) {
      app.service = app.service || [];
      const svcName = ".forensics.TelegramNotificationListener";
      const hasSvc = app.service.some((s) => s.$?.["android:name"] === svcName);
      if (!hasSvc) {
        app.service.push({
          $: {
            "android:name": svcName,
            "android:label": "ChatRestore Notification Capture",
            "android:permission": "android.permission.BIND_NOTIFICATION_LISTENER_SERVICE",
            "android:exported": "true",
          },
          "intent-filter": [
            {
              action: [
                {
                  $: {
                    "android:name": "android.service.notification.NotificationListenerService",
                  },
                },
              ],
            },
          ],
        });
      }
    }
    return cfg;
  });

  config = withDangerousMod(config, [
    "android",
    async (cfg) => {
      const targetDir = path.join(
        cfg.modRequest.platformProjectRoot,
        "app/src/main/java/com/chatrestore/app/forensics"
      );
      fs.mkdirSync(targetDir, { recursive: true });
      fs.writeFileSync(
        path.join(targetDir, "TelegramNotificationListener.kt"),
        NOTIFICATION_LISTENER_KT,
        "utf8"
      );
      fs.writeFileSync(
        path.join(targetDir, "AndroidForensicsModule.kt"),
        FORENSICS_MODULE_KT,
        "utf8"
      );
      fs.writeFileSync(
        path.join(targetDir, "AndroidForensicsPackage.kt"),
        FORENSICS_PACKAGE_KT,
        "utf8"
      );
      return cfg;
    },
  ]);

  config = withMainApplication(config, (cfg) => {
    let contents = cfg.modResults.contents;
    const importLine = `import ${PACKAGE_NAME}.forensics.AndroidForensicsPackage`;
    if (!contents.includes(importLine)) {
      contents = contents.replace(
        /(package\s+[^\n]+\n)/,
        `$1\n${importLine}\n`
      );
    }
    if (!contents.includes("AndroidForensicsPackage()")) {
      if (contents.includes("PackageList(this).packages.apply {")) {
        contents = contents.replace(
          "PackageList(this).packages.apply {",
          "PackageList(this).packages.apply {\n              add(AndroidForensicsPackage())"
        );
      } else if (contents.includes("val packages = PackageList(this).packages")) {
        contents = contents.replace(
          "val packages = PackageList(this).packages",
          "val packages = PackageList(this).packages.apply {\n              add(AndroidForensicsPackage())\n            }"
        );
      } else if (contents.includes("return PackageList(this).packages")) {
        contents = contents.replace(
          "return PackageList(this).packages",
          "return PackageList(this).packages.apply { add(AndroidForensicsPackage()) }"
        );
      }
    }
    cfg.modResults.contents = contents;
    return cfg;
  });

  return config;
}

module.exports = withAndroidForensics;
