"""The agent team over SSE. Agents only read; code states every amount."""

import asyncio
import json
import os
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from uuid import UUID, uuid4

from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse
from psycopg.types.json import Jsonb

import services
from agents.sarvam import SarvamClient
from agents.team import format_sse, run_agent_team
from agents.team.runner import _build_code_reply
from agents.team.tools import extract_price_from_question, read_price_reply
from contracts import models as m
from services.money import SAMPLES, label

from .db import set_owner
from .errors import ApiError
from .hosting import visitor
from .paused import PausedQuestions
from .replay import once
from .routes import Key, Session
from .speech import allow_request, say
from .spend_cap import ScopedSpendCapStore
from .store import Store, required

router = APIRouter()

KEEP_ALIVE_S = 10
# A server that stopped mid-answer must not block the same key for ever.
ABANDONED = timedelta(minutes=2)
HEADERS = {"Cache-Control": "no-store", "X-Accel-Buffering": "no"}


class LedgerBackend:
    """One copy of the account for the whole answer, so every agent sees the same numbers."""

    def __init__(self, ledger, now):
        self.ledger, self.now = ledger, now
        self.spoken = {}  # the same results without a typed item name

    def _both(self, slot, item, lang, run):
        result = run(item)
        plain = label("spoken_item", lang, "This item")
        known = item is None or item.casefold() in SAMPLES
        self.spoken[slot] = result if known else run(plain)
        return result

    def get_safe_to_spend(self, user_id, lang):
        return self._both(
            "safe_to_spend",
            None,
            lang,
            lambda _: services.safe(self.ledger, self.now, lang),
        )

    def check_affordability(self, user_id, *, item, price_paise, essential, lang):
        def run(name):
            body = m.AffordabilityRequest(
                item=name, price_paise=price_paise, essential=essential, language=lang
            )
            return services.affordability(self.ledger, body, self.now)

        return self._both("affordability", item, lang, run)

    def get_forecast(
        self, user_id, *, lang, item=None, price_paise=None, purchase_date=None
    ):
        def run(name):
            purchase = None
            if name and price_paise:
                purchase = m.ForecastPurchase(
                    item=name,
                    price_paise=price_paise,
                    buy_on=purchase_date
                    or self.now.astimezone(services.money.IST).date(),
                )
            return services.forecast(self.ledger, self.now, lang, purchase)

        return self._both("forecast", item, lang, run)

    def get_leaks(self, user_id, lang):
        return self._both(
            "leaks", None, lang, lambda _: services.leaks(self.ledger, self.now, lang)
        )


def _reserve(db, owner, key, digest):
    """(answer id, saved answer). The saved answer is None when this request must do the work."""
    if db.execute(
        "SELECT 1 FROM requests WHERE user_id=%s AND key=%s", (owner, key)
    ).fetchone():
        raise ApiError(
            409, "IDEMPOTENCY_CONFLICT", "Key already used for another request"
        )
    answer_id = uuid4()
    if db.execute(
        """INSERT INTO agent_answers(id,user_id,key,request_hash) VALUES (%s,%s,%s,%s)
        ON CONFLICT(user_id,key) DO NOTHING RETURNING id""",
        (answer_id, owner, key, digest),
    ).fetchone():
        return answer_id, None
    old_id, saved, started, answer = db.execute(
        """SELECT id,request_hash,started_at,answer FROM agent_answers
        WHERE user_id=%s AND key=%s FOR UPDATE""",
        (owner, key),
    ).fetchone()
    if saved != digest:
        raise ApiError(
            409, "IDEMPOTENCY_CONFLICT", "Key already used for another request"
        )
    if answer is None:
        if datetime.now(UTC) - started < ABANDONED:
            raise ApiError(
                429, "RATE_LIMITED", "This question is being answered", retry_after=3
            )
        # A new id, so the abandoned run can no longer save its answer here.
        db.execute(
            "UPDATE agent_answers SET id=%s,started_at=now() WHERE id=%s",
            (answer_id, old_id),
        )
        return answer_id, None
    return old_id, answer


