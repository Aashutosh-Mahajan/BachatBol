package `in`.bachatbol.app

enum class UploadOutcome {
    DONE,
    STOPPED_BY_GATE,
    AUTH_ERROR,
    RETRY
}

interface UploadQueueStore {
    fun isConsentGranted(): Boolean
    fun isDemoSession(): Boolean
    fun currentOwnerId(): String?
    fun currentToken(): String?
    fun apiBaseUrl(): String
    fun snapshotPending(): List<QueuedCapture>
    fun removePending(idempotencyKey: String)
    fun markConflict(item: QueuedCapture, httpStatus: Int)
    fun markPermanentError(item: QueuedCapture, httpStatus: Int)
    fun markCapturedNow()
}

fun interface CaptureHttpPoster {
    fun post(endpoint: String, token: String, idempotencyKey: String, bodyJson: String): Int
}

object UploadProcessor {
    fun process(
        store: UploadQueueStore,
        poster: CaptureHttpPoster,
        allowRemoteUploadsFlag: Boolean
    ): UploadOutcome {
        val pending = store.snapshotPending()
        if (pending.isEmpty()) return UploadOutcome.DONE

        for (item in pending) {
            // Re-check consent, demo status, build-time gate, and owner before EVERY POST.
            val baseUrl = store.apiBaseUrl()
            if (!store.isConsentGranted() ||
                store.isDemoSession() ||
                !UploadGate.canUploadCapture(true, allowRemoteUploadsFlag, baseUrl)
            ) {
                return UploadOutcome.STOPPED_BY_GATE
            }

            val ownerId = store.currentOwnerId()
            val token = store.currentToken()
            if (ownerId.isNullOrBlank() || token.isNullOrBlank()) {
                return UploadOutcome.AUTH_ERROR
            }
            if (item.ownerId != ownerId) {
                store.removePending(item.idempotencyKey)
                continue
            }

            val code = poster.post(
                endpoint = "${baseUrl.trimEnd('/')}/captures/notification",
                token = token,
                idempotencyKey = item.idempotencyKey,
                bodyJson = item.payloadJson
            )
            when (code) {
                200, 201 -> {
                    store.removePending(item.idempotencyKey)
                    store.markCapturedNow()
                }
                409 -> {
                    store.removePending(item.idempotencyKey)
                    store.markConflict(item, code)
                }
                400, 422 -> {
                    store.removePending(item.idempotencyKey)
                    store.markPermanentError(item, code)
                }
                401, 403 -> return UploadOutcome.AUTH_ERROR
                else -> return UploadOutcome.RETRY
            }
        }
        return UploadOutcome.DONE
    }
}
