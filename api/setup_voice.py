"""POST /setup/voice: one spoken clip becomes suggestions for income, bills and goals.

Nothing is saved here. The setup screen shows the suggestions, and the person saves them with the
normal profile, bill and goal requests. The audio, the transcript and the suggestions are never
stored or logged. Plain Python reads every amount and date; the model only turns speech into text.
"""
from __future__ import annotations

from dataclasses import replace
from datetime import UTC, date, datetime
from hashlib import sha256
import os
from typing import Annotated, Any, Callable, Literal, Optional
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, File, Header, Request, UploadFile
import httpx
from psycopg.types.json import Jsonb
from starlette.concurrency import run_in_threadpool

from agents.sarvam import SarvamConfig, SarvamError, today_ist
from agents.sarvam.dictate import DictateClient
from agents.voice import SetupItem, agreed_setup
from contracts import models as m

from .db import Settings, set_owner
from .errors import ApiError
from .hosting import visitor
from .session import Tenant, current_tenant
from .speech import allow_request
from .spend_cap import ScopedSpendCapStore
from .store import Store
from .voice import (
    VOICE_IP_LIMIT_DEFAULT,
    VOICE_MAX_BYTES,
    VOICE_USER_LIMIT_DEFAULT,
    _has_voice_consent,
    _validate_audio_header,
)
from .voice_provider import DEFAULT_TIMEOUT_S, _api_error

setup_voice_router = APIRouter()
Session = Annotated[Tenant, Depends(current_tenant, scope="function")]
Key = Annotated[UUID, Header(alias="Idempotency-Key")]


class SpokenIncome(m.Model):
    next_income_paise: Optional[m.PositivePaise]
    next_income_date: Optional[date]


class SpokenBill(m.Model):
    name: Optional[m.ShortText]
    amount_paise: Optional[m.PositivePaise]
    due_date: Optional[date]
    repeats: Optional[Literal["once", "monthly"]]


class SpokenGoal(m.Model):
    name: Optional[m.ShortText]
    target_paise: Optional[m.PositivePaise]
    target_date: Optional[date]
    set_aside_per_cycle_paise: Optional[m.PositivePaise]


class SpokenSetup(m.Model):
    """Suggestions only. Null means the person did not say it, or it was not clear."""

    income: Optional[SpokenIncome]
    bills: list[SpokenBill]
    goals: list[SpokenGoal]


# (audio, MIME type, measured seconds, shared daily cap, network) -> what was said
SetupReader = Callable[[bytes, str, float, int, str], list[SetupItem]]


def dictate_cap_paise() -> int:
    """The part of the daily Sarvam budget that spoken setup may use. 0, the default, keeps it off."""
    return int(os.getenv("DICTATE_DAILY_CAP_PAISE", "0"))


def sarvam_setup(settings: Settings, *, transport: Optional[httpx.BaseTransport] = None) -> SetupReader:
    """Build the reader used by POST /setup/voice. Tests pass a fake transport."""

    def read(audio: bytes, mime_type: str, seconds: float, cap_paise: int, network: str) -> list[SetupItem]:
        # One attempt only: a second one would not fit in the request time.
        config = replace(
            SarvamConfig.from_env(),
            timeout_s=float(os.getenv("SARVAM_STT_TIMEOUT_S", str(DEFAULT_TIMEOUT_S))),
            max_retries=0,
        )
        budget = ScopedSpendCapStore(
            settings, cap_paise, scope="dictate:paise", sub_cap_paise=dictate_cap_paise(), network=network
        )
        try:
            # The client's own price check is for one question with one price, so it is not used.
            with DictateClient(config, spend_cap=budget, transport=transport, price_extractor=lambda _: None) as client:
                # No language: people often speak another one than the screen shows.
                heard = client.dictate_question(audio, mime_type, duration_s=seconds)
        except SarvamError as exc:
            # "from None": the original error must not reach a log through the traceback.
            raise _api_error(exc) from None
        items = agreed_setup(heard.text or heard.transcript, heard.transcript, date.fromisoformat(today_ist()))
        if heard.degraded is not None:
            # Dictate says this clip went wrong, so no number from it is offered.
            items = [replace(i, amount_paise=None, monthly_paise=None, day=None) for i in items]
        return items

    read.ready = lambda: bool(os.getenv("SARVAM_API_KEY"))
    return read


def _answer(items: list[SetupItem]) -> dict[str, Any]:
    income = next((i for i in items if i.kind == "income"), None)
    return SpokenSetup(
        income=SpokenIncome(next_income_paise=income.amount_paise, next_income_date=income.day) if income else None,
        bills=[
            SpokenBill(name=i.name, amount_paise=i.amount_paise, due_date=i.day, repeats=i.repeats)
            for i in items if i.kind == "bill"
        ],
        goals=[
            SpokenGoal(name=i.name, target_paise=i.amount_paise, target_date=i.day,
                       set_aside_per_cycle_paise=i.monthly_paise)
            for i in items if i.kind == "goal"
        ],
    ).model_dump(mode="json")


