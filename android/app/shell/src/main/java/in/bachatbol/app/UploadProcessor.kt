package `in`.bachatbol.app

enum class UploadOutcome {
    DONE,
    STOPPED_BY_GATE,
    AUTH_ERROR,
    RETRY
}

interface UploadQueueStore {
    fun sessionEpoch(): Long
    fun isConsentGranted(): Boolean
    fun isDemoSession(): Boolean
    fun currentOwnerId(): String?
    fun currentToken(): String?
    fun apiBaseUrl(): String
    fun snapshotPending(): List<QueuedCapture>
    fun removePending(idempotencyKey: String, expectedEpoch: Long)
    fun markConflict(item: QueuedCapture, httpStatus: Int, expectedEpoch: Long)
    fun markPermanentError(item: QueuedCapture, httpStatus: Int, expectedEpoch: Long)
    fun markCapturedNow(expectedEpoch: Long)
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
        val startEpoch = store.sessionEpoch()
        val pending = store.snapshotPending()
        if (pending.isEmpty()) return UploadOutcome.DONE

        for (item in pending) {
            val baseUrl = store.apiBaseUrl()
            if (store.sessionEpoch() != startEpoch ||
                !store.isConsentGranted() ||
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
                store.removePending(item.idempotencyKey, startEpoch)
                continue
            }

            val code = poster.post(
                endpoint = "${baseUrl.trimEnd('/')}/captures/notification",
                token = token,
                idempotencyKey = item.idempotencyKey,
                bodyJson = item.payloadJson
            )

            // Guard against stale in-flight response after revoke/owner-switch/demo-switch
            if (store.sessionEpoch() != startEpoch ||
                !store.isConsentGranted() ||
                store.isDemoSession() ||
                store.currentOwnerId() != ownerId
            ) {
                return UploadOutcome.STOPPED_BY_GATE
            }

            when (code) {
                200, 201 -> {
                    store.removePending(item.idempotencyKey, startEpoch)
                    store.markCapturedNow(startEpoch)
                }
                409 -> {
                    store.removePending(item.idempotencyKey, startEpoch)
                    store.markConflict(item, code, startEpoch)
                }
                400, 422 -> {
                    store.removePending(item.idempotencyKey, startEpoch)
                    store.markPermanentError(item, code, startEpoch)
                }
                401, 403 -> return UploadOutcome.AUTH_ERROR
                else -> return UploadOutcome.RETRY
            }
        }
        return UploadOutcome.DONE
    }
}
