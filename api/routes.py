from datetime import UTC, datetime, timedelta
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Request, Response
from psycopg.types.json import Jsonb

from contracts import models as m

from .errors import ApiError
from .hosting import visitor
from .replay import once
from .session import Tenant, current_tenant, issue_demo, issue_session
from .store import Store

router = APIRouter()
Session = Annotated[Tenant, Depends(current_tenant, scope="function")]
Key = Annotated[UUID, Header(alias="Idempotency-Key")]
Version = Annotated[int, Header(alias="If-Match", ge=1)]


def accepted_time(value: datetime | None, *, reviewed: bool = False) -> datetime | None:
    """Keep past instants. Explicit review can resolve even a badly skewed alert."""
    now = datetime.now(UTC)
    if value is None or value <= now:
        return value
    if not reviewed and value > now + timedelta(minutes=5):
        raise ApiError(422, "VALIDATION", "Time is more than five minutes ahead")
    return now


@router.post("/demo/session")
def session(request: Request) -> m.DemoSession:
    settings = request.app.state.settings
    with settings.connect() as db:
        token, expires = issue_demo(
            db,
            visitor(request),
            settings.demo_limit,
        )
        return m.DemoSession(token=token, expires_at=expires, is_demo=True)


@router.post("/account")
def account(request: Request, response: Response) -> m.AccountSession:
    settings = request.app.state.settings
    response.headers["Cache-Control"] = "no-store"
    with settings.connect() as db:
        token, account_id = issue_session(
            db,
            visitor(request),
            settings.account_limit,
            demo=False,
            daily_limit=settings.accounts_daily,
        )
        return m.AccountSession(
            account_id=account_id,
            token=token,
            is_demo=False,
            warning="Without a saved recovery code, you cannot recover a lost account.",
        )


@router.delete("/account", status_code=204)
def delete_account(t: Session):
    Store(t).lock()
    t.db.execute("DELETE FROM users WHERE id=%s", (t.user_id,))
    scopes = [
        f"{name}:user:{t.user_id}"
        for name in ("speech", "agents", "recovery", "voice", "docs")
    ]
    t.db.execute("DELETE FROM quota WHERE scope=ANY(%s)", (scopes,))
    return Response(status_code=204)


@router.get("/profile")
def profile(t: Session) -> m.Profile:
    return Store(t).profile()


@router.put("/profile")
def update_profile(t: Session, body: m.Profile) -> m.Profile:
    return Store(t).update_profile(
        body.model_copy(update={"balance_as_of": accepted_time(body.balance_as_of)})
    )


@router.post("/consents", status_code=204)
def consent(t: Session, key: Key, body: m.ConsentRequest):
    return once(
        t, key, "consents", body, lambda: Store(t).consent(body), status_code=204
    )


@router.post("/captures/manual", response_model=m.CaptureResult)
def manual(t: Session, key: Key, body: m.CaptureManual):
    store = Store(t)

    # Only normalize after once() hashes the original request.
    def apply():
        return store.capture(
            key, body.model_copy(update={"event_time": accepted_time(body.event_time)})
        )

    return once(t, key, "manual", body, apply)


@router.post("/captures/notification", response_model=m.CaptureResult)
def notification(t: Session, key: Key, body: m.CaptureNotification):
    store = Store(t)

    def apply():
        store.lock()
        allowed = t.db.execute(
            """SELECT is_demo OR EXISTS(SELECT 1 FROM consents
            WHERE purpose='notification_capture' AND revoked_at IS NULL)
            FROM users WHERE id=%s""",
            (t.user_id,),
        ).fetchone()[0]
        if not allowed:
            raise ApiError(
                403,
                "CONSENT_REQUIRED",
                "Allow notification capture first",
                details={"purpose": "notification_capture"},
            )
        return store.capture(key, body)

    return once(t, key, "notification", body, apply)


