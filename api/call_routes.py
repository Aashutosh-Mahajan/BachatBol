"""Call my coach: a spoken call with a Sarvam voice agent.

The browser talks to Sarvam directly. Our server adds the key when the call starts, and answers the
agent's three questions. The agent can only read: no route here changes money, payments or goals.
"""

import os
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from hashlib import sha256
from math import ceil
from secrets import token_urlsafe
from typing import Annotated
from urllib.parse import urlsplit
from uuid import UUID

import httpx
from fastapi import APIRouter, Body, Header, Request
from psycopg.types.json import Jsonb

import services
from agents.sarvam.spend_cap import Reservation, SpendCapExceededError
from agents.shops import may_send
from contracts import models as m
from services.money import SAMPLES, label

from .db import set_owner
from .errors import ApiError
from .hosting import visitor
from .routes import Key, Session
from .session import Tenant
from .speech import allow_request
from .spend_cap import ScopedSpendCapStore
from .store import Store, required

call_router = APIRouter()

RUNTIME = "https://apps.sarvam.ai/api/app-runtime"
PAISE_PER_MINUTE = 350  # https://docs.sarvam.ai/voice-agents/pricing, 27 December 2026
# The agent's own "Max call length" must be set to the same number of minutes.
MAX_MINUTES = 3
MAX_USES = 30
PURPOSES = ("sarvam_voice", "sarvam_text")
# The names Sarvam uses for the languages of a call.
NAMES = {
    "en-IN": "English", "hi-IN": "Hindi", "bn-IN": "Bengali", "ta-IN": "Tamil", "te-IN": "Telugu",
    "kn-IN": "Kannada", "ml-IN": "Malayalam", "mr-IN": "Marathi", "gu-IN": "Gujarati",
    "pa-IN": "Punjabi", "od-IN": "Odia",
}
CODES = {name.casefold(): code for code, name in NAMES.items()}


def _agent():
    """(key, organisation, workspace, agent, version), or None when calls are not set up."""
    values = [os.getenv("VOICE_AGENT_" + part, "") for part in ("API_KEY", "ORG_ID", "WORKSPACE_ID", "APP_ID", "VERSION")]
    return values if all(values) and values[4].isdecimal() else None


def _budget(settings):
    return ScopedSpendCapStore(
        settings,
        int(os.getenv("SARVAM_DAILY_CAP_PAISE", "0")),
        scope="call:paise",
        sub_cap_paise=int(os.getenv("CALL_DAILY_CAP_PAISE", "0")),
    )


def _missing_consent(db, owner):
    given = {
        row[0]
        for row in db.execute(
            "SELECT purpose FROM consents WHERE user_id=%s AND purpose=ANY(%s) AND revoked_at IS NULL",
            (owner, list(PURPOSES)),
        )
    }
    return next((p for p in PURPOSES if p not in given), None)


def _end(settings, db, owner, call_id=None):
    """End this call, or every open one. The pass stops working and unused minutes go back."""
    for connected, now, reservation, day, paise in db.execute(
        """UPDATE calls SET ended_at=now() WHERE user_id=%s AND ended_at IS NULL
        AND (%s::uuid IS NULL OR id=%s) RETURNING connected_at,now(),reservation,reserved_day,reserved_paise""",
        (owner, call_id, call_id),
    ).fetchall():
        minutes = min(MAX_MINUTES, max(1, ceil((now - connected).total_seconds() / 60))) if connected else 0
        _budget(settings).settle(
            Reservation(id=reservation, day_ist=day, amount_paise=paise, purpose="call"), minutes * PAISE_PER_MINUTE
        )


