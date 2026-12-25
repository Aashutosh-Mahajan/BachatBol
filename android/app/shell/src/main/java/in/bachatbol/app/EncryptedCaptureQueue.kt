package `in`.bachatbol.app

import android.content.Context
import android.content.SharedPreferences
import android.util.Base64
import androidx.security.crypto.EncryptedSharedPreferences
import androidx.security.crypto.MasterKey
import androidx.work.WorkManager
import org.json.JSONArray
import org.json.JSONObject
import java.security.SecureRandom
import java.util.UUID

data class QueuedCapture(
    val idempotencyKey: String,
    val ownerId: String,
    val payloadJson: String
)

data class FailedCapture(
    val idempotencyKey: String,
    val ownerId: String,
    val httpStatus: Int,
    val payloadJson: String
)

object EncryptedCaptureQueue {
    private const val PREFS_NAME = "bachatbol_encrypted_queue"
    private const val KEY_DEVICE_ID = "device_id"
    private const val KEY_HMAC_SECRET = "hmac_secret_b64"
    private const val KEY_AUTH_TOKEN = "auth_token"
    private const val KEY_OWNER_ID = "owner_id"
    private const val KEY_IS_DEMO = "is_demo_session"
    private const val KEY_CONSENT = "notification_consent_granted"
    private const val KEY_LAST_CAPTURE_MS = "last_capture_at_ms"
    private const val KEY_QUEUE = "pending_queue_json"
    private const val KEY_CONFLICTS = "conflicts_json"
    private const val KEY_PERMANENT_ERRORS = "permanent_errors_json"
    private const val KEY_RECENT_EVENTS = "recent_event_keys_json"
    private const val MAX_RECENT_KEYS = 200
    const val APPROVED_API_BASE_URL = "https://bachatbol.vercel.app"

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
        val editor = prefs(context).edit().putBoolean(KEY_CONSENT, granted)
        if (!granted) {
            editor.remove(KEY_QUEUE).remove(KEY_RECENT_EVENTS)
            WorkManager.getInstance(context.applicationContext)
                .cancelUniqueWork(CaptureUploadWorker.WORK_NAME)
        }
        editor.apply()
    }

    @Synchronized
    fun getAuthToken(context: Context): String? =
        prefs(context).getString(KEY_AUTH_TOKEN, null)?.takeIf { it.isNotBlank() }

    @Synchronized
    fun getOwnerId(context: Context): String? =
        prefs(context).getString(KEY_OWNER_ID, null)?.takeIf { it.isNotBlank() }

    @Synchronized
    fun isDemoSession(context: Context): Boolean =
        prefs(context).getBoolean(KEY_IS_DEMO, false)

    @Synchronized
    fun setSession(context: Context, token: String?, ownerId: String?, isDemo: Boolean) {
        val prevOwner = getOwnerId(context)
        val editor = prefs(context).edit()
            .putString(KEY_AUTH_TOKEN, token)
            .putString(KEY_OWNER_ID, ownerId)
            .putBoolean(KEY_IS_DEMO, isDemo)
        // Purge queued items on user switch or demo session
        if (isDemo || (prevOwner != null && prevOwner != ownerId)) {
            editor.remove(KEY_QUEUE).remove(KEY_RECENT_EVENTS)
            WorkManager.getInstance(context.applicationContext)
                .cancelUniqueWork(CaptureUploadWorker.WORK_NAME)
        }
        editor.apply()
    }

    @Synchronized
    fun getApiBaseUrl(): String = APPROVED_API_BASE_URL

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
                put("ownerId", item.ownerId)
                put("payloadJson", item.payloadJson)
            }
        )
        p.edit().putString(KEY_QUEUE, arr.toString()).apply()
    }

    @Synchronized
    fun listPending(context: Context): List<QueuedCapture> = readQueue(context, KEY_QUEUE)

    @Synchronized
    fun removeByKey(context: Context, idempotencyKey: String) {
        val remaining = listPending(context).filterNot { it.idempotencyKey == idempotencyKey }
        writeQueue(context, KEY_QUEUE, remaining)
    }

    @Synchronized
    fun recordConflict(context: Context, item: QueuedCapture, status: Int) {
        appendFailed(context, KEY_CONFLICTS, FailedCapture(item.idempotencyKey, item.ownerId, status, item.payloadJson))
    }

    @Synchronized
    fun recordPermanentError(context: Context, item: QueuedCapture, status: Int) {
        appendFailed(context, KEY_PERMANENT_ERRORS, FailedCapture(item.idempotencyKey, item.ownerId, status, item.payloadJson))
    }

    @Synchronized
    fun getConflictCount(context: Context): Int =
        runCatching { JSONArray(prefs(context).getString(KEY_CONFLICTS, "[]")).length() }.getOrDefault(0)

    @Synchronized
    fun getPermanentErrorCount(context: Context): Int =
        runCatching { JSONArray(prefs(context).getString(KEY_PERMANENT_ERRORS, "[]")).length() }.getOrDefault(0)

    @Synchronized
    fun logout(context: Context) {
        WorkManager.getInstance(context.applicationContext)
            .cancelUniqueWork(CaptureUploadWorker.WORK_NAME)
        prefs(context).edit()
            .remove(KEY_AUTH_TOKEN)
            .remove(KEY_OWNER_ID)
            .remove(KEY_IS_DEMO)
            .remove(KEY_QUEUE)
            .remove(KEY_RECENT_EVENTS)
            .putBoolean(KEY_CONSENT, false)
            .apply()
    }

    private fun readQueue(context: Context, key: String): List<QueuedCapture> {
        val raw = prefs(context).getString(key, null) ?: return emptyList()
        val arr = runCatching { JSONArray(raw) }.getOrNull() ?: return emptyList()
        val out = ArrayList<QueuedCapture>(arr.length())
        for (i in 0 until arr.length()) {
            val obj = arr.optJSONObject(i) ?: continue
            val k = obj.optString("idempotencyKey")
            val owner = obj.optString("ownerId")
            val body = obj.optString("payloadJson")
            if (k.isNotBlank() && owner.isNotBlank() && body.isNotBlank()) {
                out.add(QueuedCapture(k, owner, body))
            }
        }
        return out
    }

    private fun writeQueue(context: Context, key: String, items: List<QueuedCapture>) {
        val arr = JSONArray()
        for (item in items) {
            arr.put(
                JSONObject().apply {
                    put("idempotencyKey", item.idempotencyKey)
                    put("ownerId", item.ownerId)
                    put("payloadJson", item.payloadJson)
                }
            )
        }
        prefs(context).edit().putString(key, arr.toString()).apply()
    }

    private fun appendFailed(context: Context, key: String, item: FailedCapture) {
        val p = prefs(context)
        val arr = runCatching { JSONArray(p.getString(key, "[]")) }.getOrNull() ?: JSONArray()
        arr.put(
            JSONObject().apply {
                put("idempotencyKey", item.idempotencyKey)
                put("ownerId", item.ownerId)
                put("httpStatus", item.httpStatus)
                put("payloadJson", item.payloadJson)
            }
        )
        p.edit().putString(key, arr.toString()).apply()
    }
}
