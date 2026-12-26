package `in`.bachatbol.app

import android.Manifest
import android.annotation.SuppressLint
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Bundle
import android.provider.Settings
import android.view.View
import android.view.ViewGroup
import android.webkit.PermissionRequest
import android.webkit.RenderProcessGoneDetail
import android.webkit.ValueCallback
import android.webkit.WebChromeClient
import android.webkit.WebResourceError
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebSettings
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.FrameLayout
import android.widget.TextView
import androidx.activity.OnBackPressedCallback
import androidx.activity.result.contract.ActivityResultContracts
import androidx.appcompat.app.AlertDialog
import androidx.appcompat.app.AppCompatActivity
import androidx.core.app.NotificationManagerCompat
import androidx.core.content.ContextCompat
import androidx.core.view.ViewCompat
import androidx.core.view.WindowCompat
import androidx.core.view.WindowInsetsCompat
import androidx.webkit.WebViewCompat
import androidx.webkit.WebViewFeature
import org.json.JSONObject

class MainActivity : AppCompatActivity() {

    companion object {
        private const val TRUSTED_ORIGIN = EncryptedCaptureQueue.APPROVED_WEB_ORIGIN
    }

    private lateinit var webView: WebView
    private lateinit var offline: View
    private var loadFailed = false
    private var pageMissing = false
    private var pendingAudioRequest: PermissionRequest? = null
    private var filePathCallback: ValueCallback<Array<Uri>>? = null

    private val recordAudioLauncher = registerForActivityResult(
        ActivityResultContracts.RequestPermission()
    ) { granted ->
        val req = pendingAudioRequest
        pendingAudioRequest = null
        if (req == null) return@registerForActivityResult
        if (granted) {
            req.grant(arrayOf(PermissionRequest.RESOURCE_AUDIO_CAPTURE))
        } else {
            req.deny()
        }
    }

    private val fileChooserLauncher = registerForActivityResult(
        ActivityResultContracts.StartActivityForResult()
    ) { result ->
        val callback = filePathCallback
        filePathCallback = null
        if (callback == null) return@registerForActivityResult
        val uris = if (result.resultCode == RESULT_OK) {
            WebChromeClient.FileChooserParams.parseResult(result.resultCode, result.data)
        } else {
            null
        }
        callback.onReceiveValue(uris)
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        require(TRUSTED_ORIGIN.startsWith("https://") || UploadGate.isLocalTestApiUrl(TRUSTED_ORIGIN)) {
            "Unapproved web origin"
        }
        setContentView(R.layout.main)
        offline = findViewById(R.id.offline)
        val root = findViewById<View>(R.id.root)
        ViewCompat.setOnApplyWindowInsetsListener(root) { view, insets ->
            val bars = insets.getInsets(
                WindowInsetsCompat.Type.systemBars() or WindowInsetsCompat.Type.displayCutout() or
                    WindowInsetsCompat.Type.ime()
            )
            view.setPadding(bars.left, bars.top, bars.right, bars.bottom)
            WindowInsetsCompat.CONSUMED
        }
        WindowCompat.setDecorFitsSystemWindows(window, false)
        WindowCompat.getInsetsController(window, root).apply {
            isAppearanceLightStatusBars = false
            isAppearanceLightNavigationBars = false
        }

        webView = createWebView()
        findViewById<FrameLayout>(R.id.web).addView(webView)
        findViewById<View>(R.id.retry).setOnClickListener { retry() }

        onBackPressedDispatcher.addCallback(this, object : OnBackPressedCallback(true) {
            override fun handleOnBackPressed() {
                if (offline.visibility != View.VISIBLE && webView.canGoBack()) webView.goBack() else moveTaskToBack(true)
            }
        })

        if (savedInstanceState == null || webView.restoreState(savedInstanceState) == null) {
            webView.loadUrl(TRUSTED_ORIGIN)
        }
    }

    override fun onSaveInstanceState(outState: Bundle) {
        super.onSaveInstanceState(outState)
        webView.saveState(outState)
    }

    override fun onDestroy() {
        pendingAudioRequest?.deny()
        pendingAudioRequest = null
        filePathCallback?.onReceiveValue(null)
        filePathCallback = null
        (webView.parent as? ViewGroup)?.removeView(webView)
        webView.destroy()
        super.onDestroy()
    }

    private fun showFailure(title: Int, text: Int) {
        loadFailed = true
        findViewById<TextView>(R.id.fail_title).setText(title)
        findViewById<TextView>(R.id.fail_text).setText(text)
        offline.visibility = View.VISIBLE
        // Otherwise a screen reader also reads the raw error page behind the message.
        webView.visibility = View.INVISIBLE
    }

    private fun retry() {
        loadFailed = false
        // A page that is not there will not come back, so start again from the first page.
        val restart = pageMissing || webView.url.isNullOrBlank() || webView.url == "about:blank"
        pageMissing = false
        if (restart) webView.loadUrl(TRUSTED_ORIGIN) else webView.reload()
    }

