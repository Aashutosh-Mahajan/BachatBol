"""POST /goals/{goal_id}/own-voice: one goal reminder, spoken in the person's own cloned voice.

The voice clip arrives with each request, is passed on to Sarvam, and is then dropped. It is never
stored or logged here, and no voice is saved at Sarvam. The server writes the reminder from the
ledger, so nobody can make the voice say anything else.
"""
from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime
from hashlib import sha256
import os
from typing import Annotated, Any, Callable, Optional
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, File, Form, Header, Request, UploadFile
import httpx
from psycopg.types.json import Jsonb
from starlette.concurrency import run_in_threadpool

from agents.sarvam import SarvamClient, SarvamConfig, SarvamError
from contracts import models as m
from services.money import _money

from .db import Settings, set_owner
from .errors import ApiError
from .hosting import visitor
from .planned import Planned
from .session import Tenant, current_tenant
from .speech import allow_request
from .spend_cap import ScopedSpendCapStore
from .store import Store, required
from .voice import VOICE_IP_LIMIT_DEFAULT, VOICE_USER_LIMIT_DEFAULT, _probe_audio_duration_s

own_voice_router = APIRouter()
Session = Annotated[Tenant, Depends(current_tenant, scope="function")]
Key = Annotated[UUID, Header(alias="Idempotency-Key")]

PURPOSE = "sarvam_own_voice"
# Sarvam takes at most 15 s per request and needs about 5 s of speech.
MIN_SECONDS, MAX_SECONDS = 5.0, 15.0
CLIP_MAX_BYTES = 1_000_000  # The app sends 15 s of 16-bit mono sound at 24 kHz, 0.72 MB
TIMEOUT_S = 20.0

# (clip, text, language, shared daily cap, network) -> base64 sound
OwnVoice = Callable[[bytes, str, str, int, str], str]


def own_voice_cap_paise() -> int:
    """The part of the daily Sarvam budget that own-voice reminders may use. 0, the default, keeps them off."""
    return int(os.getenv("OWN_VOICE_DAILY_CAP_PAISE", "0"))


def reminder(goal: m.Goal, language: str) -> tuple[str, str]:
    """The line to say, and its language. The goal's name stays out, because it is the person's own text."""
    saved, target = _money(goal.saved_paise), _money(goal.target_paise)
    left = _money(max(0, goal.target_paise - goal.saved_paise))
    if language == "hi-IN":
        if goal.status == "done":
            return f"बधाई हो! आपने अपने लक्ष्य के पूरे {target} बचा लिए हैं।", language
        if goal.saved_paise <= 0:
            return f"आपके लक्ष्य की याद: आपको {target} बचाने हैं। आज की छोटी रकम भी अच्छी शुरुआत है।", language
        return f"आपके लक्ष्य की याद: {target} में से {saved} बच चुके हैं। अब {left} बाकी हैं।", language
    if goal.status == "done":
        return f"Well done! You have saved all {target} for your goal.", "en-IN"
    if goal.saved_paise <= 0:
        return f"A reminder about your goal: you want to save {target}. Even a small amount today is a good start.", "en-IN"
    return f"A reminder about your goal: you have saved {saved} of {target}. {left} to go.", "en-IN"


def sarvam_own_voice(settings: Settings, *, transport: Optional[httpx.BaseTransport] = None) -> OwnVoice:
    """Build the speaker used by the route. Tests pass a fake transport."""

    def speak(clip: bytes, text: str, language: str, cap_paise: int, network: str) -> str:
        # One attempt only: a second one would not fit in the request time.
        config = replace(SarvamConfig.from_env(), timeout_s=TIMEOUT_S, max_retries=0)
        budget = ScopedSpendCapStore(
            settings, cap_paise, scope="own-voice:paise", sub_cap_paise=own_voice_cap_paise(), network=network
        )
        with SarvamClient(config, spend_cap=budget, transport=transport) as client:
            return client.speak_in_voice(text, language, clip).audio_base64

    speak.ready = lambda: bool(os.getenv("SARVAM_API_KEY"))
    return speak


def _allowed(settings: Settings, user_id: UUID) -> bool:
    """Read the saved consent now, on its own connection. A failed read counts as no."""
    try:
        with settings.connect() as db:
            set_owner(db, user_id)
            row = db.execute(
                """SELECT EXISTS(SELECT 1 FROM consents
                WHERE user_id=%s AND purpose=%s AND revoked_at IS NULL)""",
                (user_id, PURPOSE),
            ).fetchone()
        return bool(row and row[0])
    except Exception:
        return False


