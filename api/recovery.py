from hashlib import sha256
from secrets import choice, token_urlsafe

from fastapi import APIRouter, Request, Response

from contracts.models import AccountSession, RecoveryCode

from .db import set_owner
from .errors import ApiError
from .hosting import visitor
from .routes import Session
from .speech import allow_request

router = APIRouter()


@router.post("/account/recovery-code")
def rotate(t: Session, response: Response) -> RecoveryCode:
    response.headers["Cache-Control"] = "no-store"
    if not t.db.execute(
        "SELECT 1 FROM users WHERE id=%s AND NOT is_demo", (t.user_id,)
    ).fetchone():
        raise ApiError(403, "CONSENT_REQUIRED", "A private account is required")
    if not allow_request(t.db, f"recovery:user:{t.user_id}", 10):
        raise ApiError(429, "RATE_LIMITED", "Try again later", retry_after=3600)
    code = "".join(choice("0123456789ABCDEFGHJKMNPQRSTVWXYZ") for _ in range(26))
    t.db.execute(
        """INSERT INTO recovery_codes VALUES (%s,%s)
        ON CONFLICT(user_id) DO UPDATE SET digest=excluded.digest""",
        (t.user_id, sha256(code.encode()).digest()),
    )
    return RecoveryCode(
        recovery_code="-".join(
            (code[:5], code[5:10], code[10:15], code[15:20], code[20:])
        )
    )


@router.post("/account/recover")
def recover(body: RecoveryCode, request: Request, response: Response) -> AccountSession:
    response.headers["Cache-Control"] = "no-store"
    settings = request.app.state.settings
    # Failed attempts must count even if the recovery transaction rolls back.
    scope = "recovery:ip:" + sha256(visitor(request).encode()).hexdigest()
    with settings.connect() as db:
        if not allow_request(db, scope, 10):
            raise ApiError(429, "RATE_LIMITED", "Try again later", retry_after=3600)
    invalid = ApiError(401, "UNAUTHENTICATED", "Invalid or used recovery code")
    code = body.recovery_code.upper().replace("-", "").replace(" ", "")
    digest = sha256(code.encode()).digest()
    with settings.connect() as db:
        db.execute("SELECT set_config('app.recovery_digest',%s,true)", (digest.hex(),))
        row = db.execute(
            "SELECT user_id FROM recovery_codes WHERE digest=%s", (digest,)
        ).fetchone()
        if not row:
            raise invalid
        owner = row[0]
        set_owner(db, owner)
        if not db.execute(
            "SELECT 1 FROM users WHERE id=%s AND NOT is_demo FOR UPDATE", row
        ).fetchone():
            raise invalid
        if not db.execute(
            "DELETE FROM recovery_codes WHERE user_id=%s AND digest=%s RETURNING user_id",
            (owner, digest),
        ).fetchone():
            raise invalid
        db.execute("DELETE FROM sessions WHERE user_id=%s", row)
        token = token_urlsafe(32)
        db.execute(
            "INSERT INTO sessions(user_id,token_hash,expires_at) VALUES (%s,%s,'infinity')",
            (owner, sha256(token.encode()).digest()),
        )
        account_id = db.execute(
            "SELECT id FROM accounts WHERE user_id=%s", row
        ).fetchone()[0]
        return AccountSession(
            account_id=account_id,
            token=token,
            is_demo=False,
            warning="Save a new recovery code. The previous code has been used.",
        )
