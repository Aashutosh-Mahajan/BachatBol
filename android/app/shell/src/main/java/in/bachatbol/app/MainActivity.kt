package `in`.bachatbol.app

import android.annotation.SuppressLint
import android.content.Intent
import android.net.Uri
import android.os.Bundle
import android.provider.Settings
import android.webkit.JavascriptInterface
import android.webkit.WebResourceRequest
import android.webkit.WebSettings
import android.webkit.WebView
import android.webkit.WebViewClient
import androidx.appcompat.app.AlertDialog
import androidx.appcompat.app.AppCompatActivity
import androidx.core.app.NotificationManagerCompat
import org.json.JSONObject

class MainActivity : AppCompatActivity() {

    companion object {
        private const val TRUSTED_ORIGIN = "https://bachatbol.vercel.app"
    }

    private lateinit var webView: WebView
    @Volatile
    private var currentOriginTrusted: Boolean = false

    @SuppressLint("SetJavaScriptEnabled")
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)

        webView = WebView(this).apply {
            settings.javaScriptEnabled = true
            settings.domStorageEnabled = true
            settings.cacheMode = WebSettings.LOAD_DEFAULT
            webViewClient = object : WebViewClient() {
                override fun shouldOverrideUrlLoading(view: WebView?, request: WebResourceRequest?): Boolean {
                    val url = request?.url?.toString() ?: return true
                    return !isTrustedOrigin(url)
                }

                override fun onPageStarted(view: WebView?, url: String?, favicon: android.graphics.Bitmap?) {
                    currentOriginTrusted = url != null && isTrustedOrigin(url)
                    super.onPageStarted(view, url, favicon)
                }
            }
            addJavascriptInterface(BachatBolNativeBridge(), "BachatBolNative")
        }
        setContentView(webView)
        webView.loadUrl(TRUSTED_ORIGIN)
    }

    private fun isTrustedOrigin(url: String): Boolean {
        val uri = runCatching { Uri.parse(url) }.getOrNull() ?: return false
        val origin = "${uri.scheme?.lowercase()}://${uri.host?.lowercase()}${if (uri.port != -1) ":${uri.port}" else ""}"
        return origin == TRUSTED_ORIGIN
    }

    inner class BachatBolNativeBridge {
        @JavascriptInterface
        fun getStatusJson(): String {
            if (!currentOriginTrusted) return "{}"
            val ctx = applicationContext
            val listenerEnabled = NotificationManagerCompat.getEnabledListenerPackages(ctx)
                .contains(ctx.packageName)
            return JSONObject().apply {
                put("listenerEnabled", listenerEnabled)
                put("consentGranted", EncryptedCaptureQueue.isConsentGranted(ctx))
                put("pendingCount", EncryptedCaptureQueue.listPending(ctx).size)
                put("conflictCount", EncryptedCaptureQueue.getConflictCount(ctx))
                put("permanentErrorCount", EncryptedCaptureQueue.getPermanentErrorCount(ctx))
                put("lastCaptureAtMs", EncryptedCaptureQueue.getLastCaptureAtMs(ctx))
            }.toString()
        }

        @JavascriptInterface
        fun setSession(token: String?, ownerId: String?, isDemo: Boolean) {
            if (!currentOriginTrusted) return
            EncryptedCaptureQueue.setSession(applicationContext, token, ownerId, isDemo)
            if (!token.isNullOrBlank() && !isDemo) {
                CaptureUploadWorker.enqueue(applicationContext)
            }
        }

        @JavascriptInterface
        fun requestNativeNotificationConsent() {
            if (!currentOriginTrusted) return
            runOnUiThread {
                AlertDialog.Builder(this@MainActivity)
                    .setTitle("Enable UPI notification capture?")
                    .setMessage("BachatBol parses payment alerts on this device and uploads only parsed transaction fields. OTPs and personal chats are dropped.")
                    .setPositiveButton("Allow") { _, _ ->
                        EncryptedCaptureQueue.setConsentGranted(applicationContext, true)
                    }
                    .setNegativeButton("Disable") { _, _ ->
                        EncryptedCaptureQueue.setConsentGranted(applicationContext, false)
                    }
                    .show()
            }
        }

        @JavascriptInterface
        fun logout() {
            if (!currentOriginTrusted) return
            EncryptedCaptureQueue.logout(applicationContext)
        }

        @JavascriptInterface
        fun flushQueue() {
            if (!currentOriginTrusted) return
            CaptureUploadWorker.enqueue(applicationContext)
        }

        @JavascriptInterface
        fun openAppInfo() {
            if (!currentOriginTrusted) return
            val intent = Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS).apply {
                data = Uri.fromParts("package", packageName, null)
                addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            }
            startActivity(intent)
        }

        @JavascriptInterface
        fun openNotificationAccess() {
            if (!currentOriginTrusted) return
            val intent = Intent(Settings.ACTION_NOTIFICATION_LISTENER_SETTINGS).apply {
                addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            }
            startActivity(intent)
        }
    }
}
