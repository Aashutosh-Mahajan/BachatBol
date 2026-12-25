import logging
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from secrets import token_urlsafe
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

import psycopg
from fastapi import Request
from psycopg.types.json import Jsonb

from services import demo_history

from .db import set_owner
from .errors import ApiError


@dataclass(frozen=True)
class Tenant:
    db: psycopg.Connection
    user_id: UUID


def issue_session(
    db,
    client_ip: str,
    limit: int,
    now: datetime | None = None,
    *,
    demo: bool,
    daily_limit: int = 1000,
):
    now = now or datetime.now(UTC)
    bucket = now.replace(minute=0, second=0, microsecond=0)
    scope = ("demo:" if demo else "account:") + sha256(client_ip.encode()).hexdigest()
    used = db.execute(
        """INSERT INTO quota(scope,bucket,used) VALUES (%s,%s,1)
        ON CONFLICT(scope,bucket) DO UPDATE SET used=quota.used+1 RETURNING used""",
        (scope, bucket),
    ).fetchone()[0]
    if used > limit:
        raise ApiError(
            429,
            "RATE_LIMITED",
            "Too many demo sessions" if demo else "Too many accounts",
            retry_after=max(
                1, int((bucket + timedelta(hours=1) - now).total_seconds())
            ),
        )
    if not demo:
        midnight = now.astimezone(ZoneInfo("Asia/Kolkata")).replace(
            hour=0, minute=0, second=0, microsecond=0
        )
        total = db.execute(
            """INSERT INTO quota VALUES ('accounts:daily',%s,1)
            ON CONFLICT(scope,bucket) DO UPDATE SET used=quota.used+1 RETURNING used""",
            (midnight,),
        ).fetchone()[0]
        if total in {(daily_limit * 4 + 4) // 5, daily_limit}:
            logging.getLogger("uvicorn.error").warning(
                "daily account quota used=%d limit=%d", total, daily_limit
            )
        if total > daily_limit:
            raise ApiError(
                429,
                "RATE_LIMITED",
                "Too many accounts",
                retry_after=max(
                    1, int((midnight + timedelta(days=1) - now).total_seconds())
                ),
            )
    owner, token = uuid4(), token_urlsafe(32)
    expires = now + timedelta(hours=24) if demo else None
    today = now.astimezone(ZoneInfo("Asia/Kolkata")).date()
    set_owner(db, owner)
    db.execute(
        "INSERT INTO users(id,is_demo,expires_at) VALUES (%s,%s,%s)",
        (owner, demo, expires),
    )
    db.execute(
        "INSERT INTO sessions(user_id,token_hash,expires_at) VALUES (%s,%s,coalesce(%s::timestamptz,'infinity'))",
        (owner, sha256(token.encode()).digest(), expires),
    )
    if not demo:
        account_id = db.execute(
            "INSERT INTO accounts(user_id) VALUES (%s) RETURNING id", (owner,)
        ).fetchone()[0]
        return token, account_id
    db.execute(
        """INSERT INTO accounts(user_id,balance_paise,as_of,next_income_date,
               income_confirmed,next_income_paise,buffer_paise,daily_essentials_paise,
               ledger_snapshot)
               VALUES (%s,3000000,%s,%s,true,6000000,100000,40000,%s)""",
        (
            owner,
            now - timedelta(minutes=10),
            today + timedelta(days=10),
            # Two months of invented payments, all before today, so today's numbers stay the same.
            Jsonb(
                {"transactions": [t.model_dump(mode="json") for t in demo_history(now)]}
            ),
        ),
    )
    db.execute(
        "INSERT INTO bills(user_id,name,amount_paise,due_date) VALUES (%s,'Rent',800000,%s)",
        (owner, today + timedelta(days=3)),
    )
    db.execute(
        """INSERT INTO goals(user_id,name,target_paise,allocation_per_cycle_paise)
        VALUES (%s,'Emergency fund',2400000,200000)""",
        (owner,),
    )
    return token, expires


def issue_demo(db, client_ip: str, limit: int, now: datetime | None = None):
    return issue_session(db, client_ip, limit, now, demo=True)


def current_tenant(request: Request):
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    unauthorized = ApiError(
        401, "UNAUTHENTICATED", "A valid bearer session is required"
    )
    if scheme.lower() != "bearer" or not token:
        raise unauthorized
    digest = sha256(token.encode()).digest()
    with request.app.state.settings.connect() as db:
        db.execute("SELECT set_config('app.token_hash',%s,true)", (digest.hex(),))
        row = db.execute(
            """SELECT user_id FROM sessions WHERE token_hash=%s
            AND revoked_at IS NULL AND expires_at > now()""",
            (digest,),
        ).fetchone()
        if not row:
            raise unauthorized
        set_owner(db, row[0])
        # Lock the parent before account rows or replay keys. Ordinary requests
        # can coexist, but must recheck existence after a concurrent deletion.
        lock = " FOR UPDATE" if request.method == "DELETE" else " FOR KEY SHARE"
        if not db.execute(
            "SELECT 1 FROM users WHERE id=%s AND (expires_at IS NULL OR expires_at > now())"
            + lock,
            row,
        ).fetchone():
            raise unauthorized
        # Recovery may have revoked this session while we waited for the user.
        if not db.execute(
            """SELECT 1 FROM sessions WHERE user_id=%s AND token_hash=%s
            AND revoked_at IS NULL AND expires_at > clock_timestamp()""",
            (row[0], digest),
        ).fetchone():
            raise unauthorized
        yield Tenant(db, row[0])
