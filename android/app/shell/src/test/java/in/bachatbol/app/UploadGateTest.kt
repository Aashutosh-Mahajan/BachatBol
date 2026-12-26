package `in`.bachatbol.app

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class UploadGateTest {

    @Test
    fun `build-time ALLOW_REMOTE_CAPTURE_UPLOADS flag defaults to false and API_BASE_URL is blank`() {
        assertFalse(BuildConfig.ALLOW_REMOTE_CAPTURE_UPLOADS)
        assertEquals("", BuildConfig.API_BASE_URL)
        assertFalse(UploadGate.canUploadCapture(true, true, BuildConfig.API_BASE_URL))
    }

    @Test
    fun `consent on plus build flag off blocks remote uploads`() {
        assertFalse(
            UploadGate.canUploadCapture(
                consentGranted = true,
                allowRemoteUploadsFlag = BuildConfig.ALLOW_REMOTE_CAPTURE_UPLOADS,
                apiBaseUrl = "https://bachatbol.vercel.app"
            )
        )
        assertFalse(
            UploadGate.canUploadCapture(
                consentGranted = true,
                allowRemoteUploadsFlag = false,
                apiBaseUrl = "https://api.example.com"
            )
        )
    }

    @Test
    fun `consent on plus build flag off allows local test API only`() {
        assertTrue(UploadGate.canUploadCapture(true, false, "http://127.0.0.1:8000"))
        assertTrue(UploadGate.canUploadCapture(true, false, "http://localhost:8000"))
        assertTrue(UploadGate.canUploadCapture(true, false, "http://10.0.2.2:8000"))
    }

    @Test
    fun `consent off blocks even when flag is on or local`() {
        assertFalse(UploadGate.canUploadCapture(false, true, "https://bachatbol.vercel.app"))
        assertFalse(UploadGate.canUploadCapture(false, false, "http://127.0.0.1:8000"))
    }

    @Test
    fun `consent on plus build flag on allows remote upload`() {
        assertTrue(UploadGate.canUploadCapture(true, true, "https://bachatbol.vercel.app"))
    }
}