def _check_clip(clip: bytes, content_type: str) -> None:
    if not clip:
        raise ApiError(422, "VALIDATION", "Audio file is empty")
    if len(clip) > CLIP_MAX_BYTES:
        raise ApiError(413, "TOO_LARGE", "The voice clip is too large")
    if content_type.split(";", 1)[0].strip().lower() not in ("audio/wav", "audio/x-wav"):
        raise ApiError(415, "VALIDATION", "The voice clip must be a WAV file")
    seconds = _probe_audio_duration_s(clip, "audio/wav")
    if not MIN_SECONDS <= seconds <= MAX_SECONDS:
        raise ApiError(422, "VALIDATION", "The voice clip must be 5 to 15 seconds long")


def _speak(
    request: Request, t: Tenant, key: UUID, goal_id: UUID, language: m.Language, clip: bytes, content_type: str
) -> m.SpeechResponse:
    settings: Settings = request.app.state.settings
    goals = Planned(Store(t)).goals().items
    goal = required(next((g for g in goals if g.id == goal_id), None))
    text, spoken_language = reminder(goal, language)

    def reply(error: Optional[str], audio: Optional[str] = None) -> m.SpeechResponse:
        return m.SpeechResponse(text=text, language=spoken_language, audio_url=audio, audio_error=error,
                                is_recorded=False, verify_status="pass")

    if not _allowed(settings, t.user_id):
        return reply("CONSENT_REQUIRED")
    speaker: OwnVoice = getattr(request.app.state, "own_voice", None) or sarvam_own_voice(settings)
    cap_paise = int(os.getenv("SARVAM_DAILY_CAP_PAISE", "0"))
    if cap_paise <= 0 or own_voice_cap_paise() <= 0 or not getattr(speaker, "ready", lambda: True)():
        return reply("SARVAM_UNAVAILABLE")

    # The same hourly limits as spoken entries. Counted before the clip is opened.
    network = sha256(visitor(request).encode()).hexdigest()
    user_limit = int(os.getenv("VOICE_PER_USER_PER_HOUR", str(VOICE_USER_LIMIT_DEFAULT)))
    ip_limit = int(os.getenv("VOICE_PER_IP_PER_HOUR", str(VOICE_IP_LIMIT_DEFAULT)))
    with settings.connect() as db:
        if not allow_request(db, f"voice:user:{t.user_id}", user_limit) or not allow_request(
            db, f"voice:ip:{network}", ip_limit
        ):
            return reply("RATE_LIMITED")
    _check_clip(clip, content_type)

    # Hold the key before paying, so a double tap costs once. The sound is not stored,
    # so a key that was already used cannot be answered again.
    attempt = str(uuid4())
    held = t.db.execute(
        """INSERT INTO requests(user_id, key, request_hash, response) VALUES (%s, %s, %s, %s)
        ON CONFLICT DO NOTHING RETURNING key""",
        (t.user_id, key, sha256(b"own-voice\0" + goal_id.bytes + text.encode()).digest(),
         Jsonb({"state": "processing", "started_at": datetime.now(UTC).isoformat(), "attempt": attempt})),
    ).fetchone()
    if held is None:
        raise ApiError(409, "IDEMPOTENCY_CONFLICT", "This reminder was already asked for. Please tap again.")
    t.db.commit()  # Releases the account while Sarvam works.

    error: Any = None
    audio = None
    if not _allowed(settings, t.user_id):  # Withdrawn while this request was waiting.
        error = "CONSENT_REQUIRED"
    else:
        try:
            audio = speaker(clip, text, spoken_language, cap_paise, network)
        except SarvamError as exc:
            error = exc.audio_error or "SARVAM_UNAVAILABLE"
        except Exception:  # Never let an error carry the clip into a log.
            error = "SARVAM_UNAVAILABLE"

    set_owner(t.db, t.user_id)
    done = t.db.execute(
        """UPDATE requests SET status_code=200, response='{"state":"used"}'::jsonb
        WHERE user_id=%s AND key=%s AND response->>'attempt'=%s RETURNING key""",
        (t.user_id, key, attempt),
    ).fetchone()
    if done is None:  # The account was deleted while Sarvam was working.
        raise ApiError(401, "UNAUTHENTICATED", "Session is no longer valid")
    return reply(error, f"data:audio/wav;base64,{audio}" if audio else None)


@own_voice_router.post("/goals/{goal_id}/own-voice", response_model=m.SpeechResponse)
async def own_voice(
    request: Request, t: Session, key: Key, goal_id: UUID,
    language: Annotated[m.Language, Form()], file: UploadFile = File(...),
):
    """Always answers with the text. audio_error says why there is no sound."""
    clip = await file.read(CLIP_MAX_BYTES + 1)
    return await run_in_threadpool(_speak, request, t, key, goal_id, language, clip, file.content_type or "")
