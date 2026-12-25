package `in`.bachatbol.app

enum class UploadOutcome {
    DONE,
    STOPPED_BY_GATE,
    AUTH_ERROR,
    RETRY
}

fun interface CaptureHttpPoster {
    fun post(endpoint: String, token: String, idempotencyKey: String, bodyJson: String): Int
}

object UploadProcessor {
    fun process(
        state: CaptureSessionState,
        poster: CaptureHttpPoster,
        allowRemoteUploadsFlag: Boolean
    ): UploadOutcome {
        // Re-list before finishing so alerts enqueued while uploading are drained in this run.
        while (true) {
            val pending = state.listPending()
            if (pending.isEmpty()) return UploadOutcome.DONE

            for (item in pending) {
                val snap = state.prepareAuthorizedUpload(item, allowRemoteUploadsFlag)
                    ?: return UploadOutcome.STOPPED_BY_GATE

                val code = poster.post(
                    endpoint = "${snap.apiBaseUrl.trimEnd('/')}/captures/notification",
                    token = snap.token,
                    idempotencyKey = item.idempotencyKey,
                    bodyJson = item.payloadJson
                )

                val itemOutcome = state.commitUploadResponse(
                    item = item,
                    httpStatus = code,
                    expectedEpoch = snap.epoch,
                    expectedOwnerId = snap.ownerId
                )
                if (itemOutcome != UploadOutcome.DONE) {
                    return itemOutcome
                }
            }
        }
    }
}
