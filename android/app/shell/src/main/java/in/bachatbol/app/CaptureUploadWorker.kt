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
        const val WORK_NAME = "bachatbol_capture_upload"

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
        val ctx = applicationContext
        val store = object : UploadQueueStore {
            override fun sessionEpoch(): Long = EncryptedCaptureQueue.getSessionEpoch(ctx)
            override fun isConsentGranted(): Boolean = EncryptedCaptureQueue.isConsentGranted(ctx)
            override fun isDemoSession(): Boolean = EncryptedCaptureQueue.isDemoSession(ctx)
            override fun currentOwnerId(): String? = EncryptedCaptureQueue.getOwnerId(ctx)
            override fun currentToken(): String? = EncryptedCaptureQueue.getAuthToken(ctx)
            override fun apiBaseUrl(): String = EncryptedCaptureQueue.getApiBaseUrl()
            override fun snapshotPending(): List<QueuedCapture> = EncryptedCaptureQueue.listPending(ctx)
            override fun removePending(idempotencyKey: String, expectedEpoch: Long) =
                EncryptedCaptureQueue.removeByKey(ctx, idempotencyKey, expectedEpoch)
            override fun markConflict(item: QueuedCapture, httpStatus: Int, expectedEpoch: Long) {
                EncryptedCaptureQueue.recordConflict(ctx, item, httpStatus, expectedEpoch)
            }
            override fun markPermanentError(item: QueuedCapture, httpStatus: Int, expectedEpoch: Long) {
                EncryptedCaptureQueue.recordPermanentError(ctx, item, httpStatus, expectedEpoch)
            }
            override fun markCapturedNow(expectedEpoch: Long) {
                EncryptedCaptureQueue.markCapturedNow(ctx, System.currentTimeMillis(), expectedEpoch)
            }
        }

        val outcome = UploadProcessor.process(
            store = store,
            poster = CaptureHttpPoster(::postJson),
            allowRemoteUploadsFlag = BuildConfig.ALLOW_REMOTE_CAPTURE_UPLOADS
        )

        return when (outcome) {
            UploadOutcome.DONE, UploadOutcome.STOPPED_BY_GATE -> Result.success()
            UploadOutcome.AUTH_ERROR -> Result.failure()
            UploadOutcome.RETRY -> Result.retry()
        }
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
