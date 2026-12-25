package `in`.bachatbol.app

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

private class FakeQueueStore(
    var epoch: Long = 1L,
    var consent: Boolean = true,
    var demo: Boolean = false,
    var ownerId: String? = "user-1",
    var token: String? = "tok-1",
    var baseUrl: String = "https://bachatbol.vercel.app",
    val pending: MutableList<QueuedCapture> = mutableListOf()
) : UploadQueueStore {
    val conflicts = mutableListOf<Pair<QueuedCapture, Int>>()
    val permanentErrors = mutableListOf<Pair<QueuedCapture, Int>>()
    var capturedMarks = 0

    override fun sessionEpoch(): Long = epoch
    override fun isConsentGranted(): Boolean = consent
    override fun isDemoSession(): Boolean = demo
    override fun currentOwnerId(): String? = ownerId
    override fun currentToken(): String? = token
    override fun apiBaseUrl(): String = baseUrl
    override fun snapshotPending(): List<QueuedCapture> = pending.toList()
    override fun removePending(idempotencyKey: String, expectedEpoch: Long) {
        if (expectedEpoch == epoch) pending.removeAll { it.idempotencyKey == idempotencyKey }
    }
    override fun markConflict(item: QueuedCapture, httpStatus: Int, expectedEpoch: Long) {
        if (expectedEpoch == epoch) conflicts.add(item to httpStatus)
    }
    override fun markPermanentError(item: QueuedCapture, httpStatus: Int, expectedEpoch: Long) {
        if (expectedEpoch == epoch) permanentErrors.add(item to httpStatus)
    }
    override fun markCapturedNow(expectedEpoch: Long) {
        if (expectedEpoch == epoch) capturedMarks++
    }
}

class UploadProcessorTest {

    @Test
    fun `consent on plus build flag off with queued work makes zero nonlocal POSTs`() {
        val store = FakeQueueStore(
            consent = true,
            baseUrl = "https://bachatbol.vercel.app",
            pending = mutableListOf(QueuedCapture("k1", "user-1", "{}"))
        )
        var postCalls = 0
        val outcome = UploadProcessor.process(
            store = store,
            poster = { _, _, _, _ -> postCalls++; 200 },
            allowRemoteUploadsFlag = BuildConfig.ALLOW_REMOTE_CAPTURE_UPLOADS
        )
        assertEquals(UploadOutcome.STOPPED_BY_GATE, outcome)
        assertEquals(0, postCalls)
        assertEquals(1, store.pending.size)
    }

    @Test
    fun `revoking consent mid-batch stops before next POST`() {
        val store = FakeQueueStore(
            consent = true,
            baseUrl = "http://127.0.0.1:8000",
            pending = mutableListOf(
                QueuedCapture("k1", "user-1", "{}"),
                QueuedCapture("k2", "user-1", "{}")
            )
        )
        val postedKeys = mutableListOf<String>()
        val outcome = UploadProcessor.process(
            store = store,
            poster = { _, _, key, _ ->
                postedKeys.add(key)
                store.consent = false
                store.epoch++
                201
            },
            allowRemoteUploadsFlag = false
        )
        assertEquals(UploadOutcome.STOPPED_BY_GATE, outcome)
        assertEquals(listOf("k1"), postedKeys)
        assertEquals(0, store.capturedMarks)
    }

    @Test
    fun `stale in-flight 409 or 422 after owner switch or revoke does not repopulate error lists`() {
        val store = FakeQueueStore(
            epoch = 1L,
            consent = true,
            baseUrl = "http://127.0.0.1:8000",
            pending = mutableListOf(QueuedCapture("k1", "user-1", "{}"))
        )
        val outcome = UploadProcessor.process(
            store = store,
            poster = { _, _, _, _ ->
                store.ownerId = "user-2"
                store.consent = false
                store.epoch = 2L
                422
            },
            allowRemoteUploadsFlag = false
        )
        assertEquals(UploadOutcome.STOPPED_BY_GATE, outcome)
        assertTrue(store.conflicts.isEmpty())
        assertTrue(store.permanentErrors.isEmpty())
    }

    @Test
    fun `demo session blocks all uploads even with queued items`() {
        val store = FakeQueueStore(
            consent = true,
            demo = true,
            baseUrl = "http://127.0.0.1:8000",
            pending = mutableListOf(QueuedCapture("k1", "user-1", "{}"))
        )
        var postCalls = 0
        val outcome = UploadProcessor.process(store, { _, _, _, _ -> postCalls++; 200 }, true)
        assertEquals(UploadOutcome.STOPPED_BY_GATE, outcome)
        assertEquals(0, postCalls)
    }

    @Test
    fun `user switch drops queued items from previous owner`() {
        val store = FakeQueueStore(
            consent = true,
            ownerId = "user-2",
            baseUrl = "http://127.0.0.1:8000",
            pending = mutableListOf(
                QueuedCapture("k-old", "user-1", "{}"),
                QueuedCapture("k-new", "user-2", "{}")
            )
        )
        val postedKeys = mutableListOf<String>()
        val outcome = UploadProcessor.process(store, { _, _, key, _ -> postedKeys.add(key); 200 }, false)
        assertEquals(UploadOutcome.DONE, outcome)
        assertEquals(listOf("k-new"), postedKeys)
        assertTrue(store.pending.isEmpty())
    }

    @Test
    fun `409 conflict and 422 permanent error are surfaced and do not block later valid items`() {
        val store = FakeQueueStore(
            consent = true,
            baseUrl = "http://127.0.0.1:8000",
            pending = mutableListOf(
                QueuedCapture("k-409", "user-1", "{}"),
                QueuedCapture("k-422", "user-1", "{}"),
                QueuedCapture("k-ok", "user-1", "{}")
            )
        )
        val outcome = UploadProcessor.process(
            store = store,
            poster = { _, _, key, _ ->
                when (key) {
                    "k-409" -> 409
                    "k-422" -> 422
                    else -> 201
                }
            },
            allowRemoteUploadsFlag = false
        )
        assertEquals(UploadOutcome.DONE, outcome)
        assertEquals(1, store.conflicts.size)
        assertEquals("k-409", store.conflicts.first().first.idempotencyKey)
        assertEquals(1, store.permanentErrors.size)
        assertEquals("k-422", store.permanentErrors.first().first.idempotencyKey)
        assertEquals(1, store.capturedMarks)
        assertTrue(store.pending.isEmpty())
    }
}
