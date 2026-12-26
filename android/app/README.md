# BachatBol Android Shell (`android/app` + `android/parser`)

- **`android/parser/`**: Pure Kotlin JVM UPI/SMS/Bank notification parser (`NotificationParser`) emitting the exact 21-field `CaptureNotification` JSON from `contracts/models.py`, with keyed HMAC-SHA256 fingerprints.
- **`android/app/`**: Android `NotificationListenerService` + `EncryptedSharedPreferences` (AES256-GCM) offline queue + `WorkManager` uploader (`POST /captures/notification` with `Authorization: Bearer` and UUID `Idempotency-Key`) + `BootAndUpdateReceiver` + WebView shell (`BachatBolNative` JS bridge).

**State:** the current build opens the web app and asks only for internet access. Payment alerts are switched off:
the manifest does not declare the alert listener and `ALLOW_REMOTE_CAPTURE_UPLOADS` is `false`.
It has not been tried on a phone yet.

## Build & Test

```bash
# Pure Kotlin parser tests (E2 + contract JSON)
JAVA_HOME=$(/usr/libexec/java_home -v 17) gradle -p android/parser test

# Android shell APK
JAVA_HOME=$(/usr/libexec/java_home -v 17) gradle -p android/app :shell:assembleDebug
```
