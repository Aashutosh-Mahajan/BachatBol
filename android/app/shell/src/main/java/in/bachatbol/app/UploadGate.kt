package `in`.bachatbol.app

import java.net.URI

object UploadGate {
    private val LOOPBACK_HOSTS = setOf("127.0.0.1", "localhost", "10.0.2.2", "::1", "[::1]")

    fun isLocalTestApiUrl(url: String): Boolean {
        val uri = runCatching { URI(url.trim()) }.getOrNull() ?: return false
        val scheme = uri.scheme?.lowercase() ?: return false
        if (scheme != "http" && scheme != "https") return false
        val host = uri.host?.lowercase() ?: return false
        return LOOPBACK_HOSTS.contains(host)
    }

    fun canUploadCapture(
        consentGranted: Boolean,
        allowRemoteUploadsFlag: Boolean,
        apiBaseUrl: String
    ): Boolean {
        if (!consentGranted) return false
        if (allowRemoteUploadsFlag) return true
        return isLocalTestApiUrl(apiBaseUrl)
    }
}