def coach_cap_paise(shared: int) -> int:
    """The part of the daily Sarvam budget the coach may use: a quarter, unless set. 0 turns its models off."""
    return int(os.getenv("COACH_DAILY_CAP_PAISE", str(shared // 4)))


def _model_client(request, t, consented):
    """A Sarvam client, or the reason why the models do not take part."""
    if not consented:
        return None, "CONSENT_REQUIRED"
    cap = int(os.getenv("SARVAM_DAILY_CAP_PAISE", "0"))
    coach_cap = coach_cap_paise(cap)
    if cap <= 0 or coach_cap <= 0:
        return None, "SPEND_CAP_REACHED"
    settings = request.app.state.settings
    address = sha256(visitor(request).encode()).hexdigest()
    with settings.connect() as db:
        if not allow_request(
            db, f"agents:user:{t.user_id}", settings.agent_user_limit
        ) or not allow_request(db, f"agents:ip:{address}", settings.agent_ip_limit):
            return None, "RATE_LIMITED"
    # Its own share, and a fifth of that for one network, so questions cannot use up spoken answers.
    budget = ScopedSpendCapStore(
        settings, cap, scope="coach:paise", sub_cap_paise=coach_cap, network=address
    )
    return SarvamClient(spend_cap=budget), None


def _finish(settings, owner, answer_id, answer, backend):
    """Save before the answer is sent, so a retry gets exactly what the person saw."""
    spoken = answer.reply_text
    if backend.spoken:
        spoken = _build_code_reply(
            backend.spoken, answer.language, tool_failed=False, missing_price=False
        )
    if answer.coach_text and len(spoken) + 1 + len(answer.coach_text) <= 600:
        spoken = f"{spoken} {answer.coach_text}"
    with settings.connect() as db:
        set_owner(db, owner)
        db.execute(
            "UPDATE agent_answers SET answer=%s,spoken=%s WHERE id=%s",
            (Jsonb(answer.model_dump(mode="json")), spoken, answer_id),
        )


def _forget(settings, owner, answer_id):
    """No answer was made, so the same key may ask again at once."""
    with settings.connect() as db:
        set_owner(db, owner)
        db.execute(
            "DELETE FROM agent_answers WHERE id=%s AND answer IS NULL", (answer_id,)
        )


def _saved_text_consent(settings, owner):
    """Read sarvam_text consent for this user. A failed read counts as no consent."""

    def check():
        try:
            with settings.connect() as db:
                set_owner(db, owner)
                row = db.execute(
                    """SELECT EXISTS(SELECT 1 FROM consents WHERE user_id=%s
                    AND purpose='sarvam_text' AND revoked_at IS NULL)""",
                    (owner,),
                ).fetchone()
                return bool(row and row[0])
        except Exception:
            return False

    return check


def _events(
    settings, owner, answer_id, body, backend, client, reason, consent_check, paused=None, price=None
):
    """`paused` is the answer that asked for the price; the graph carries on from there."""
    saved = finished = False
    # Only a question without a price can pause, so only that one needs a place to wait.
    saver = None
    if paused or extract_price_from_question(body.question) is None:
        saver = PausedQuestions(settings, owner)
    try:
        for event in run_agent_team(
            user_id=str(owner),
            question=body.question,
            language=body.language,
            backend=backend,
            sarvam=client,
            consent_flags=consent_check,
            answer_id=answer_id,
            checkpointer=saver,
            thread_id=saver and saver.thread(paused or answer_id),
            price_paise=price,
        ):
            if event.type == "answer":
                if reason and event.kind != "refused":
                    event = event.model_copy(update={"reduced_reason": reason})
                _finish(settings, owner, answer_id, event, backend)
                saved = True
                finished = event.waiting_for is None
            yield format_sse(event)
        if saver and finished:
            saver.delete_thread(saver.thread(paused or answer_id))
    finally:
        if client:
            client.close()
        if not saved:
            _forget(settings, owner, answer_id)


async def _stream(request, events):
    """Run the blocking agents in a thread. Stop between steps once the visitor has left."""
    loop = asyncio.get_running_loop()
    step = None
    try:
        while True:
            step = loop.run_in_executor(None, next, events, None)
            while not (await asyncio.wait({step}, timeout=KEEP_ALIVE_S))[0]:
                yield ": working\n\n"
            chunk = step.result()
            if chunk is None or await request.is_disconnected():
                return
            yield chunk
    finally:
        # A step still running cannot be interrupted; close as soon as it returns.
        if step is None or step.done():
            loop.run_in_executor(None, events.close)
        else:
            step.add_done_callback(
                lambda _: loop.run_in_executor(None, events.close)
            )


@router.post("/agents/ask", response_class=StreamingResponse)
def ask(request: Request, t: Session, key: Key, body: m.AgentAskRequest):
    raw = json.dumps([body.question, body.language], ensure_ascii=False)
    answer_id, saved = _reserve(t.db, t.user_id, key, sha256(raw.encode()).digest())
    if saved:
        answer = m.AgentAnswer.model_validate(saved)
        return StreamingResponse(
            iter([format_sse(answer)]), media_type="text/event-stream", headers=HEADERS
        )
    return _run(request, t, answer_id, body)


@router.post("/agents/answers/{answer_id}/reply", response_class=StreamingResponse)
def reply(request: Request, t: Session, key: Key, answer_id: UUID, body: m.AgentReplyRequest):
    """Give the price a paused question asked for. The answer is worked out on today's numbers."""
    digest = sha256(json.dumps([str(answer_id), body.reply], ensure_ascii=False).encode()).digest()
    new_id, saved = _reserve(t.db, t.user_id, key, digest)
    if saved:
        return StreamingResponse(
            iter([format_sse(m.AgentAnswer.model_validate(saved))]),
            media_type="text/event-stream",
            headers=HEADERS,
        )
    asked = required(
        t.db.execute(
            "SELECT answer FROM agent_answers WHERE id=%s AND user_id=%s AND answer IS NOT NULL",
            (answer_id, t.user_id),
        ).fetchone()
    )[0]
    if not PausedQuestions(request.app.state.settings, t.user_id).waiting(answer_id):
        raise ApiError(404, "NOT_FOUND", "Record not found")
    price = read_price_reply(body.reply)
    if price is None:
        raise ApiError(422, "VALIDATION", "Enter a price in rupees")
    question = m.AgentAskRequest.model_construct(question="", language=asked["language"])
    return _run(request, t, new_id, question, paused=answer_id, price=price)


def _run(request, t, answer_id, body, **resume):
    consent_check = _saved_text_consent(request.app.state.settings, t.user_id)
    consented = consent_check()
    backend = LedgerBackend(
        services.Ledger.model_validate(Store(t).load()), datetime.now(UTC)
    )
    client, reason = _model_client(request, t, consented)
    events = _events(
        request.app.state.settings,
        t.user_id,
        answer_id,
        body,
        backend,
        client,
        reason,
        consent_check,
        **resume,
    )
    return StreamingResponse(
        _stream(request, events), media_type="text/event-stream", headers=HEADERS
    )


@router.post("/agents/answers/{answer_id}/speech", response_model=m.SpeechResponse)
def answer_speech(request: Request, t: Session, key: Key, answer_id: UUID):
    def apply():
        answer, spoken = required(
            t.db.execute(
                """SELECT answer,spoken FROM agent_answers
                WHERE id=%s AND user_id=%s AND answer IS NOT NULL""",
                (answer_id, t.user_id),
            ).fetchone()
        )
        return say(
            request,
            t,
            shown=answer["reply_text"],
            spoken=spoken,
            language=answer["language"],
            verify_status=answer["verify_status"],
            # Leaks name shops the visitor may have typed, so even a demo must agree first.
            demo_needs_consent=answer["leaks"] is not None,
        )

    return once(t, key, f"agents/answers/{answer_id}/speech", None, apply)
