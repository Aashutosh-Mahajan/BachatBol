package `in`.bachatbol.app

import android.annotation.SuppressLint
import android.content.Intent
import android.net.Uri
import android.os.Bundle
import android.provider.Settings
import android.webkit.JavascriptInterface
import android.webkit.WebSettings
import android.webkit.WebView
import android.webkit.WebViewClient
import androidx.appcompat.app.AppCompatActivity
import androidx.core.app.NotificationManagerCompat
import org.json.JSONObject

class MainActivity : AppCompatActivity() {

    private lateinit var webView: WebView

    @SuppressLint("SetJavaScriptEnabled")
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)

        webView = WebView(this).apply {
            settings.javaScriptEnabled = true
            settings.domStorageEnabled = true
            settings.cacheMode = WebSettings.LOAD_DEFAULT
            webViewClient = WebViewClient()
            addJavascriptInterface(BachatBolNativeBridge(), "BachatBolNative")
        }
        setContentView(webView)
        webView.loadUrl(EncryptedCaptureQueue.getWebUrl(applicationContext))
    }

    inner class BachatBolNativeBridge {
        @JavascriptInterface
        fun getStatusJson(): String {
            val ctx = applicationContext
            val listenerEnabled = NotificationManagerCompat.getEnabledListenerPackages(ctx)
                .contains(ctx.packageName)
            return JSONObject().apply {
                put("listenerEnabled", listenerEnabled)
                put("consentGranted", EncryptedCaptureQueue.isConsentGranted(ctx))
                put("pendingCount", EncryptedCaptureQueue.listPending(ctx).size)
                put("lastCaptureAtMs", EncryptedCaptureQueue.getLastCaptureAtMs(ctx))
            }.toString()
        }

        @JavascriptInterface
        fun setAuthToken(token: String?) {
            EncryptedCaptureQueue.setAuthToken(applicationContext, token)
            if (!token.isNullOrBlank()) {
                CaptureUploadWorker.enqueue(applicationContext)
            }
        }

        @JavascriptInterface
        fun setApiBaseUrl(url: String) {
            EncryptedCaptureQueue.setApiBaseUrl(applicationContext, url)
        }

        @JavascriptInterface
        fun setNotificationConsent(granted: Boolean) {
            EncryptedCaptureQueue.setConsentGranted(applicationContext, granted)
        }

        @JavascriptInterface
        fun logout() {
            EncryptedCaptureQueue.logout(applicationContext)
        }

        @JavascriptInterface
        fun flushQueue() {
            CaptureUploadWorker.enqueue(applicationContext)
        }

        @JavascriptInterface
        fun openAppInfo() {
            val intent = Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS).apply {
                data = Uri.fromParts("package", packageName, null)
                addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            }
            startActivity(intent)
        }

        @JavascriptInterface
        fun openNotificationAccess() {
            val intent = Intent(Settings.ACTION_NOTIFICATION_LISTENER_SETTINGS).apply {
                addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            }
            startActivity(intent)
        }
    }
}
