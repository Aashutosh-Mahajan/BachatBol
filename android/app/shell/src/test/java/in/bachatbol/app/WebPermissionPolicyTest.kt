package `in`.bachatbol.app

import android.webkit.PermissionRequest
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class WebPermissionPolicyTest {

    private val trusted = "https://bachatbol.vercel.app"

    @Test
    fun allowsTrustedOriginAudioOnly() {
        assertTrue(
            WebPermissionPolicy.isTrustedAudioOnlyRequest(
                origin = "https://bachatbol.vercel.app/",
                trustedOrigin = trusted,
                resources = listOf(PermissionRequest.RESOURCE_AUDIO_CAPTURE)
            )
        )
    }

    @Test
    fun deniesUntrustedOrigin() {
        assertFalse(
            WebPermissionPolicy.isTrustedAudioOnlyRequest(
                origin = "https://evil.example.com",
                trustedOrigin = trusted,
                resources = listOf(PermissionRequest.RESOURCE_AUDIO_CAPTURE)
            )
        )
    }

    @Test
    fun deniesNullOrBlankOrigin() {
        assertFalse(
            WebPermissionPolicy.isTrustedAudioOnlyRequest(
                origin = null,
                trustedOrigin = trusted,
                resources = listOf(PermissionRequest.RESOURCE_AUDIO_CAPTURE)
            )
        )
        assertFalse(
            WebPermissionPolicy.isTrustedAudioOnlyRequest(
                origin = "   ",
                trustedOrigin = trusted,
                resources = listOf(PermissionRequest.RESOURCE_AUDIO_CAPTURE)
            )
        )
    }

    @Test
    fun deniesVideoOrMixedOrEmptyResources() {
        assertFalse(
            WebPermissionPolicy.isTrustedAudioOnlyRequest(
                origin = trusted,
                trustedOrigin = trusted,
                resources = listOf(PermissionRequest.RESOURCE_VIDEO_CAPTURE)
            )
        )
        assertFalse(
            WebPermissionPolicy.isTrustedAudioOnlyRequest(
                origin = trusted,
                trustedOrigin = trusted,
                resources = listOf(
                    PermissionRequest.RESOURCE_AUDIO_CAPTURE,
                    PermissionRequest.RESOURCE_VIDEO_CAPTURE
                )
            )
        )
        assertFalse(
            WebPermissionPolicy.isTrustedAudioOnlyRequest(
                origin = trusted,
                trustedOrigin = trusted,
                resources = emptyList()
            )
        )
    }

    @Test
    fun pickerAllowsOnlyJpegPngAndPdf() {
        assertArrayEquals(
            arrayOf("image/jpeg", "image/png", "application/pdf"),
            WebPermissionPolicy.ALLOWED_PICKER_MIMES
        )
    }
}
