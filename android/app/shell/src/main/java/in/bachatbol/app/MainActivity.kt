package `in`.bachatbol.app

import android.annotation.SuppressLint
import android.content.Intent
import android.net.Uri
import android.os.Bundle
import android.provider.Settings
import android.webkit.WebResourceRequest
import android.webkit.WebSettings
import android.webkit.WebView
import android.webkit.WebViewClient
import androidx.appcompat.app.AlertDialog
import androidx.appcompat.app.AppCompatActivity
import androidx.core.app.NotificationManagerCompat
import androidx.webkit.WebViewCompat
import androidx.webkit.WebViewFeature
import org.json.JSONObject

class MainActivity : AppCompatActivity() {

    companion object {
        private const val TRUSTED_ORIGIN = EncryptedCaptureQueue.APPROVED_WEB_ORIGIN
    }

    private lateinit var webView: WebView

    @SuppressLint("SetJavaScriptEnabled")
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        require(TRUSTED_ORIGIN.startsWith("https://") || UploadGate.isLocalTestApiUrl(TRUSTED_ORIGIN)) {
            "Unapproved web origin"
        }

        webView = WebView(this).apply {
            settings.javaScriptEnabled = true
            settings.domStorageEnabled = true
            settings.cacheMode = WebSettings.LOAD_DEFAULT
            webViewClient = object : WebViewClient() {
                override fun shouldOverrideUrlLoading(view: WebView?, request: WebResourceRequest?): Boolean {
                    val url = request?.url?.toString() ?: return true
                    return !isTrustedOrigin(url)
                }
            }
        }

        // Origin-scoped main-frame-only WebMessageListener (no addJavascriptInterface).
        if (WebViewFeature.isFeatureSupported(WebViewFeature.WEB_MESSAGE_LISTENER)) {
            WebViewCompat.addWebMessageListener(
                webView,
                "BachatBolNative",
                setOf(TRUSTED_ORIGIN)
            ) { _, message, sourceOrigin, isMainFrame, replyProxy ->
                if (!isMainFrame || sourceOrigin.toString() != TRUSTED_ORIGIN) {
                    return@addWebMessageListener
                }
                val req = runCatching { JSONObject(message.data ?: "{}") }.getOrNull()
                    ?: return@addWebMessageListener
                val reply = handleBridgeMessage(req)
                if (reply != null) {
                    replyProxy.postMessage(reply)
                }
            }
        }

        setContentView(webView)
        webView.loadUrl(TRUSTED_ORIGIN)
    }

    private fun isTrustedOrigin(url: String): Boolean {
        val uri = runCatching { Uri.parse(url) }.getOrNull() ?: return false
        val origin = "${uri.scheme?.lowercase()}://${uri.host?.lowercase()}${if (uri.port != -1) ":${uri.port}" else ""}"
        return origin == TRUSTED_ORIGIN
    }

    private fun handleBridgeMessage(req: JSONObject): String? {
        val ctx = applicationContext
        return when (req.optString("action")) {
            "getStatus" -> {
                val listenerEnabled = NotificationManagerCompat.getEnabledListenerPackages(ctx)
                    .contains(ctx.packageName)
                JSONObject().apply {
                    put("listenerEnabled", listenerEnabled)
                    put("consentGranted", EncryptedCaptureQueue.isConsentGranted(ctx))
                    put("pendingCount", EncryptedCaptureQueue.listPending(ctx).size)
                    put("conflictCount", EncryptedCaptureQueue.getConflictCount(ctx))
                    put("permanentErrorCount", EncryptedCaptureQueue.getPermanentErrorCount(ctx))
                    put("enabledApps", org.json.JSONArray(EncryptedCaptureQueue.getEnabledApps(ctx)))
                    put("lastCaptureAtMs", EncryptedCaptureQueue.getLastCaptureAtMs(ctx))
                }.toString()
            }
            "setAppEnabled" -> {
                val pkg = req.optString("packageName")
                val enabled = req.optBoolean("enabled", false)
                val isAllowlisted = `in`.bachatbol.parser.NotificationParser.ALLOWLIST.containsKey(pkg)
                EncryptedCaptureQueue.setAppEnabled(ctx, pkg, enabled, isAllowlisted)
                null
            }
            "setSession" -> {
                val token = req.optString("token").takeIf { it.isNotBlank() }
                val ownerId = req.optString("ownerId").takeIf { it.isNotBlank() }
                val isDemo = req.optBoolean("isDemo", false)
                EncryptedCaptureQueue.setSession(ctx, token, ownerId, isDemo)
                if (token != null && !isDemo) {
                    CaptureUploadWorker.enqueue(ctx)
                }
                null
            }
            "requestNativeNotificationConsent" -> {
                runOnUiThread {
                    AlertDialog.Builder(this@MainActivity)
                        .setTitle("Enable UPI notification capture?")
                        .setMessage("BachatBol parses payment alerts on this device and uploads only parsed transaction fields. OTPs and personal chats are dropped.")
                        .setPositiveButton("Allow") { _, _ ->
                            EncryptedCaptureQueue.setConsentGranted(ctx, true)
                        }
                        .setNegativeButton("Disable") { _, _ ->
                            EncryptedCaptureQueue.setConsentGranted(ctx, false)
                        }
                        .show()
                }
                null
            }
            "logout" -> {
                EncryptedCaptureQueue.logout(ctx)
                null
            }
            "flushQueue" -> {
                CaptureUploadWorker.enqueue(ctx)
                null
            }
            "openAppInfo" -> {
                startActivity(
                    Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS).apply {
                        data = Uri.fromParts("package", packageName, null)
                        addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                    }
                )
                null
            }
            "openNotificationAccess" -> {
                startActivity(
                    Intent(Settings.ACTION_NOTIFICATION_LISTENER_SETTINGS).apply {
                        addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                    }
                )
                null
            }
            else -> null
        }
    }
}