@router.get("/captures/{capture_id}")
def capture(t: Session, capture_id: UUID) -> m.CaptureStatus:
    return Store(t).status(capture_id)


@router.get("/transactions")
def transactions(t: Session) -> m.TransactionList:
    return m.TransactionList(items=Store(t).transactions())


@router.get("/transactions/{tx_id}")
def transaction(t: Session, tx_id: UUID) -> m.TransactionDetail:
    return Store(t).detail(tx_id)


@router.put("/transactions/{tx_id}")
def edit(
    t: Session, tx_id: UUID, version: Version, body: m.CaptureManual
) -> m.TransactionDetail:
    final = body.model_copy(
        update={"event_time": accepted_time(body.event_time, reviewed=True)}
    )
    return Store(t).edit(tx_id, version, final)


@router.delete("/transactions/{tx_id}", status_code=204)
def delete(t: Session, tx_id: UUID, version: Version):
    # Kept as deleted, so the same alert arriving again does not bring it back.
    Store(t).undo(tx_id, version)
    return Response(status_code=204)


@router.post("/transactions/{tx_id}/undo", response_model=m.TransactionDetail)
def undo(t: Session, key: Key, tx_id: UUID, version: Version):
    return once(t, key, f"undo/{tx_id}", version, lambda: Store(t).undo(tx_id, version))


@router.post("/transactions/{tx_id}/split", response_model=m.TransactionList)
def split(t: Session, key: Key, tx_id: UUID, version: Version):
    return once(
        t, key, f"split/{tx_id}", version, lambda: Store(t).split(tx_id, version)
    )


@router.get("/drafts")
def drafts(t: Session) -> m.DraftList:
    return Store(t).drafts()


@router.post("/drafts/confirm-many", response_model=m.CaptureResultList)
def confirm_many(t: Session, key: Key, body: m.DraftConfirmMany):
    return once(
        t, key, "confirm-many", body, lambda: Store(t).confirm_many(body.drafts)
    )


@router.post("/drafts/{draft_id}/confirm", response_model=m.CaptureResult)
def confirm(
    t: Session, key: Key, draft_id: UUID, version: Version, body: m.DraftConfirm
):
    def apply():
        final = body.final.model_copy(
            update={"event_time": accepted_time(body.final.event_time, reviewed=True)}
        )
        return Store(t).resolve(
            draft_id, version, body.model_copy(update={"final": final})
        )

    return once(
        t,
        key,
        f"confirm/{draft_id}",
        [version, body],
        apply,
    )


@router.post("/drafts/{draft_id}/reject", status_code=204)
def reject(t: Session, key: Key, draft_id: UUID, version: Version):
    return once(
        t,
        key,
        f"reject/{draft_id}",
        version,
        lambda: Store(t).resolve(draft_id, version),
        status_code=204,
    )


@router.get("/safe-to-spend")
def safe(t: Session, language: m.Language = "en-IN") -> m.SafeToSpend:
    return Store(t).call("safe", language=language, read_only=True)


@router.post("/affordability", response_model=m.AffordabilityResponse)
def affordability(t: Session, key: Key, body: m.AffordabilityRequest):
    def apply():
        from .speech import render_verdict

        result, spoken = render_verdict(Store(t), body)
        t.db.execute(
            """INSERT INTO verdicts(id,user_id,ledger_version,result)
            VALUES (%s,%s,%s,%s)""",
            (
                result.verdict_id,
                t.user_id,
                result.ledger_version,
                Jsonb(
                    {
                        "language": body.language,
                        "spoken": spoken,
                        "response": result.model_dump(mode="json"),
                    }
                ),
            ),
        )
        return result

    return once(t, key, "affordability", body, apply)


@router.post("/speech", response_model=m.SpeechResponse)
def speech(request: Request, t: Session, key: Key, body: m.SpeechRequest):
    from .speech import speak

    return once(t, key, "speech", body, lambda: speak(request, t, body))
