package `in`.bachatbol.app

import android.content.Context
import androidx.work.BackoffPolicy
import androidx.work.Constraints
import androidx.work.ExistingWorkPolicy
import androidx.work.NetworkType
import androidx.work.OneTimeWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.Worker
import androidx.work.WorkerParameters
import java.io.OutputStreamWriter
import java.net.HttpURLConnection
import java.net.URL
import java.util.concurrent.TimeUnit

class CaptureUploadWorker(
    appContext: Context,
    params: WorkerParameters
) : Worker(appContext, params) {

    companion object {
        private const val WORK_NAME = "bachatbol_capture_upload"

        fun enqueue(context: Context) {
            val constraints = Constraints.Builder()
                .setRequiredNetworkType(NetworkType.CONNECTED)
                .build()
            val req = OneTimeWorkRequestBuilder<CaptureUploadWorker>()
                .setConstraints(constraints)
                .setBackoffCriteria(BackoffPolicy.EXPONENTIAL, 15, TimeUnit.SECONDS)
                .build()
            WorkManager.getInstance(context.applicationContext)
                .enqueueUniqueWork(WORK_NAME, ExistingWorkPolicy.KEEP, req)
        }
    }

    override fun doWork(): Result {
        val consentGranted = EncryptedCaptureQueue.isConsentGranted(applicationContext)
        val baseUrl = EncryptedCaptureQueue.getApiBaseUrl(applicationContext)
        if (!UploadGate.canUploadCapture(consentGranted, BuildConfig.ALLOW_REMOTE_CAPTURE_UPLOADS, baseUrl)) {
            return Result.success()
        }
        val token = EncryptedCaptureQueue.getAuthToken(applicationContext) ?: return Result.retry()
        val pending = EncryptedCaptureQueue.listPending(applicationContext)
        if (pending.isEmpty()) return Result.success()

        for (item in pending) {
            val code = postJson(
                endpoint = "$baseUrl/captures/notification",
                token = token,
                idempotencyKey = item.idempotencyKey,
                body = item.payloadJson
            )
            when (code) {
                200, 201, 409 -> {
                    EncryptedCaptureQueue.removeByKey(applicationContext, item.idempotencyKey)
                    EncryptedCaptureQueue.markCapturedNow(applicationContext, System.currentTimeMillis())
                }
                401, 403 -> return Result.failure()
                else -> return Result.retry()
            }
        }
        return Result.success()
    }

    private fun postJson(
        endpoint: String,
        token: String,
        idempotencyKey: String,
        body: String
    ): Int {
        return runCatching {
            val conn = (URL(endpoint).openConnection() as HttpURLConnection).apply {
                requestMethod = "POST"
                connectTimeout = 10_000
                readTimeout = 15_000
                doOutput = true
                setRequestProperty("Content-Type", "application/json")
                setRequestProperty("Authorization", "Bearer $token")
                setRequestProperty("Idempotency-Key", idempotencyKey)
            }
            OutputStreamWriter(conn.outputStream, Charsets.UTF_8).use { it.write(body) }
            val status = conn.responseCode
            conn.disconnect()
            status
        }.getOrElse { -1 }
    }
}
