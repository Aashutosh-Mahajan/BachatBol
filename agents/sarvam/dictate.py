"""Sarvam Dictate client (`POST /v2/dictate`) for spoken questions.

Scope: ONLY for asking questions naturally (saving a spend stays on Saaras).
Privacy: audio bytes are NEVER stored or logged.
Money safety: the cleaned question (`text`) is shown for the user to confirm
and press Ask; prices are extracted in code from `text` and cross-checked
against the raw `transcript`. If the two disagree on the amount, `amount_unsure`
is set to True so the UI asks the user to confirm/type the amount.

Pricing (docs.sarvam.ai, 25 Dec 2026): Rs 0.50 / min (50 paise / min).
Max clip length: 30 seconds, 10,000,000 bytes.
Max vocabulary entries: 50 user shop names.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import json
import math
import time
from typing import Any, Callable, Optional, Sequence

import httpx

from .client import SarvamConfig, _extract_error_message, _parse_retry_after
from .models import (
    InvalidInputError,
    MissingApiKeyError,
    QuotaExhaustedError,
    RateLimitedError,
    SarvamError,
    SarvamTimeoutError,
    ServiceUnavailableError,
    normalize_language_code,
)
from .spend_cap import InMemorySpendCapStore, SpendCapStore

DICTATE_PATH = "/v2/dictate"
DICTATE_MAX_SECONDS = 30.0
DICTATE_MAX_BYTES = 10_000_000
DICTATE_MAX_VOCABULARY = 50
DICTATE_PRICE_PAISE_PER_MIN = 50
DICTATE_MAX_RESERVE_PAISE = math.ceil((DICTATE_MAX_SECONDS * DICTATE_PRICE_PAISE_PER_MIN) / 60)

ALLOWED_DICTATE_MIME_TYPES: frozenset[str] = frozenset({
    "audio/wav",
    "audio/x-wav",
    "audio/mpeg",
    "audio/mp3",
    "audio/aac",
    "audio/aiff",
    "audio/ogg",
    "audio/opus",
    "audio/flac",
    "audio/mp4",
    "audio/m4a",
    "audio/x-m4a",
    "audio/amr",
    "audio/x-ms-wma",
    "audio/webm",
})

_EXT_FOR_MIME: dict[str, str] = {
    "audio/wav": "wav",
    "audio/x-wav": "wav",
    "audio/mpeg": "mp3",
    "audio/mp3": "mp3",
    "audio/aac": "aac",
    "audio/aiff": "aiff",
    "audio/ogg": "ogg",
    "audio/opus": "opus",
    "audio/flac": "flac",
    "audio/mp4": "mp4",
    "audio/m4a": "m4a",
    "audio/x-m4a": "m4a",
    "audio/amr": "amr",
    "audio/x-ms-wma": "wma",
    "audio/webm": "webm",
}

def estimate_dictate_cost_paise(duration_s: float) -> int:
    """Return ceil(duration_s * 50 / 60) in integer paise."""
    if duration_s <= 0:
        return 0
    return math.ceil((duration_s * DICTATE_PRICE_PAISE_PER_MIN) / 60)


def _safe_duration_s(raw: Any) -> float:
    """Return finite positive float duration, or 0.0 for any invalid/non-finite value."""
    if isinstance(raw, bool):
        return 0.0
    if isinstance(raw, (int, float)):
        val = float(raw)
        return val if math.isfinite(val) and val > 0 else 0.0
    if isinstance(raw, str):
        try:
            val = float(raw.strip())
        except (ValueError, OverflowError):
            return 0.0
        return val if math.isfinite(val) and val > 0 else 0.0
    return 0.0


def _load_real_price_extractor() -> Optional[Callable[[str], Optional[int]]]:
    """Load the canonical price extractor from agents.team.tools, or return None."""
    try:
        from agents.team.tools import extract_price_from_question  # type: ignore[import-not-found]
        return extract_price_from_question
    except Exception:
        return None


def _build_vocabulary_entries(shop_names: Optional[Sequence[str]]) -> list[dict[str, str]]:
    """Trim, deduplicate, and cap user shop names at 50 entries."""
    if not shop_names:
        return []
    seen: set[str] = set()
    entries: list[dict[str, str]] = []
    for name in shop_names:
        cleaned = (name or "").strip()
        if not cleaned or len(cleaned) > 100:
            continue
        key = cleaned.lower()
        if key in seen:
            continue
        seen.add(key)
        entries.append({"word": cleaned})
        if len(entries) >= DICTATE_MAX_VOCABULARY:
            break
    return entries


@dataclass(frozen=True)
class DictateQuestionResult:
    """Result from POST /v2/dictate ready for user confirmation before Ask."""

    text: str
    transcript: str
    language_code: Optional[str]
    request_id: Optional[str]
    model: str
    degraded: Optional[str]
    audio_duration_s: float
    extracted_price_paise: Optional[int]
    transcript_price_paise: Optional[int]
    amount_unsure: bool
    silence: bool
    requires_confirmation: bool = True
    corrections: list[dict[str, Any]] = field(default_factory=list)


class DictateClient:
    """Client for Sarvam Dictate clip endpoint (`POST /v2/dictate`)."""

    def __init__(
        self,
        config: Optional[SarvamConfig] = None,
        *,
        spend_cap: Optional[SpendCapStore] = None,
        transport: Optional[httpx.BaseTransport] = None,
        sleep_fn: Callable[[float], None] = time.sleep,
        price_extractor: Optional[Callable[[str], Optional[int]]] = None,
    ) -> None:
        self.config = config or SarvamConfig.from_env()
        self.spend_cap = spend_cap or InMemorySpendCapStore(daily_cap_paise=0)
        self._sleep = sleep_fn
        self._extract_price = price_extractor
        self._http = httpx.Client(
            base_url=self.config.base_url.rstrip("/"),
            timeout=self.config.timeout_s,
            transport=transport,
        )

    def close(self) -> None:
        self._http.close()

    def __enter__(self) -> DictateClient:
        return self

    def __exit__(self, *args: object) -> None:
        self.close()

    def _require_api_key(self) -> str:
        key = self.config.api_key
        if not key:
            raise MissingApiKeyError("SARVAM_API_KEY is not set in environment")
        return key

    def dictate_question(
        self,
        audio_bytes: bytes,
        mime_type: str,
        *,
        language_code: Optional[str] = None,
        duration_s: Optional[float] = None,
        vocabulary: Optional[Sequence[str]] = None,
        mode: Optional[str] = "codemix",
        model: Optional[str] = None,
    ) -> DictateQuestionResult:
        """Send a <=30s audio clip to POST /v2/dictate for asking a question.

        Never stores or logs audio bytes. Reserves spend before each attempt.
        """
        if not audio_bytes:
            raise InvalidInputError("Audio clip is empty")
        if len(audio_bytes) > DICTATE_MAX_BYTES:
            raise InvalidInputError(f"Audio clip exceeds {DICTATE_MAX_BYTES} bytes")
        if duration_s is not None and duration_s > DICTATE_MAX_SECONDS:
            raise InvalidInputError(f"Audio clip exceeds {int(DICTATE_MAX_SECONDS)} seconds")

        base_mime = (mime_type or "").split(";", 1)[0].strip().lower()
        if base_mime not in ALLOWED_DICTATE_MIME_TYPES:
            raise InvalidInputError(f"Unsupported audio MIME type: {base_mime or 'unknown'}")

        api_key = self._require_api_key()
        reserve_paise = (
            estimate_dictate_cost_paise(duration_s)
            if duration_s is not None and duration_s > 0
            else DICTATE_MAX_RESERVE_PAISE
        )

        # Build multipart form fields (never send null or empty strings).
        form_data: dict[str, str] = {}
        if language_code:
            form_data["language_code"] = normalize_language_code(language_code, service="dictate")
        if mode:
            form_data["mode"] = mode
        if model:
            form_data["model"] = model
        vocab_entries = _build_vocabulary_entries(vocabulary)
        if vocab_entries:
            form_data["vocabulary"] = json.dumps(vocab_entries, ensure_ascii=False)

        ext = _EXT_FOR_MIME[base_mime]
        files = {"file": (f"question.{ext}", audio_bytes, base_mime)}
        headers = {"api-subscription-key": api_key}

        last_error: Optional[SarvamError] = None
        for attempt in range(self.config.max_retries + 1):
            # Reserve BEFORE each outbound HTTP attempt leaves this process.
            reservation = self.spend_cap.reserve(reserve_paise, purpose="dictate")
            try:
                response = self._http.post(
                    DICTATE_PATH,
                    headers=headers,
                    data=form_data,
                    files=files,
                )
            except httpx.TimeoutException as exc:
                # Uncertain outcome: keep reservation, do not retry timeout.
                raise SarvamTimeoutError(
                    f"Sarvam Dictate timed out: {type(exc).__name__}"
                ) from exc
            except httpx.HTTPError as exc:
                raise ServiceUnavailableError(
                    f"Sarvam Dictate transport error: {type(exc).__name__}",
                    status_code=None,
                ) from exc

            req_id = response.headers.get("x-request-id")
            if 200 <= response.status_code < 300:
                try:
                    payload = response.json()
                except ValueError as exc:
                    raise SarvamError(
                        "Sarvam Dictate returned invalid JSON",
                        status_code=response.status_code,
                        retryable=False,
                        request_id=req_id,
                    ) from exc
                if not isinstance(payload, dict):
                    raise SarvamError(
                        "Sarvam Dictate returned unexpected JSON payload",
                        status_code=response.status_code,
                        retryable=False,
                        request_id=req_id,
                    )

                usage = payload.get("usage") if isinstance(payload.get("usage"), dict) else {}
                reported_duration = _safe_duration_s(usage.get("audio_duration_s"))
                degraded = payload.get("degraded")
                # Per docs: degraded clips are not billed.
                actual_paise = (
                    0
                    if degraded is not None
                    else (estimate_dictate_cost_paise(reported_duration) if reported_duration > 0 else reserve_paise)
                )
                self.spend_cap.settle(reservation, actual_paise)

                cleaned_text = str(payload.get("text") or "").strip()
                raw_transcript = str(payload.get("transcript") or "").strip()
                silence = (cleaned_text == "" and raw_transcript == "")

                text_price: Optional[int] = None
                transcript_price: Optional[int] = None
                extractor_failed = False

                if not silence:
                    extractor = self._extract_price or _load_real_price_extractor()
                    if extractor is None:
                        extractor_failed = True
                    else:
                        try:
                            text_price = extractor(cleaned_text) if cleaned_text else None
                            transcript_price = extractor(raw_transcript) if raw_transcript else None
                        except Exception:
                            text_price = None
                            transcript_price = None
                            extractor_failed = True

                empty_text_with_transcript = (not silence and cleaned_text == "" and raw_transcript != "")
                degraded_with_amount = (degraded is not None and (text_price is not None or transcript_price is not None))
                amount_unsure = (
                    extractor_failed
                    or empty_text_with_transcript
                    or degraded_with_amount
                    or (text_price != transcript_price)
                )

                raw_corr = payload.get("corrections")
                corrections = [c for c in raw_corr if isinstance(c, dict)] if isinstance(raw_corr, list) else []

                return DictateQuestionResult(
                    text=cleaned_text,
                    transcript=raw_transcript,
                    language_code=payload.get("language_code"),
                    request_id=payload.get("request_id") or req_id,
                    model=str(payload.get("model") or "dictate-v1"),
                    degraded=degraded,
                    audio_duration_s=reported_duration,
                    extracted_price_paise=text_price,
                    transcript_price_paise=transcript_price,
                    amount_unsure=amount_unsure,
                    silence=silence,
                    requires_confirmation=True,
                    corrections=corrections,
                )

            # Explicit non-2xx HTTP error: release this attempt's reservation.
            self.spend_cap.release(reservation)

            if response.status_code == 402:
                raise QuotaExhaustedError(
                    _extract_error_message(response, "Sarvam quota exhausted (402)"),
                    request_id=req_id,
                )
            if response.status_code == 429:
                retry_after = _parse_retry_after(response.headers.get("retry-after"))
                last_error = RateLimitedError(
                    _extract_error_message(response, "Sarvam rate limit exceeded (429)"),
                    retry_after_s=retry_after,
                    request_id=req_id,
                )
                if retry_after is not None and retry_after > self.config.max_retry_wait_s:
                    raise last_error
            elif response.status_code in (502, 503, 504):
                retry_after = _parse_retry_after(response.headers.get("retry-after"))
                last_error = ServiceUnavailableError(
                    _extract_error_message(response, f"Sarvam Dictate unavailable ({response.status_code})"),
                    status_code=response.status_code,
                    retry_after_s=retry_after,
                    request_id=req_id,
                )
                if retry_after is not None and retry_after > self.config.max_retry_wait_s:
                    raise last_error
            else:
                raise SarvamError(
                    _extract_error_message(response, f"Sarvam Dictate error ({response.status_code})"),
                    status_code=response.status_code,
                    retryable=False,
                    request_id=req_id,
                )

            if attempt < self.config.max_retries:
                delay = (
                    float(last_error.retry_after_s)
                    if last_error.retry_after_s is not None
                    else self.config.backoff_base_s * (2 ** attempt)
                )
                self._sleep(min(delay, self.config.max_retry_wait_s))

        assert last_error is not None
        raise last_error