@call_router.post("/calls", response_model=m.CallTicket)
def start(request: Request, t: Session, key: Key, body: m.CallStart):
    agent, settings = _agent(), request.app.state.settings
    if agent is None:
        raise ApiError(503, "SARVAM_UNAVAILABLE", "Calls are not available right now")
    purpose = _missing_consent(t.db, t.user_id)
    if purpose:
        raise ApiError(403, "CONSENT_REQUIRED", "Allow the call first", details={"purpose": purpose})
    # The key is the call's id, so a repeated tap can never pay for a second call.
    if t.db.execute("SELECT 1 FROM calls WHERE id=%s", (key,)).fetchone():
        raise ApiError(409, "IDEMPOTENCY_CONFLICT", "Key already used for another request")
    address = sha256(visitor(request).encode()).hexdigest()
    with settings.connect() as db:
        if not allow_request(db, f"calls:user:{t.user_id}", 6) or not allow_request(db, f"calls:ip:{address}", 20):
            raise ApiError(429, "RATE_LIMITED", "Too many calls. Try again later.", retry_after=3600)
    _end(settings, t.db, t.user_id)
    budget = _budget(settings)
    try:
        held = budget.reserve(MAX_MINUTES * PAISE_PER_MINUTE, "call")
    except SpendCapExceededError:
        raise ApiError(429, "SPEND_CAP_REACHED", "Calls have reached their limit for today") from None
    secret = token_urlsafe(32)
    try:
        t.db.execute(
            """INSERT INTO calls(id,user_id,pass_hash,language,reservation,reserved_day,reserved_paise)
            VALUES (%s,%s,%s,%s,%s,%s,%s)""",
            (key, t.user_id, sha256(secret.encode()).digest(), body.language, held.id, held.day_ist, held.amount_paise),
        )
    except BaseException:
        budget.release(held)
        raise
    _, org, workspace, app, version = agent
    return m.CallTicket(
        call_id=key, org_id=org, workspace_id=workspace, app_id=app, version=int(version),
        call_pass=secret, language_name=NAMES[body.language], max_seconds=MAX_MINUTES * 60,
    )


def runtime_client():
    """Replaced in tests."""
    return httpx.Client(timeout=8)


@call_router.get("/calls/{call_id}/orgs/{org}/workspaces/{workspace}/apps/{app}/url", response_model=m.CallAddress)
def address(t: Session, call_id: UUID, org: str, workspace: str, app: str):
    """The path Sarvam's browser kit asks for. One address per call; it carries no key."""
    agent = _agent()
    if agent is None or [org, workspace, app] != agent[1:4]:
        raise ApiError(404, "NOT_FOUND", "Record not found")
    required(
        t.db.execute(
            """UPDATE calls SET connected_at=now(),expires_at=now()+make_interval(secs=>%s)
            WHERE id=%s AND user_id=%s AND connected_at IS NULL AND ended_at IS NULL
            AND created_at > now() - interval '1 minute' RETURNING id""",
            (MAX_MINUTES * 60 + 15, call_id, t.user_id),
        ).fetchone()
    )
    try:
        with runtime_client() as http:
            reply = http.get(
                f"{RUNTIME}/orgs/{org}/workspaces/{workspace}/apps/{app}/url",
                params={"interaction_type": "call", "version": agent[4]},
                headers={"X-API-Key": agent[0]},
            )
            data = reply.json() if reply.status_code == 200 else {}
        url, reference = data["url"], data["reference_id"]
        parts = urlsplit(url)
        if parts.scheme != "wss" or not (parts.hostname or "").endswith(".sarvam.ai"):
            raise ValueError
        return m.CallAddress(url=url, reference_id=reference)
    except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError):
        # Raising undoes connected_at, so a call that never started costs nothing.
        raise ApiError(503, "SARVAM_UNAVAILABLE", "Calls are not available right now") from None


@call_router.get("/calls/{call_id}", response_model=m.CallFacts)
def facts(t: Session, call_id: UUID):
    """What the agent was given, word for word, so the person can check what they heard."""
    items, active = required(
        t.db.execute(
            """SELECT facts, ended_at IS NULL AND (expires_at IS NULL OR expires_at > now())
            FROM calls WHERE id=%s AND user_id=%s""",
            (call_id, t.user_id),
        ).fetchone()
    )
    return m.CallFacts(active=active, items=items)


