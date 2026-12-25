package `in`.bachatbol.app

import android.content.Context
import android.content.SharedPreferences
import android.util.Base64
import androidx.security.crypto.EncryptedSharedPreferences
import androidx.security.crypto.MasterKey
import androidx.work.WorkManager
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
    const val APPROVED_WEB_ORIGIN = BuildConfig.WEB_ORIGIN
    const val APPROVED_API_BASE_URL = BuildConfig.API_BASE_URL

    @Volatile
    private var sharedPrefs: SharedPreferences? = null

    @Volatile
    private var sharedState: CaptureSessionState? = null

    private fun prefs(context: Context): SharedPreferences {
        sharedPrefs?.let { return it }
        return synchronized(this) {
            sharedPrefs?.let { return@synchronized it }
            val appCtx = context.applicationContext
            val masterKey = MasterKey.Builder(appCtx)
                .setKeyScheme(MasterKey.KeyScheme.AES256_GCM)
                .build()
            EncryptedSharedPreferences.create(
                appCtx,
                PREFS_NAME,
                masterKey,
                EncryptedSharedPreferences.PrefKeyEncryptionScheme.AES256_SIV,
                EncryptedSharedPreferences.PrefValueEncryptionScheme.AES256_GCM
            ).also { sharedPrefs = it }
        }
    }

    /**
     * Returns the single process-wide CaptureSessionState so @Synchronized methods
     * serialize listener, worker, and UI/bridge session changes on one lock.
     */
    fun state(context: Context): CaptureSessionState {
        sharedState?.let { return it }
        return synchronized(this) {
            sharedState?.let { return@synchronized it }
            val appCtx = context.applicationContext
            val p = prefs(appCtx)
            val backing = object : KeyValueBacking {
                override fun getString(key: String, def: String?): String? = p.getString(key, def)
                override fun getBoolean(key: String, def: Boolean): Boolean = p.getBoolean(key, def)
                override fun getLong(key: String, def: Long): Long = p.getLong(key, def)
                override fun edit(): KeyValueBacking.Editor {
                    val e = p.edit()
                    return object : KeyValueBacking.Editor {
                        override fun putString(key: String, value: String?) = apply { e.putString(key, value) }
                        override fun putBoolean(key: String, value: Boolean) = apply { e.putBoolean(key, value) }
                        override fun putLong(key: String, value: Long) = apply { e.putLong(key, value) }
                        override fun remove(key: String) = apply { e.remove(key) }
                        override fun apply() = e.apply()
                    }
                }
            }
            CaptureSessionState(
                backing = backing,
                apiBaseUrlProvider = { APPROVED_API_BASE_URL },
                onWorkCancel = {
                    WorkManager.getInstance(appCtx)
                        .cancelUniqueWork(CaptureUploadWorker.WORK_NAME)
                }
            ).also { sharedState = it }
        }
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

    fun getApiBaseUrl(): String = APPROVED_API_BASE_URL
    fun getEnabledApps(context: Context): Set<String> = state(context).getEnabledApps()
    fun setAppEnabled(context: Context, pkg: String, enabled: Boolean, isAllowlisted: Boolean) =
        state(context).setAppEnabled(pkg, enabled, isAllowlisted)
    fun isAppEnabled(context: Context, pkg: String, isAllowlisted: Boolean): Boolean =
        state(context).isAppEnabled(pkg, isAllowlisted)
    fun getSessionEpoch(context: Context): Long = state(context).getSessionEpoch()
    fun isConsentGranted(context: Context): Boolean = state(context).isConsentGranted()
    fun setConsentGranted(context: Context, granted: Boolean) = state(context).setConsentGranted(granted)
    fun getAuthToken(context: Context): String? = state(context).getAuthToken()
    fun getOwnerId(context: Context): String? = state(context).getOwnerId()
    fun isDemoSession(context: Context): Boolean = state(context).isDemoSession()
    fun setSession(context: Context, token: String?, ownerId: String?, isDemo: Boolean) =
        state(context).setSession(token, ownerId, isDemo)
    fun getLastCaptureAtMs(context: Context): Long = state(context).getLastCaptureAtMs()
    fun isExactRetryAndRecord(context: Context, eventKey: String): Boolean =
        state(context).isExactRetryAndRecord(eventKey)
    fun enqueue(context: Context, item: QueuedCapture) = state(context).enqueue(item)
    fun listPending(context: Context): List<QueuedCapture> = state(context).listPending()
    fun getConflictCount(context: Context): Int = state(context).getConflictCount()
    fun getPermanentErrorCount(context: Context): Int = state(context).getPermanentErrorCount()
    fun logout(context: Context) = state(context).logout()
}
