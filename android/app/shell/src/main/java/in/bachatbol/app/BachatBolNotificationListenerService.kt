package `in`.bachatbol.app

import android.app.Notification
import android.os.Build
import android.service.notification.NotificationListenerService
import android.service.notification.StatusBarNotification
import `in`.bachatbol.parser.NotificationParser
import java.security.MessageDigest
import java.util.UUID

class BachatBolNotificationListenerService : NotificationListenerService() {

    override fun onNotificationPosted(sbn: StatusBarNotification?) {
        sbn ?: return
        val ctx = applicationContext
        if (!EncryptedCaptureQueue.isConsentGranted(ctx)) return

        val pkg = sbn.packageName ?: return
        if (!NotificationParser.ALLOWLIST.containsKey(pkg)) return

        val notification = sbn.notification ?: return
        val isGroupSummary = (notification.flags and Notification.FLAG_GROUP_SUMMARY) != 0
        if (isGroupSummary) return

        val isSensitive = if (Build.VERSION.SDK_INT >= 35) {
            (notification.flags and 0x00020000) != 0
        } else {
            false
        }

        val extras = notification.extras
        val title = extras?.getCharSequence(Notification.EXTRA_TITLE)?.toString()
        val text = extras?.getCharSequence(Notification.EXTRA_TEXT)?.toString()
        val bigText = extras?.getCharSequence(Notification.EXTRA_BIG_TEXT)?.toString()

        val dedupeBasis = "${sbn.key}|${sbn.postTime}|${sha256Hex("${title.orEmpty()}|${bigText ?: text.orEmpty()}")}"
        if (EncryptedCaptureQueue.isExactRetryAndRecord(ctx, dedupeBasis)) return

        val parsed = NotificationParser.parse(
            packageName = pkg,
            title = title,
            text = text,
            bigText = bigText,
            postTimeMs = sbn.postTime,
            nowMs = System.currentTimeMillis(),
            isGroupSummary = false,
            isSensitiveContent = isSensitive,
            sbnKey = sbn.key.orEmpty(),
            hmacSecret = EncryptedCaptureQueue.getHmacSecret(ctx)
        ) ?: return

        val deviceId = EncryptedCaptureQueue.getDeviceId(ctx)
        val payloadJson = parsed.toContractJson(deviceId)
        val idempotencyKey = UUID.randomUUID().toString()

        EncryptedCaptureQueue.enqueue(ctx, QueuedCapture(idempotencyKey, payloadJson))
        CaptureUploadWorker.enqueue(ctx)
    }

    private fun sha256Hex(value: String): String {
        val bytes = MessageDigest.getInstance("SHA-256").digest(value.toByteArray(Charsets.UTF_8))
        return bytes.joinToString("") { "%02x".format(it) }
    }
}
