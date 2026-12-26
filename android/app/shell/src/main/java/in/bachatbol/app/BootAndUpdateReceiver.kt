package `in`.bachatbol.app

import android.content.BroadcastReceiver
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.service.notification.NotificationListenerService

class BootAndUpdateReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent?) {
        val action = intent?.action ?: return
        if (action == Intent.ACTION_BOOT_COMPLETED || action == Intent.ACTION_MY_PACKAGE_REPLACED) {
            runCatching {
                NotificationListenerService.requestRebind(
                    ComponentName(context, BachatBolNotificationListenerService::class.java)
                )
            }
            if (EncryptedCaptureQueue.listPending(context).isNotEmpty()) {
                CaptureUploadWorker.enqueue(context)
            }
        }
    }
}