def read_clip(
    request: Request, t: Tenant, key: UUID, audio: bytes, content_type: str,
    *, tag: bytes, reader: Callable[..., Any], share_paise: int, off: str,
) -> Any:
    """Check consent, limits and the clip, then call `reader` once. Nothing that was said is stored."""
    if not _has_voice_consent(t):
        raise ApiError(403, "CONSENT_REQUIRED", "Allow voice capture consent first",
                       details={"purpose": "sarvam_voice"})
    settings: Settings = request.app.state.settings
    cap_paise = int(os.getenv("SARVAM_DAILY_CAP_PAISE", "0"))
    if cap_paise <= 0 or share_paise <= 0 or not getattr(reader, "ready", lambda: True)():
        raise ApiError(503, "SARVAM_UNAVAILABLE", off)

    # The same hourly limits as spoken entries. Counted before the audio is decoded.
    network = sha256(visitor(request).encode()).hexdigest()
    user_limit = int(os.getenv("VOICE_PER_USER_PER_HOUR", str(VOICE_USER_LIMIT_DEFAULT)))
    ip_limit = int(os.getenv("VOICE_PER_IP_PER_HOUR", str(VOICE_IP_LIMIT_DEFAULT)))
    with settings.connect() as db:
        if not allow_request(db, f"voice:user:{t.user_id}", user_limit) or not allow_request(
            db, f"voice:ip:{network}", ip_limit
        ):
            raise ApiError(429, "RATE_LIMITED", "Voice rate limit exceeded", retry_after=3600)

    mime_type, seconds = _validate_audio_header(audio, content_type)

    # Hold the key before paying, so a double tap costs once. What was said is never stored,
    # so a key that already worked cannot be answered again.
    Store(t).lock()
    attempt = str(uuid4())
    held = t.db.execute(
        """INSERT INTO requests(user_id, key, request_hash, response) VALUES (%s, %s, %s, %s)
        ON CONFLICT DO NOTHING RETURNING key""",
        (t.user_id, key, sha256(tag + b"\0" + audio).digest(),
         Jsonb({"state": "processing", "started_at": datetime.now(UTC).isoformat(), "attempt": attempt})),
    ).fetchone()
    if held is None:
        raise ApiError(409, "IDEMPOTENCY_CONFLICT", "This recording was already sent. Please record again.")
    t.db.commit()  # Releases the account while Sarvam works.

    try:
        answer = reader(audio, mime_type, seconds, cap_paise, network)
    except Exception as exc:
        set_owner(t.db, t.user_id)
        t.db.execute("DELETE FROM requests WHERE user_id=%s AND key=%s AND response->>'attempt'=%s",
                     (t.user_id, key, attempt))
        t.db.commit()
        if isinstance(exc, ApiError):
            raise
        raise ApiError(503, "SARVAM_UNAVAILABLE", "That did not work. Please try again or type it instead.") from None

    set_owner(t.db, t.user_id)
    done = t.db.execute(
        """UPDATE requests SET status_code=200, response='{"state":"used"}'::jsonb
        WHERE user_id=%s AND key=%s AND response->>'attempt'=%s RETURNING key""",
        (t.user_id, key, attempt),
    ).fetchone()
    if done is None:  # The account was deleted while Sarvam was working.
        raise ApiError(401, "UNAUTHENTICATED", "Session is no longer valid")
    return answer


def _read_setup(request: Request, t: Tenant, key: UUID, audio: bytes, content_type: str) -> dict[str, Any]:
    reader: SetupReader = getattr(request.app.state, "setup_reader", None) or sarvam_setup(request.app.state.settings)

    def suggest(*clip) -> dict[str, Any]:
        return _answer(reader(*clip))

    suggest.ready = getattr(reader, "ready", lambda: True)
    return read_clip(
        request, t, key, audio, content_type, tag=b"setup", reader=suggest, share_paise=dictate_cap_paise(),
        off="Spoken setup is unavailable right now. Please type it instead.",
    )


@setup_voice_router.post("/setup/voice", response_model=SpokenSetup)
async def setup_voice(request: Request, t: Session, key: Key, file: UploadFile = File(...)):
    """Accept one clip of at most 30 seconds. The app stops recording at 29."""
    audio = await file.read(VOICE_MAX_BYTES + 1)
    return await run_in_threadpool(_read_setup, request, t, key, audio, file.content_type or "")
