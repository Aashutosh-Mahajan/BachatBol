package `in`.bachatbol.app

import android.webkit.PermissionRequest

/** Pure helper enforcing origin-scoped audio-only WebView permission requests and safe file picker MIMEs. */
object WebPermissionPolicy {

    val ALLOWED_PICKER_MIMES: Array<String> = arrayOf(
        "image/jpeg",
        "image/png",
        "application/pdf"
    )

    fun isTrustedAudioOnlyRequest(
        origin: String?,
        trustedOrigin: String,
        resources: List<String>
    ): Boolean {
        if (origin.isNullOrBlank()) return false
        val normalizedOrigin = origin.trim().trimEnd('/').lowercase()
        val normalizedTrusted = trustedOrigin.trim().trimEnd('/').lowercase()
        if (normalizedOrigin != normalizedTrusted) return false
        return resources.size == 1 && resources[0] == PermissionRequest.RESOURCE_AUDIO_CAPTURE
    }
}
