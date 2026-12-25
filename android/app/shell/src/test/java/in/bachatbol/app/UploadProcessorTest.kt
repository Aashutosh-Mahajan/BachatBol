package `in`.bachatbol.app

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

private class MapBacking : KeyValueBacking {
    private val map = mutableMapOf<String, Any?>()

    override fun getString(key: String, def: String?): String? = (map[key] as? String) ?: def
    override fun getBoolean(key: String, def: Boolean): Boolean = (map[key] as? Boolean) ?: def
    override fun getLong(key: String, def: Long): Long = (map[key] as? Long) ?: def

    override fun edit(): KeyValueBacking.Editor {
        val pendingOps = mutableListOf<() -> Unit>()
        return object : KeyValueBacking.Editor {
            override fun putString(key: String, value: String?) = apply { pendingOps.add { map[key] = value } }
            override fun putBoolean(key: String, value: Boolean) = apply { pendingOps.add { map[key] = value } }
            override fun putLong(key: String, value: Long) = apply { pendingOps.add { map[key] = value } }
            override fun remove(key: String) = apply { pendingOps.add { map.remove(key) } }
            override fun apply() {
                pendingOps.forEach { it() }
            }
        }
    }
}

class UploadProcessorTest {

    private fun newState(baseUrl: String = "http://127.0.0.1:8000"): CaptureSessionState =
        CaptureSessionState(MapBacking(), apiBaseUrlProvider = { baseUrl })

    @Test
    fun `consent on plus build flag off with queued work makes zero nonlocal POSTs`() {
        val state = newState("https://bachatbol.vercel.app")
        state.setSession("tok-1", "user-1", isDemo = false)
        state.setConsentGranted(true)
        state.enqueue(QueuedCapture("k1", "user-1", "{}"))

        var postCalls = 0
        val outcome = UploadProcessor.process(
            state = state,
            poster = { _, _, _, _ -> postCalls++; 200 },
            allowRemoteUploadsFlag = BuildConfig.ALLOW_REMOTE_CAPTURE_UPLOADS
        )
        assertEquals(UploadOutcome.STOPPED_BY_GATE, outcome)
        assertEquals(0, postCalls)
        assertEquals(1, state.listPending().size)
    }

    @Test
    fun `switch-during-preparation never pairs old item with new owner token`() {
        val state = newState("http://127.0.0.1:8000")
        state.setSession("tok-A", "user-A", isDemo = false)
        state.setConsentGranted(true)
        val itemA = QueuedCapture("k-A", "user-A", "{}")
        state.enqueue(itemA)

        // Account switches to user-B before prepareAuthorizedUpload runs:
        state.setSession("tok-B", "user-B", isDemo = false)
        state.setConsentGranted(true)

        val snap = state.prepareAuthorizedUpload(itemA, allowRemoteUploadsFlag = false)
        assertNull("Old itemA must never be paired with user-B's token", snap)

        var postCalls = 0
        val outcome = UploadProcessor.process(state, { _, _, _, _ -> postCalls++; 200 }, false)
        assertEquals(UploadOutcome.DONE, outcome)
        assertEquals(0, postCalls)
    }

    @Test
    fun `revoke-during-error-write serializes with commitUploadResponse and writes zero errors`() {
        val state = newState("http://127.0.0.1:8000")
        state.setSession("tok-A", "user-A", isDemo = false)
        state.setConsentGranted(true)
        state.enqueue(QueuedCapture("k-1", "user-A", "{}"))
        state.enqueue(QueuedCapture("k-2", "user-A", "{}"))

        val posted = mutableListOf<String>()
        val outcome = UploadProcessor.process(
            state = state,
            poster = { _, _, key, _ ->
                posted.add(key)
                // Owner revokes consent while 422 response is in flight:
                state.setConsentGranted(false)
                422
            },
            allowRemoteUploadsFlag = false
        )
        assertEquals(UploadOutcome.STOPPED_BY_GATE, outcome)
        assertEquals(listOf("k-1"), posted)
        assertEquals(0, state.getPermanentErrorCount())
        assertEquals(0, state.getConflictCount())
        assertEquals(0L, state.getLastCaptureAtMs())
        assertTrue(state.listPending().isEmpty())
    }

    @Test
    fun `demo session blocks all uploads even with queued items`() {
        val state = newState("http://127.0.0.1:8000")
        state.setSession("tok-demo", "demo-1", isDemo = true)
        state.setConsentGranted(true)
        state.enqueue(QueuedCapture("k1", "demo-1", "{}"))

        var postCalls = 0
        val outcome = UploadProcessor.process(state, { _, _, _, _ -> postCalls++; 200 }, true)
        assertEquals(UploadOutcome.DONE, outcome) // enqueue itself rejected demo item
        assertEquals(0, postCalls)
    }

    @Test
    fun `409 conflict and 422 permanent error are surfaced and do not block later valid items`() {
        val state = newState("http://127.0.0.1:8000")
        state.setSession("tok-1", "user-1", isDemo = false)
        state.setConsentGranted(true)
        state.enqueue(QueuedCapture("k-409", "user-1", "{}"))
        state.enqueue(QueuedCapture("k-422", "user-1", "{}"))
        state.enqueue(QueuedCapture("k-ok", "user-1", "{}"))

        val outcome = UploadProcessor.process(
            state = state,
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
        assertEquals(1, state.getConflictCount())
        assertEquals(1, state.getPermanentErrorCount())
        assertTrue(state.getLastCaptureAtMs() > 0L)
        assertTrue(state.listPending().isEmpty())
    }

    @Test
    fun `404 and 405 are permanent errors and mid-run enqueued item is drained before finishing`() {
        val state = newState("http://127.0.0.1:8000")
        state.setSession("tok-1", "user-1", isDemo = false)
        state.setConsentGranted(true)
        state.enqueue(QueuedCapture("k-404", "user-1", "{}"))
        state.enqueue(QueuedCapture("k-405", "user-1", "{}"))

        val posted = mutableListOf<String>()
        var addedMidRun = false
        val outcome = UploadProcessor.process(
            state = state,
            poster = { _, _, key, _ ->
                posted.add(key)
                if (key == "k-404" && !addedMidRun) {
                    addedMidRun = true
                    state.enqueue(QueuedCapture("k-late", "user-1", "{}"))
                }
                when (key) {
                    "k-404" -> 404
                    "k-405" -> 405
                    else -> 201
                }
            },
            allowRemoteUploadsFlag = false
        )
        assertEquals(UploadOutcome.DONE, outcome)
        assertEquals(listOf("k-404", "k-405", "k-late"), posted)
        assertEquals(2, state.getPermanentErrorCount())
        assertTrue(state.listPending().isEmpty())
    }
}
