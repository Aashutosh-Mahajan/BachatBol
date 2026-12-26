"""Email and password sign-in for a few fixed accounts. There is no sign-up.

LOGIN_EMAILS          comma-separated addresses that may sign in
LOGIN_PASSWORD_HASH   the salted hash of their shared password, never the password itself

Without both settings sign-in is off. Make a hash at a hidden prompt: python -m api.login
"""

import os
from base64 import b64decode, b64encode
from hashlib import scrypt, sha256
from hmac import compare_digest
from secrets import token_bytes, token_urlsafe
from uuid import uuid4

from fastapi import APIRouter, Request, Response

from contracts.models import AccountSession, LoginRequest

from .db import set_owner
from .errors import ApiError
from .hosting import visitor
from .speech import allow_request

router = APIRouter()
TRIES_PER_HOUR = 10


def _derive(password: str, salt: bytes) -> bytes:
    return scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1, dklen=32)


def hash_password(password: str) -> str:
    salt = token_bytes(16)
    return ".".join(b64encode(part).decode() for part in (salt, _derive(password, salt)))


def _matches(password: str, saved: str) -> bool:
    salt, digest = (b64decode(part, validate=True) for part in saved.split("."))
    return compare_digest(_derive(password, salt), digest)


@router.post("/account/login")
def login(body: LoginRequest, request: Request, response: Response) -> AccountSession:
    response.headers["Cache-Control"] = "no-store"
    emails = {
        e.strip().lower() for e in os.getenv("LOGIN_EMAILS", "").split(",") if e.strip()
    }
    saved = os.getenv("LOGIN_PASSWORD_HASH", "").strip()
    if not emails or not saved:
        raise ApiError(404, "NOT_FOUND", "Sign-in is not available")
    settings = request.app.state.settings
    # Counted in its own transaction, so a refused attempt still counts.
    scope = "login:ip:" + sha256(visitor(request).encode()).hexdigest()
    with settings.connect() as db:
        if not allow_request(db, scope, TRIES_PER_HOUR):
            raise ApiError(429, "RATE_LIMITED", "Try again later", retry_after=3600)
    email = body.email.strip().lower()
    # Always do the slow comparison, so timing does not tell which addresses exist.
    if not _matches(body.password.get_secret_value(), saved) or email not in emails:
        raise ApiError(401, "UNAUTHENTICATED", "Wrong email or password")
    with settings.connect() as db:
        # One sign-in per address at a time, so two devices cannot make two accounts.
        db.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,51))", (email,))
        db.execute("SELECT set_config('app.login_email',%s,true)", (email,))
        row = db.execute("SELECT user_id FROM logins WHERE email=%s", (email,)).fetchone()
        if row:
            set_owner(db, row[0])
            # The account may be deleted while we wait for this lock.
            row = db.execute(
                "SELECT id FROM users WHERE id=%s FOR KEY SHARE", row
            ).fetchone()
        owner = row[0] if row else uuid4()
        if not row:
            set_owner(db, owner)
            db.execute("INSERT INTO users(id,is_demo) VALUES (%s,false)", (owner,))
            db.execute("INSERT INTO accounts(user_id) VALUES (%s)", (owner,))
            db.execute("INSERT INTO logins(email,user_id) VALUES (%s,%s)", (email, owner))
        token = token_urlsafe(32)
        db.execute(
            "INSERT INTO sessions(user_id,token_hash,expires_at) VALUES (%s,%s,'infinity')",
            (owner, sha256(token.encode()).digest()),
        )
        account_id = db.execute(
            "SELECT id FROM accounts WHERE user_id=%s", (owner,)
        ).fetchone()[0]
    return AccountSession(
        account_id=account_id,
        token=token,
        is_demo=False,
        warning="Anyone who knows this password can open this account.",
    )


if __name__ == "__main__":
    from getpass import getpass

    print(hash_password(getpass("Password: ")))
