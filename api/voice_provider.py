"""Turn one checked voice clip into spend proposals: Saaras speech to text, then the plain-Python parser.

The transcript is personal and untrusted: it is only parsed for amounts, and never logged,
stored, returned or put in an error message.
"""
from __future__ import annotations

from dataclasses import replace
from datetime import datetime
import os
from typing import Any, Optional

import httpx

from agents.sarvam import (
    RateLimitedError,
    Reservation,
    SarvamClient,
    SarvamConfig,
    SarvamError,
    SarvamTimeoutError,
    SpendCapExceededError,
    today_ist,
)
from agents.voice import parse_spoken_expenses, parse_translated_expenses
from contracts import models as m

from .db import Settings
from .errors import ApiError
from .spend_cap import ScopedSpendCapStore

# Longer than speech output: a 29 s clip has to upload and be read. Cloud Run stops a request at 30 s.
DEFAULT_TIMEOUT_S = 12.0
# The parser knows English and Hindi words. Mayura turns the others into English first.
TRANSLATED = {"bn-IN", "ta-IN", "te-IN", "kn-IN", "ml-IN", "mr-IN", "gu-IN", "pa-IN", "od-IN"}
EXTENSIONS = {
    "audio/webm": "webm",
    "audio/mp4": "mp4",
    "audio/m4a": "m4a",
    "audio/x-m4a": "m4a",
    "audio/ogg": "ogg",
    "audio/opus": "opus",
    "audio/wav": "wav",
    "audio/x-wav": "wav",
    "audio/mpeg": "mp3",
    "audio/mp3": "mp3",
    "audio/aac": "aac",
    "audio/flac": "flac",
}


def _api_error(exc: SarvamError) -> ApiError:
    """A fixed message for each case. The provider's own text could repeat what the user said."""
    if isinstance(exc, SpendCapExceededError):
        return ApiError(429, "SPEND_CAP_REACHED", "Voice is unavailable right now. Please use manual entry.")
    if isinstance(exc, RateLimitedError):
        return ApiError(
            429, "RATE_LIMITED", "Voice is busy. Please try again soon.", retry_after=exc.retry_after_s or 10
        )
    if isinstance(exc, SarvamTimeoutError):
        return ApiError(503, "SARVAM_UNAVAILABLE", "Voice took too long. Please try again.", retry_after=2)
    return ApiError(
        503, "SARVAM_UNAVAILABLE", "Voice is unavailable right now. Please try again or use manual entry."
    )


def voice_cap_paise() -> int:
    """The part of the daily Sarvam budget that voice may use. 0, the default, keeps voice off."""
    return int(os.getenv("VOICE_DAILY_CAP_PAISE", "0"))


class VoiceBudget(ScopedSpendCapStore):
    """The shared daily budget plus a smaller one for voice, so voice cannot use up spoken answers."""

    def __init__(self, settings: Settings, daily_cap_paise: int = 0, *, clock=None, network=None):
        super().__init__(
            settings,
            daily_cap_paise,
            scope="voice:paise",
            sub_cap_paise=voice_cap_paise(),
            clock=clock,
            network=network,
        )


def sarvam_voice(settings: Settings, *, network=None, transport: Optional[httpx.BaseTransport] = None):
    """Build the processor used by POST /captures/voice. Tests pass a fake transport."""

    def process(
        audio_bytes: bytes, mime_type: str, meta: m.CaptureVoiceMeta, cap_paise: int
    ) -> list[dict[str, Any]]:
        # One attempt only: a second one would not fit in the request time. The user can retry.
        config = replace(
            SarvamConfig.from_env(),
            timeout_s=float(os.getenv("SARVAM_STT_TIMEOUT_S", str(DEFAULT_TIMEOUT_S))),
            max_retries=0,
        )
        budget = VoiceBudget(settings, cap_paise, network=network)
        try:
            with SarvamClient(config, spend_cap=budget, transport=transport) as client:
                # No language code: the hint is the screen's language, and people often speak
                # another one. Saaras detects the language when the code is left out.
                heard = client.transcribe_audio(
                    audio_bytes,
                    filename=f"clip.{EXTENSIONS.get(mime_type, 'webm')}",
                    content_type=mime_type,
                    duration_ms=meta.duration_ms,
                )
                language = heard.language_code or "en-IN"
                if heard.transcript.strip() and language in TRANSLATED:
                    english = client.translate_text(heard.transcript[:1000], language, "en-IN")
                    spends = parse_translated_expenses(heard.transcript, english)
                else:
                    spends = parse_spoken_expenses(heard.transcript, language)
        except SarvamError as exc:
            # "from None": the original error must not reach a log through the traceback.
            raise _api_error(exc) from None
        return [
            {
                # Two amounts in one phrase, or "maybe 200": the user fills it in.
                "amount_paise": None if spend.amount_unclear else spend.amount_paise,
                "direction": "debit",
                "merchant": spend.merchant[:200] if spend.merchant else None,
                "category": spend.category,
                "confidence": spend.confidence,
                "reason": "low_confidence",
            }
            for spend in spends
        ]

    process.ready = lambda: bool(os.getenv("SARVAM_API_KEY"))
    return process
