# Sarvam Client (`agents/sarvam/`)

Single HTTP client for all Sarvam AI services used by BachatBol. Reads `SARVAM_API_KEY`
from the environment only and uses the `api-subscription-key` header.

## Models & Docs (verified 25 Dec 2026)

| Feature | Model ID | Limit | Official Docs |
|---|---|---|---|
| Bulbul TTS (implemented) | `bulbul:v4-flash` | 2,500 chars REST / 3,500 chars stream | https://docs.sarvam.ai/api-reference-docs/text-to-speech/convert |
| Saaras STT (scaffold) | `saaras:v4` | 30 s / 10 MB REST | https://docs.sarvam.ai/api-reference-docs/speech-to-text/transcribe |
| Mayura Translate (scaffold) | `mayura:v1` | 10 Indian languages + English | https://docs.sarvam.ai/api-reference-docs/text/translate-text |
| Sarvam 105B (scaffold) | `sarvam-105b` | 128K context, MoE reasoning | https://docs.sarvam.ai/api-reference-docs/chat/completions |
| Sarvam Prism (scaffold) | `sarvam-prism` | Fixed-choice probabilities | https://docs.sarvam.ai/api-reference-docs/models/sarvam-prism |
| Document AI (scaffold) | `sarvam-vision-v1` | Async job polling | https://docs.sarvam.ai/api-reference-docs/document-intelligence/overview |

## Safety & Cost Controls

- **Spending cap defaults to `0` paise.** Set `SARVAM_DAILY_CAP_PAISE` (integer paise) only after approval.
- Reservations happen atomically **before** outbound HTTP calls and are keyed by IST date (`Asia/Kolkata`).
- Failed calls (`402`, `429`, `503`, timeout, transport error) release their reservation.
- **Odia normalization:** `normalize_language_code` emits `od-IN` for standard REST APIs (`tts`, `stt`, `translate`, `llm`, `prism`, `document_ai`) and `or-IN` for `dictate` and `realtime_stt`. Unsupported codes fall back to `en-IN`.
- **Error mapping to contract `SpeechResponse.audio_error`:**
  - `SpendCapExceededError` → `SPEND_CAP_REACHED`
  - `RateLimitedError` (HTTP `429`) → `RATE_LIMITED`
  - `QuotaExhaustedError` (HTTP `402`), `ServiceUnavailableError` (`502`/`503`/`504`), `SarvamTimeoutError` → `SARVAM_UNAVAILABLE`

## Environment Variables

| Variable | Default | Purpose |
|---|---|---|
| `SARVAM_API_KEY` | unset (required for calls) | Sent as `api-subscription-key` header |
| `SARVAM_DAILY_CAP_PAISE` | `0` | Daily IST spend cap in integer paise |
| `SARVAM_BASE_URL` | `https://api.sarvam.ai` | Override for fake/local test servers |
| `SARVAM_TIMEOUT_S` | `15` | Per-request timeout in seconds |
| `SARVAM_MAX_RETRIES` | `2` | Retries on `429`, `502`/`503`/`504`, timeout |
| `SARVAM_TTS_MODEL` | `bulbul:v4-flash` | TTS model ID |
| `SARVAM_TTS_SPEAKER` | `shubh_enhi_ads` | Default v4-flash persona voice |

## Tests

No real Sarvam calls are made in tests. Run from repo root with Python 3.12:

```bash
python -m pytest agents/sarvam/tests -v
```
