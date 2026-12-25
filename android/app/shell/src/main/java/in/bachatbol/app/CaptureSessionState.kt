package `in`.bachatbol.app

import org.json.JSONArray
import org.json.JSONObject

interface KeyValueBacking {
    fun getString(key: String, def: String?): String?
    fun getBoolean(key: String, def: Boolean): Boolean
    fun getLong(key: String, def: Long): Long
    fun edit(): Editor

    interface Editor {
        fun putString(key: String, value: String?): Editor
        fun putBoolean(key: String, value: Boolean): Editor
        fun putLong(key: String, value: Long): Editor
        fun remove(key: String): Editor
        fun apply()
    }
}

class CaptureSessionState(
    private val backing: KeyValueBacking,
    private val onWorkCancel: () -> Unit = {}
) {
    companion object {
        const val KEY_AUTH_TOKEN = "auth_token"
        const val KEY_OWNER_ID = "owner_id"
        const val KEY_IS_DEMO = "is_demo_session"
        const val KEY_CONSENT = "notification_consent_granted"
        const val KEY_LAST_CAPTURE_MS = "last_capture_at_ms"
        const val KEY_QUEUE = "pending_queue_json"
        const val KEY_CONFLICTS = "conflicts_json"
        const val KEY_PERMANENT_ERRORS = "permanent_errors_json"
        const val KEY_RECENT_EVENTS = "recent_event_keys_json"
        const val KEY_SESSION_EPOCH = "session_epoch"
        private const val MAX_RECENT_KEYS = 200
    }

    @Synchronized
    fun getSessionEpoch(): Long = backing.getLong(KEY_SESSION_EPOCH, 0L)

    @Synchronized
    fun isConsentGranted(): Boolean = backing.getBoolean(KEY_CONSENT, false)

    @Synchronized
    fun getAuthToken(): String? =
        backing.getString(KEY_AUTH_TOKEN, null)?.takeIf { it.isNotBlank() }

    @Synchronized
    fun getOwnerId(): String? =
        backing.getString(KEY_OWNER_ID, null)?.takeIf { it.isNotBlank() }

    @Synchronized
    fun isDemoSession(): Boolean = backing.getBoolean(KEY_IS_DEMO, false)

    @Synchronized
    fun getLastCaptureAtMs(): Long = backing.getLong(KEY_LAST_CAPTURE_MS, 0L)

    @Synchronized
    fun setConsentGranted(granted: Boolean) {
        val editor = backing.edit().putBoolean(KEY_CONSENT, granted)
        if (!granted) {
            clearAllOwnerCaptureState(editor)
            bumpEpoch(editor)
            onWorkCancel()
        }
        editor.apply()
    }

    @Synchronized
    fun setSession(token: String?, ownerId: String?, isDemo: Boolean) {
        val prevOwner = getOwnerId()
        val prevDemo = isDemoSession()
        val ownerChanged = prevOwner != ownerId || prevDemo != isDemo || ownerId.isNullOrBlank()
        val editor = backing.edit()
            .putString(KEY_AUTH_TOKEN, token)
            .putString(KEY_OWNER_ID, ownerId)
            .putBoolean(KEY_IS_DEMO, isDemo)

        if (isDemo || ownerChanged) {
            editor.putBoolean(KEY_CONSENT, false)
            clearAllOwnerCaptureState(editor)
            bumpEpoch(editor)
            onWorkCancel()
        }
        editor.apply()
    }

    @Synchronized
    fun logout() {
        onWorkCancel()
        val editor = backing.edit()
            .remove(KEY_AUTH_TOKEN)
            .remove(KEY_OWNER_ID)
            .remove(KEY_IS_DEMO)
            .putBoolean(KEY_CONSENT, false)
        clearAllOwnerCaptureState(editor)
        bumpEpoch(editor)
        editor.apply()
    }

    @Synchronized
    fun markCapturedNow(epochMs: Long, expectedEpoch: Long? = null): Boolean {
        if (expectedEpoch != null && expectedEpoch != getSessionEpoch()) return false
        if (!isConsentGranted() || isDemoSession()) return false
        backing.edit().putLong(KEY_LAST_CAPTURE_MS, epochMs).apply()
        return true
    }

    @Synchronized
    fun isExactRetryAndRecord(eventKey: String): Boolean {
        val arr = runCatching { JSONArray(backing.getString(KEY_RECENT_EVENTS, "[]")) }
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
        backing.edit().putString(KEY_RECENT_EVENTS, next.toString()).apply()
        return false
    }

    @Synchronized
    fun enqueue(item: QueuedCapture) {
        if (!isConsentGranted() || isDemoSession() || item.ownerId != getOwnerId()) return
        val arr = runCatching { JSONArray(backing.getString(KEY_QUEUE, "[]")) }
            .getOrNull() ?: JSONArray()
        arr.put(
            JSONObject().apply {
                put("idempotencyKey", item.idempotencyKey)
                put("ownerId", item.ownerId)
                put("payloadJson", item.payloadJson)
            }
        )
        backing.edit().putString(KEY_QUEUE, arr.toString()).apply()
    }

    @Synchronized
    fun listPending(): List<QueuedCapture> = readQueue(KEY_QUEUE)

    @Synchronized
    fun removeByKey(idempotencyKey: String, expectedEpoch: Long? = null) {
        if (expectedEpoch != null && expectedEpoch != getSessionEpoch()) return
        val remaining = listPending().filterNot { it.idempotencyKey == idempotencyKey }
        writeQueue(KEY_QUEUE, remaining)
    }

    @Synchronized
    fun recordConflict(item: QueuedCapture, status: Int, expectedEpoch: Long? = null): Boolean {
        if (!canRecordFailure(item, expectedEpoch)) return false
        appendFailed(KEY_CONFLICTS, FailedCapture(item.idempotencyKey, item.ownerId, status, item.payloadJson))
        return true
    }

    @Synchronized
    fun recordPermanentError(item: QueuedCapture, status: Int, expectedEpoch: Long? = null): Boolean {
        if (!canRecordFailure(item, expectedEpoch)) return false
        appendFailed(KEY_PERMANENT_ERRORS, FailedCapture(item.idempotencyKey, item.ownerId, status, item.payloadJson))
        return true
    }

    @Synchronized
    fun getConflictCount(): Int =
        runCatching { JSONArray(backing.getString(KEY_CONFLICTS, "[]")).length() }.getOrDefault(0)

    @Synchronized
    fun getPermanentErrorCount(): Int =
        runCatching { JSONArray(backing.getString(KEY_PERMANENT_ERRORS, "[]")).length() }.getOrDefault(0)

    private fun canRecordFailure(item: QueuedCapture, expectedEpoch: Long?): Boolean {
        if (expectedEpoch != null && expectedEpoch != getSessionEpoch()) return false
        if (!isConsentGranted() || isDemoSession()) return false
        return item.ownerId == getOwnerId()
    }

    private fun clearAllOwnerCaptureState(editor: KeyValueBacking.Editor) {
        editor.remove(KEY_QUEUE)
            .remove(KEY_RECENT_EVENTS)
            .remove(KEY_CONFLICTS)
            .remove(KEY_PERMANENT_ERRORS)
            .remove(KEY_LAST_CAPTURE_MS)
    }

    private fun bumpEpoch(editor: KeyValueBacking.Editor) {
        editor.putLong(KEY_SESSION_EPOCH, getSessionEpoch() + 1L)
    }

    private fun readQueue(key: String): List<QueuedCapture> {
        val raw = backing.getString(key, null) ?: return emptyList()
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

    private fun writeQueue(key: String, items: List<QueuedCapture>) {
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
        backing.edit().putString(key, arr.toString()).apply()
    }

    private fun appendFailed(key: String, item: FailedCapture) {
        val arr = runCatching { JSONArray(backing.getString(key, "[]")) }.getOrNull() ?: JSONArray()
        arr.put(
            JSONObject().apply {
                put("idempotencyKey", item.idempotencyKey)
                put("ownerId", item.ownerId)
                put("httpStatus", item.httpStatus)
                put("payloadJson", item.payloadJson)
            }
        )
        backing.edit().putString(key, arr.toString()).apply()
    }
}