    @SuppressLint("SetJavaScriptEnabled")
    private fun createWebView() = WebView(this).apply {
        setBackgroundColor(getColor(R.color.bg))
        settings.javaScriptEnabled = true
        settings.domStorageEnabled = true
        settings.cacheMode = WebSettings.LOAD_DEFAULT
        settings.allowFileAccess = false
        settings.allowContentAccess = false
        // Spoken answers start after a network call, so the tap that asked for them no longer counts.
        settings.mediaPlaybackRequiresUserGesture = false
        webChromeClient = object : WebChromeClient() {
            override fun onPermissionRequest(request: PermissionRequest) {
                val origin = request.origin?.toString()
                val wantsOnlyAudio = WebPermissionPolicy.isTrustedAudioOnlyRequest(
                    origin = origin,
                    trustedOrigin = TRUSTED_ORIGIN,
                    resources = request.resources?.toList().orEmpty()
                )
                if (!wantsOnlyAudio) {
                    request.deny()
                    return
                }
                val hasRecordAudio = ContextCompat.checkSelfPermission(
                    this@MainActivity,
                    Manifest.permission.RECORD_AUDIO
                ) == PackageManager.PERMISSION_GRANTED
                if (hasRecordAudio) {
                    request.grant(arrayOf(PermissionRequest.RESOURCE_AUDIO_CAPTURE))
                    return
                }
                pendingAudioRequest?.deny()
                pendingAudioRequest = request
                recordAudioLauncher.launch(Manifest.permission.RECORD_AUDIO)
            }

            override fun onPermissionRequestCanceled(request: PermissionRequest?) {
                if (pendingAudioRequest === request) {
                    pendingAudioRequest = null
                }
            }

            override fun onShowFileChooser(
                webView: WebView?,
                callback: ValueCallback<Array<Uri>>?,
                params: FileChooserParams?
            ): Boolean {
                // Cancel any prior dangling callback so the web file input never gets stuck.
                filePathCallback?.onReceiveValue(null)
                filePathCallback = callback ?: return false
                val intent = Intent(Intent.ACTION_GET_CONTENT).apply {
                    addCategory(Intent.CATEGORY_OPENABLE)
                    type = "*/*"
                    putExtra(Intent.EXTRA_MIME_TYPES, WebPermissionPolicy.ALLOWED_PICKER_MIMES)
                }
                return try {
                    fileChooserLauncher.launch(intent)
                    true
                } catch (_: Exception) {
                    // Already answered the callback with null; returning true stops WebView from answering it twice.
                    filePathCallback?.onReceiveValue(null)
                    filePathCallback = null
                    true
                }
            }
        }
        webViewClient = object : WebViewClient() {
            override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest): Boolean {
                if (isTrustedOrigin(request.url.toString())) return false
                if (request.isForMainFrame && request.hasGesture() && request.url.scheme == "https") {
                    runCatching { startActivity(Intent(Intent.ACTION_VIEW, request.url)) }
                }
                return true
            }

            override fun onReceivedError(view: WebView, request: WebResourceRequest, error: WebResourceError) {
                if (!request.isForMainFrame) return
                showFailure(R.string.offline_title, R.string.offline_text)
            }

            override fun onReceivedHttpError(view: WebView, request: WebResourceRequest, response: WebResourceResponse) {
                if (!request.isForMainFrame) return
                pageMissing = response.statusCode in 400..499
                showFailure(R.string.server_title, R.string.server_text)
            }

            override fun onPageFinished(view: WebView, url: String?) {
                if (loadFailed) return
                offline.visibility = View.GONE
                view.visibility = View.VISIBLE
            }

            override fun onRenderProcessGone(view: WebView, detail: RenderProcessGoneDetail): Boolean {
                // Android stopped the page, usually to free memory. Start it again instead of crashing.
                recreate()
                return true
            }
        }
        if (BuildConfig.ALERTS_ENABLED) addBridge(this)
    }

    /** Origin-scoped and main-frame only (no addJavascriptInterface). */
    private fun addBridge(webView: WebView) {
        if (!WebViewFeature.isFeatureSupported(WebViewFeature.WEB_MESSAGE_LISTENER)) return
        WebViewCompat.addWebMessageListener(
            webView,
            "BachatBolNative",
            setOf(TRUSTED_ORIGIN)
        ) { _, message, sourceOrigin, isMainFrame, replyProxy ->
            if (!isMainFrame || sourceOrigin.toString() != TRUSTED_ORIGIN) return@addWebMessageListener
            val req = runCatching { JSONObject(message.data ?: "{}") }.getOrNull()
                ?: return@addWebMessageListener
            handleBridgeMessage(req)?.let(replyProxy::postMessage)
        }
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
