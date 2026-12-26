package `in`.bachatbol.app

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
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
    fun `atomic prepareAuthorizedUpload and commitUploadResponse serialize with session changes`() {
        val state = CaptureSessionState(
            InMemoryKeyValueBacking(),
            apiBaseUrlProvider = { "http://127.0.0.1:8000" }
        )
        state.setSession("tok-A", "user-A", isDemo = false)
        state.setConsentGranted(true)
        val itemA = QueuedCapture("k1", "user-A", "{}")
        state.enqueue(itemA)

        val snap = state.prepareAuthorizedUpload(itemA, allowRemoteUploadsFlag = false)
        assertEquals("user-A", snap?.ownerId)
        assertEquals("tok-A", snap?.token)

        // Revoke consent before commitUploadResponse runs
        state.setConsentGranted(false)
        val outcome = state.commitUploadResponse(itemA, 409, snap!!.epoch, snap.ownerId)
        assertEquals(UploadOutcome.STOPPED_BY_GATE, outcome)
        assertEquals(0, state.getConflictCount())
        assertNull(state.prepareAuthorizedUpload(itemA, allowRemoteUploadsFlag = false))
    }

    @Test
    fun `per-app allowlist is all off by default and wiped on revoke logout and owner change`() {
        val state = CaptureSessionState(InMemoryKeyValueBacking())
        state.setSession("tok-A", "user-A", isDemo = false)
        state.setConsentGranted(true)

        val smsPkg = "com.google.android.apps.messaging"
        val bankPkg = "com.snapwork.hdfc"
        assertFalse(state.isAppEnabled(smsPkg, isAllowlisted = true))
        assertFalse(state.isAppEnabled(bankPkg, isAllowlisted = true))

        state.setAppEnabled(smsPkg, enabled = true, isAllowlisted = true)
        assertTrue(state.isAppEnabled(smsPkg, isAllowlisted = true))
        assertFalse(state.isAppEnabled(bankPkg, isAllowlisted = true))

        // Revoking consent wipes enabled apps
        state.setConsentGranted(false)
        assertTrue(state.getEnabledApps().isEmpty())

        // Re-grant, enable, then switch owner -> wiped
        state.setConsentGranted(true)
        state.setAppEnabled(smsPkg, enabled = true, isAllowlisted = true)
        state.setSession("tok-B", "user-B", isDemo = false)
        assertTrue(state.getEnabledApps().isEmpty())
        assertFalse(state.isAppEnabled(smsPkg, isAllowlisted = true))

        // Re-grant, enable, then logout -> wiped
        state.setConsentGranted(true)
        state.setAppEnabled(smsPkg, enabled = true, isAllowlisted = true)
        state.logout()
        assertTrue(state.getEnabledApps().isEmpty())
    }
}
