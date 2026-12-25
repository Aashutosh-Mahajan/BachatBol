package `in`.bachatbol.app

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

private class InMemoryKeyValueBacking : KeyValueBacking {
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

class CaptureSessionStateTest {

    @Test
    fun `user A grants and has failed items then user B signs in without granting clears all owner data and resets consent`() {
        var cancelled = 0
        val state = CaptureSessionState(InMemoryKeyValueBacking()) { cancelled++ }

        state.setSession("tok-A", "user-A", isDemo = false)
        state.setConsentGranted(true)
        assertTrue(state.isConsentGranted())

        val item = QueuedCapture("k1", "user-A", "{\"amount_paise\":25000}")
        state.enqueue(item)
        state.recordConflict(item, 409)
        state.recordPermanentError(item, 422)
        state.markCapturedNow(1766720700000L)

        assertEquals(1, state.listPending().size)
        assertEquals(1, state.getConflictCount())
        assertEquals(1, state.getPermanentErrorCount())
        assertEquals(1766720700000L, state.getLastCaptureAtMs())

        // User B signs in without granting consent
        state.setSession("tok-B", "user-B", isDemo = false)
        assertFalse(state.isConsentGranted())
        assertTrue(state.listPending().isEmpty())
        assertEquals(0, state.getConflictCount())
        assertEquals(0, state.getPermanentErrorCount())
        assertEquals(0L, state.getLastCaptureAtMs())
        assertTrue(cancelled >= 1)
    }

    @Test
    fun `switching to demo clears consent conflicts permanent errors and last capture`() {
        val state = CaptureSessionState(InMemoryKeyValueBacking())
        state.setSession("tok-A", "user-A", isDemo = false)
        state.setConsentGranted(true)
        val item = QueuedCapture("k1", "user-A", "{}")
        state.recordConflict(item, 409)
        state.recordPermanentError(item, 422)
        state.markCapturedNow(1766720700000L)

        state.setSession("tok-demo", "demo-1", isDemo = true)
        assertFalse(state.isConsentGranted())
        assertEquals(0, state.getConflictCount())
        assertEquals(0, state.getPermanentErrorCount())
        assertEquals(0L, state.getLastCaptureAtMs())
    }

    @Test
    fun `revoking consent clears queued items conflicts permanent errors and prevents stale epoch writes`() {
        val state = CaptureSessionState(InMemoryKeyValueBacking())
        state.setSession("tok-A", "user-A", isDemo = false)
        state.setConsentGranted(true)
        val epochBeforeRevoke = state.getSessionEpoch()

        val item = QueuedCapture("k1", "user-A", "{}")
        state.enqueue(item)
        state.recordConflict(item, 409, epochBeforeRevoke)
        state.recordPermanentError(item, 422, epochBeforeRevoke)
        assertEquals(1, state.getConflictCount())
        assertEquals(1, state.getPermanentErrorCount())

        state.setConsentGranted(false)
        assertEquals(0, state.getConflictCount())
        assertEquals(0, state.getPermanentErrorCount())
        assertEquals(0L, state.getLastCaptureAtMs())
        assertTrue(state.listPending().isEmpty())

        // Stale in-flight failure from before revoke must NOT repopulate error lists
        assertFalse(state.recordConflict(item, 409, epochBeforeRevoke))
        assertFalse(state.recordPermanentError(item, 422, epochBeforeRevoke))
        assertFalse(state.markCapturedNow(1766720800000L, epochBeforeRevoke))
        assertEquals(0, state.getConflictCount())
        assertEquals(0, state.getPermanentErrorCount())
        assertEquals(0L, state.getLastCaptureAtMs())
    }
}
