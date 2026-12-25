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
- **Character-based TTS cost reservation:** Bulbul v4 Flash is Rs 2.00 per 1,000 characters (`200` paise/1k chars, per https://docs.sarvam.ai/api/getting-started/pricing.md). Each call reserves `ceil(len(text) * price_paise_per_1k_chars / 1000)` paise **before** outbound HTTP, keyed by IST date (`Asia/Kolkata`). A 2,500-char text reserves `500` paise.
- **Uncertain charges are kept:** On timeout or broken connection / transport error, the reservation is **not** released (Sarvam may have executed and billed the request), and the request is **not** retried. On explicit non-2xx HTTP errors (`402`, `429`, `502`/`503`/`504`, `500`), that attempt's reservation is released.
- **Bounded retries:** Defaults are `timeout_s=6` and `max_retries=1` (retries on `429` and `502`/`503`/`504` only, reserving fresh cost before each retry). HTTP `500` and `402` are **not** retried. If `Retry-After` exceeds `max_retry_wait_s` (`2.0` s default), the client fails fast without sleeping and preserves `retry_after_s`.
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
| `SARVAM_TIMEOUT_S` | `6` | Per-request timeout in seconds |
| `SARVAM_MAX_RETRIES` | `1` | Retries on `429` and `502`/`503`/`504` only |
| `SARVAM_MAX_RETRY_WAIT_S` | `2.0` | Max sleep on `Retry-After` before failing fast |
| `SARVAM_TTS_MODEL` | `bulbul:v4-flash` | TTS model ID |
| `SARVAM_TTS_SPEAKER` | `shubh_enhi_ads` | Default v4-flash persona voice |
| `SARVAM_TTS_PRICE_PAISE_PER_1K_CHARS` | `200` | Pricing rate (paise per 1,000 chars) |

## Tests

No real Sarvam calls are made in tests. Run from repo root with Python 3.12:

```bash
python -m pytest agents/sarvam/tests -v
```