@call_router.post("/calls/{call_id}/end", status_code=204)
def end(request: Request, t: Session, call_id: UUID):
    required(t.db.execute("SELECT 1 FROM calls WHERE id=%s AND user_id=%s", (call_id, t.user_id)).fetchone())
    _end(request.app.state.settings, t.db, t.user_id, call_id)


# ---------- the agent's own questions ----------

Pass = Annotated[str, Header(alias="X-Call-Pass", max_length=100)]
Spoken = Annotated[str, Header(alias="X-Call-Language", max_length=40)]


def _answer(request, call_pass, spoken, work):
    """Check the pass, then let code write one sentence about that person's own account."""
    settings, digest = request.app.state.settings, sha256(call_pass.encode()).digest()
    refused = ApiError(401, "UNAUTHENTICATED", "This call has ended")
    with settings.connect() as db:
        db.execute("SELECT set_config('app.call_pass',%s,true)", (digest.hex(),))
        row = db.execute("SELECT id,user_id,language FROM calls WHERE pass_hash=%s", (digest,)).fetchone()
        if not row:
            raise refused
        call_id, owner, language = row
        set_owner(db, owner)
        if not db.execute(
            "SELECT 1 FROM users WHERE id=%s AND (expires_at IS NULL OR expires_at > now()) FOR KEY SHARE", (owner,)
        ).fetchone() or not db.execute(
            """UPDATE calls SET uses=uses+1 WHERE id=%s AND ended_at IS NULL AND expires_at > now()
            AND uses < %s RETURNING id""",
            (call_id, MAX_USES),
        ).fetchone():
            raise refused
        # Permission can be taken back during the call.
        if _missing_consent(db, owner):
            raise ApiError(403, "CONSENT_REQUIRED", "Permission was removed")
        language = CODES.get(spoken.strip().casefold(), language)
        ledger = services.Ledger.model_validate(Store(Tenant(db, owner)).load())
        text, price = work(ledger, datetime.now(UTC), language)
        fact = m.CallFact(text=text, price_paise=price)
        db.execute("UPDATE calls SET facts=facts||%s WHERE id=%s", (Jsonb([fact.model_dump()]), call_id))
    return m.CallAnswer(message=text)


@call_router.get("/call-tools/safe-to-spend", response_model=m.CallAnswer)
def tool_safe(request: Request, call_pass: Pass, spoken: Spoken = ""):
    return _answer(request, call_pass, spoken, lambda ledger, now, lang: (services.safe(ledger, now, lang).message_text, None))


@call_router.get("/call-tools/leaks", response_model=m.CallAnswer)
def tool_leaks(request: Request, call_pass: Pass, spoken: Spoken = ""):
    def work(ledger, now, lang):
        found = services.leaks(ledger, now, lang)
        if found.status == "not_enough_data":
            return label("leaks_not_enough_data", lang, ""), None
        # A name that points to a person stays here; the next finding is read instead.
        safe = [i.finding_text for i in found.items if i.merchant is None or may_send(i.merchant)]
        return (safe[0] if safe else label("leaks_none", lang, "")), None

    return _answer(request, call_pass, spoken, work)


def _paise(value):
    """Rupees as the agent wrote them, in exact paise. None when it is not one clear price."""
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        return None
    try:
        paise = Decimal(str(value).replace(",", "").strip()) * 100
    except InvalidOperation:
        return None
    if not paise.is_finite() or not 0 < paise <= m.MAX_PAISE or paise != int(paise):
        return None
    return int(paise)


@call_router.post("/call-tools/purchase", response_model=m.CallAnswer)
def tool_purchase(
    request: Request, call_pass: Pass, body: Annotated[dict, Body()], spoken: Spoken = ""
):
    price, item = _paise(body.get("price")), str(body.get("item", "")).strip().casefold()

    def work(ledger, now, lang):
        if price is None:
            return label("ask_price", lang, "What is the price?"), None
        ask = m.AffordabilityRequest(
            item=item if item in SAMPLES else label("spoken_item", lang, "This item"),
            price_paise=price, essential=False, language=lang,
        )
        return services.affordability(ledger, ask, now).reply_text, price

    return _answer(request, call_pass, spoken, work)
