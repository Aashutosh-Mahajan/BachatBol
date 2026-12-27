# BachatBol Android Shell (`android/app` + `android/parser`)

- **`android/parser/`**: Pure Kotlin JVM UPI/SMS/Bank notification parser (`NotificationParser`) emitting the exact 21-field `CaptureNotification` JSON from `contracts/models.py`, with keyed HMAC-SHA256 fingerprints.
- **`android/app/`**: Android `NotificationListenerService` + `EncryptedSharedPreferences` (AES256-GCM) offline queue + `WorkManager` uploader (`POST /captures/notification` with `Authorization: Bearer` and UUID `Idempotency-Key`) + `BootAndUpdateReceiver` + WebView shell (`BachatBolNative` JS bridge).

**State:** the current build (`versionCode 3`) opens the web app and asks for internet access, network state, and microphone access (`RECORD_AUDIO` + `MODIFY_AUDIO_SETTINGS`, hardware not required) only when the trusted origin requests audio capture. Images and PDFs use Android's system file picker with no storage permission. Payment alerts are off unless the build asks for them with `-Pbachatbol.alerts=true` (see below): without it the manifest has no alert listener and `ALLOW_REMOTE_CAPTURE_UPLOADS` is `false`. Alerts have not been checked on a real phone yet. Demo and launch were checked on an S20 FE.

## Build & Test

```bash
# Pure Kotlin parser tests (E2 + contract JSON)
JAVA_HOME=$(/usr/libexec/java_home -v 17) gradle -p android/parser test

# Android shell APK
JAVA_HOME=$(/usr/libexec/java_home -v 17) gradle -p android/app :shell:assembleDebug
```

A build with payment alerts needs the address of the API. It uploads over HTTPS only, and only after the person agrees in the app:

```bash
gradle -p android/app :shell:assembleRelease -Pbachatbol.alerts=true -Pbachatbol.apiBaseUrl=https://your-api.example
```

Alerts in Hindi, Tamil, Bengali, Telugu, Kannada, Malayalam, Marathi, Gujarati, Punjabi and Odia are recognised by debit and credit words only. They always go to Review, because banks do not publish these formats and the tests use invented samples.
