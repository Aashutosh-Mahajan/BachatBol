"""Confirmed Sarvam model IDs, API limits, Odia normalization, and typed errors."""
from __future__ import annotations

from typing import Literal, Optional

# Confirmed from docs.sarvam.ai (25 Dec 2026).
MODELS: dict[str, str] = {
    "tts": "bulbul:v4-flash",
    "tts_default_legacy": "bulbul:v3",
    "stt": "saaras:v4",
    "translate": "mayura:v1",
    "translate_22": "sarvam-translate:v1",
    "llm": "sarvam-105b",
    "llm_conversations": "sarvam-105b-conversations",
    "prism": "sarvam-prism",
    "embeddings": "embeddinggemma-2",
    "document_ai": "sarvam-vision-v1",
}

DOC_URLS: dict[str, str] = {
    "bulbul:v4-flash": "https://docs.sarvam.ai/api-reference-docs/text-to-speech/convert",
    "saaras:v4": "https://docs.sarvam.ai/api-reference-docs/speech-to-text/transcribe",
    "mayura:v1": "https://docs.sarvam.ai/api-reference-docs/text/translate-text",
    "sarvam-105b": "https://docs.sarvam.ai/api-reference-docs/chat/completions",
    "sarvam-prism": "https://docs.sarvam.ai/api-reference-docs/models/sarvam-prism",
    "sarvam-vision-v1": "https://docs.sarvam.ai/api-reference-docs/document-intelligence/overview",
}

# API operational limits (docs.sarvam.ai).
TTS_REST_MAX_CHARS = 2500
TTS_STREAM_MAX_CHARS = 3500
TRANSLATE_MAX_CHARS = 1000
STT_REST_MAX_SECONDS = 30
STT_REST_MAX_BYTES = 10_000_000
STT_ALLOWED_MIME_TYPES: frozenset[str] = frozenset({
    "audio/webm",
    "audio/mp4",
    "audio/x-m4a",
    "audio/m4a",
    "audio/wav",
    "audio/x-wav",
    "audio/wave",
    "audio/mpeg",
    "audio/mp3",
    "audio/ogg",
    "audio/opus",
    "audio/aac",
    "audio/flac",
    "audio/amr",
    "audio/x-ms-wma",
})
STT_ALLOWED_MODES: frozenset[str] = frozenset({
    "transcribe",
    "translate",
    "verbatim",
    "translit",
    "codemix",
})

SUPPORTED_LANGUAGES: frozenset[str] = frozenset({
    "en-IN", "hi-IN", "bn-IN", "ta-IN", "te-IN", "kn-IN",
    "ml-IN", "mr-IN", "gu-IN", "pa-IN", "od-IN",
})

ServiceKind = Literal["tts", "stt", "translate", "llm", "prism", "document_ai", "dictate", "realtime_stt"]

# Odia uses od-IN across standard Sarvam REST APIs (Bulbul, Saaras REST, Mayura),
# and or-IN in Dictate and realtime streaming speech APIs.
_OR_IN_SERVICES: frozenset[ServiceKind] = frozenset({"dictate", "realtime_stt"})


def normalize_language_code(language_code: str, service: ServiceKind = "tts") -> str:
    """Normalize BCP-47 language code for the target Sarvam service.

    - Handles Odia difference: ``od-IN`` for standard REST APIs, ``or-IN`` for
      ``dictate`` and ``realtime_stt``.
    - Unsupported languages fall back to ``en-IN``.
    """
    code = (language_code or "").strip()
    if code in ("od-IN", "or-IN"):
        return "or-IN" if service in _OR_IN_SERVICES else "od-IN"
    if code in SUPPORTED_LANGUAGES:
        return code
    return "en-IN"


ContractAudioError = Literal["SARVAM_UNAVAILABLE", "SPEND_CAP_REACHED", "RATE_LIMITED"]


class SarvamError(Exception):
    """Base error for all Sarvam client failures."""

    audio_error: ContractAudioError = "SARVAM_UNAVAILABLE"

    def __init__(
        self,
        message: str,
        *,
        status_code: Optional[int] = None,
        retryable: bool = False,
        retry_after_s: Optional[int] = None,
        request_id: Optional[str] = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.retryable = retryable
        self.retry_after_s = retry_after_s
        self.request_id = request_id


class MissingApiKeyError(SarvamError):
    """Raised when SARVAM_API_KEY is missing from the environment."""

    def __init__(self, message: str = "SARVAM_API_KEY is not set") -> None:
        super().__init__(message, status_code=None, retryable=False)


class InvalidInputError(SarvamError):
    """Raised before making an HTTP call when request inputs violate limits."""

    def __init__(self, message: str) -> None:
        super().__init__(message, status_code=None, retryable=False)


class SpendCapExceededError(SarvamError):
    """Raised before making an HTTP call when the daily spend cap would be exceeded."""

    audio_error: ContractAudioError = "SPEND_CAP_REACHED"

    def __init__(
        self,
        message: str,
        *,
        requested_paise: int,
        spent_paise: int,
        cap_paise: int,
        day_ist: str,
    ) -> None:
        super().__init__(message, status_code=429, retryable=False)
        self.requested_paise = requested_paise
        self.spent_paise = spent_paise
        self.cap_paise = cap_paise
        self.day_ist = day_ist


class QuotaExhaustedError(SarvamError):
    """HTTP 402 Insufficient Quota Error."""

    audio_error: ContractAudioError = "SARVAM_UNAVAILABLE"

    def __init__(self, message: str = "Sarvam quota exhausted (402)", **kwargs: object) -> None:
        super().__init__(message, status_code=402, retryable=False, **kwargs)  # type: ignore[arg-type]


class RateLimitedError(SarvamError):
    """HTTP 429 Too Many Requests."""

    audio_error: ContractAudioError = "RATE_LIMITED"

    def __init__(self, message: str = "Sarvam rate limit exceeded (429)", **kwargs: object) -> None:
        super().__init__(message, status_code=429, retryable=True, **kwargs)  # type: ignore[arg-type]


class ServiceUnavailableError(SarvamError):
    """HTTP 502/503/504 upstream service failure."""

    audio_error: ContractAudioError = "SARVAM_UNAVAILABLE"

    def __init__(self, message: str = "Sarvam service unavailable", **kwargs: object) -> None:
        super().__init__(message, retryable=True, **kwargs)  # type: ignore[arg-type]


class SarvamTimeoutError(SarvamError):
    """Request timed out before a response arrived."""

    audio_error: ContractAudioError = "SARVAM_UNAVAILABLE"

    def __init__(self, message: str = "Sarvam request timed out") -> None:
        super().__init__(message, status_code=None, retryable=True)
