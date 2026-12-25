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
from agents.voice import parse_spoken_expenses
from contracts import models as m

from .db import Settings
from .errors import ApiError
from .spend_cap import PostgresSpendCapStore

# Longer than speech output: a 29 s clip has to upload and be read. Cloud Run stops a request at 30 s.
DEFAULT_TIMEOUT_S = 12.0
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


class VoiceBudget(PostgresSpendCapStore):
    """The shared daily budget plus a smaller one for voice, so voice cannot use up spoken answers."""

    def _voice(self, day_ist: str, change: int, cap: Optional[int] = None) -> bool:
        with self.settings.connect() as db:
            row = db.execute(
                """INSERT INTO quota(scope,bucket,used) VALUES ('voice:paise',%s,greatest(%s,0))
                ON CONFLICT(scope,bucket) DO UPDATE SET used=greatest(quota.used+%s,0)
                WHERE %s::int IS NULL OR quota.used+%s <= %s RETURNING used""",
                (datetime.fromisoformat(f"{day_ist}T00:00:00+05:30"), change, change, cap, change, cap),
            ).fetchone()
        return row is not None

    def reserve(self, amount_paise: int, purpose: str) -> Reservation:
        cap, day = voice_cap_paise(), today_ist(self.clock())
        if amount_paise > cap or not self._voice(day, amount_paise, cap):
            raise SpendCapExceededError(
                "Daily voice cap reached",
                requested_paise=amount_paise,
                spent_paise=cap,
                cap_paise=cap,
                day_ist=day,
            )
        try:
            reservation = super().reserve(amount_paise, purpose)
        except BaseException:
            self._voice(day, -amount_paise)
            raise
        return replace(reservation, day_ist=day)

    def settle(self, reservation: Reservation, actual_paise: int) -> None:
        super().settle(reservation, actual_paise)
        if actual_paise != reservation.amount_paise:
            self._voice(reservation.day_ist, actual_paise - reservation.amount_paise)


def sarvam_voice(settings: Settings, *, transport: Optional[httpx.BaseTransport] = None):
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
        budget = VoiceBudget(settings, cap_paise)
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
            for spend in parse_spoken_expenses(heard.transcript, heard.language_code or "en-IN")
        ]

    process.ready = lambda: bool(os.getenv("SARVAM_API_KEY"))
    return process
