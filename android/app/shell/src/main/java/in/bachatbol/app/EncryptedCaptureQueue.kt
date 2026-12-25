package `in`.bachatbol.app

import android.content.Context
import android.content.SharedPreferences
import android.util.Base64
import androidx.security.crypto.EncryptedSharedPreferences
import androidx.security.crypto.MasterKey
import org.json.JSONArray
import org.json.JSONObject
import java.security.SecureRandom
import java.util.UUID

data class QueuedCapture(
    val idempotencyKey: String,
    val payloadJson: String
)

object EncryptedCaptureQueue {
    private const val PREFS_NAME = "bachatbol_encrypted_queue"
    private const val KEY_DEVICE_ID = "device_id"
    private const val KEY_HMAC_SECRET = "hmac_secret_b64"
    private const val KEY_AUTH_TOKEN = "auth_token"
    private const val KEY_API_BASE_URL = "api_base_url"
    private const val KEY_WEB_URL = "web_url"
    private const val KEY_CONSENT = "notification_consent_granted"
    private const val KEY_LAST_CAPTURE_MS = "last_capture_at_ms"
    private const val KEY_QUEUE = "pending_queue_json"
    private const val KEY_RECENT_EVENTS = "recent_event_keys_json"
    private const val MAX_RECENT_KEYS = 200
    private const val DEFAULT_URL = "https://bachatbol.vercel.app"

    private fun prefs(context: Context): SharedPreferences {
        val masterKey = MasterKey.Builder(context.applicationContext)
            .setKeyScheme(MasterKey.KeyScheme.AES256_GCM)
            .build()
        return EncryptedSharedPreferences.create(
            context.applicationContext,
            PREFS_NAME,
            masterKey,
            EncryptedSharedPreferences.PrefKeyEncryptionScheme.AES256_SIV,
            EncryptedSharedPreferences.PrefValueEncryptionScheme.AES256_GCM
        )
    }

    @Synchronized
    fun getDeviceId(context: Context): String {
        val p = prefs(context)
        val existing = p.getString(KEY_DEVICE_ID, null)
        if (!existing.isNullOrBlank()) return existing
        val created = UUID.randomUUID().toString()
        p.edit().putString(KEY_DEVICE_ID, created).apply()
        return created
    }

    @Synchronized
    fun getHmacSecret(context: Context): ByteArray {
        val p = prefs(context)
        val b64 = p.getString(KEY_HMAC_SECRET, null)
        if (!b64.isNullOrBlank()) {
            return Base64.decode(b64, Base64.NO_WRAP)
        }
        val bytes = ByteArray(32)
        SecureRandom().nextBytes(bytes)
        p.edit().putString(KEY_HMAC_SECRET, Base64.encodeToString(bytes, Base64.NO_WRAP)).apply()
        return bytes
    }

    @Synchronized
    fun isConsentGranted(context: Context): Boolean =
        prefs(context).getBoolean(KEY_CONSENT, false)

    @Synchronized
    fun setConsentGranted(context: Context, granted: Boolean) {
        prefs(context).edit().putBoolean(KEY_CONSENT, granted).apply()
    }

    @Synchronized
    fun getAuthToken(context: Context): String? =
        prefs(context).getString(KEY_AUTH_TOKEN, null)?.takeIf { it.isNotBlank() }

    @Synchronized
    fun setAuthToken(context: Context, token: String?) {
        prefs(context).edit().putString(KEY_AUTH_TOKEN, token).apply()
    }

    @Synchronized
    fun getApiBaseUrl(context: Context): String =
        prefs(context).getString(KEY_API_BASE_URL, DEFAULT_URL) ?: DEFAULT_URL

    @Synchronized
    fun setApiBaseUrl(context: Context, url: String) {
        prefs(context).edit().putString(KEY_API_BASE_URL, url.trimEnd('/')).apply()
    }

    @Synchronized
    fun getWebUrl(context: Context): String =
        prefs(context).getString(KEY_WEB_URL, DEFAULT_URL) ?: DEFAULT_URL

    @Synchronized
    fun setWebUrl(context: Context, url: String) {
        prefs(context).edit().putString(KEY_WEB_URL, url.trimEnd('/')).apply()
    }

    @Synchronized
    fun getLastCaptureAtMs(context: Context): Long =
        prefs(context).getLong(KEY_LAST_CAPTURE_MS, 0L)

    @Synchronized
    fun markCapturedNow(context: Context, epochMs: Long) {
        prefs(context).edit().putLong(KEY_LAST_CAPTURE_MS, epochMs).apply()
    }

    @Synchronized
    fun isExactRetryAndRecord(context: Context, eventKey: String): Boolean {
        val p = prefs(context)
        val arr = runCatching { JSONArray(p.getString(KEY_RECENT_EVENTS, "[]")) }
            .getOrNull() ?: JSONArray()
        val list = ArrayList<String>(arr.length() + 1)
        for (i in 0 until arr.length()) {
            val item = arr.optString(i)
            if (item == eventKey) return true
            if (item.isNotBlank()) list.add(item)
        }
        list.add(eventKey)
        val trimmed = if (list.size > MAX_RECENT_KEYS) list.takeLast(MAX_RECENT_KEYS) else list
        val next = JSONArray()
        trimmed.forEach { next.put(it) }
        p.edit().putString(KEY_RECENT_EVENTS, next.toString()).apply()
        return false
    }

    @Synchronized
    fun enqueue(context: Context, item: QueuedCapture) {
        val p = prefs(context)
        val arr = runCatching { JSONArray(p.getString(KEY_QUEUE, "[]")) }
            .getOrNull() ?: JSONArray()
        arr.put(
            JSONObject().apply {
                put("idempotencyKey", item.idempotencyKey)
                put("payloadJson", item.payloadJson)
            }
        )
        p.edit().putString(KEY_QUEUE, arr.toString()).apply()
    }

    @Synchronized
    fun listPending(context: Context): List<QueuedCapture> {
        val raw = prefs(context).getString(KEY_QUEUE, null) ?: return emptyList()
        val arr = runCatching { JSONArray(raw) }.getOrNull() ?: return emptyList()
        val out = ArrayList<QueuedCapture>(arr.length())
        for (i in 0 until arr.length()) {
            val obj = arr.optJSONObject(i) ?: continue
            val k = obj.optString("idempotencyKey")
            val body = obj.optString("payloadJson")
            if (k.isNotBlank() && body.isNotBlank()) {
                out.add(QueuedCapture(k, body))
            }
        }
        return out
    }

    @Synchronized
    fun removeByKey(context: Context, idempotencyKey: String) {
        val p = prefs(context)
        val remaining = listPending(context).filterNot { it.idempotencyKey == idempotencyKey }
        val arr = JSONArray()
        for (item in remaining) {
            arr.put(
                JSONObject().apply {
                    put("idempotencyKey", item.idempotencyKey)
                    put("payloadJson", item.payloadJson)
                }
            )
        }
        p.edit().putString(KEY_QUEUE, arr.toString()).apply()
    }

    @Synchronized
    fun logout(context: Context) {
        prefs(context).edit()
            .remove(KEY_AUTH_TOKEN)
            .remove(KEY_QUEUE)
            .remove(KEY_RECENT_EVENTS)
            .putBoolean(KEY_CONSENT, false)
            .apply()
    }
}
