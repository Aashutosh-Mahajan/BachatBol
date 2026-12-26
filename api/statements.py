"""GET /statements/next: should the app ask for a bank statement, and for which month?

A month counts as covered only by the days the statements themselves cover.
"""

import os
from datetime import UTC, date, datetime, timedelta
from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Request

from contracts import models as m

from .session import Tenant, current_tenant

IST = ZoneInfo("Asia/Kolkata")
# Some statements show only days with payments, so a quiet first or last day is not a gap.
QUIET_DAYS = 3
# A longer span, or a day after the upload, means a date was misread.
MAX_SPAN = timedelta(days=400)

statements_router = APIRouter()


def last_month(today: date) -> tuple[date, date]:
    end = today.replace(day=1) - timedelta(days=1)
    return end.replace(day=1), end


def covered(start: date, end: date, read: list[tuple[date, date, date]]) -> bool:
    """read holds (first day, last day, upload day) of each statement.

    A statement uploaded before the month ended cannot vouch for quiet days at its end.
    """
    due = start
    vouched = False
    for first, last, uploaded in sorted(read):
        if last < start or first > end:
            continue
        if last > uploaded or last - first > MAX_SPAN:
            continue
        if (first - due).days > QUIET_DAYS:
            return False
        if last + timedelta(days=1) >= due:
            due = last + timedelta(days=1)
            vouched = uploaded > end
    missing = (end - due).days + 1
    return missing <= (QUIET_DAYS if vouched else 0)


def next_statement(today: date, read: list[tuple[date, date, date]]) -> m.StatementNext:
    start, end = last_month(today)
    if covered(start, end, read):
        return m.StatementNext(ask=False, month=None, reason=None)
    return m.StatementNext(
        ask=True, month=f"{start:%Y-%m}", reason="monthly" if read else "setup"
    )


def _reader_on(app) -> bool:
    return getattr(app.state, "document_provider", None) is not None and all(
        int(os.getenv(name, "0")) > 0
        for name in ("SARVAM_DAILY_CAP_PAISE", "DOCUMENTS_DAILY_CAP_PAISE")
    )


@statements_router.get("/statements/next")
def statement_next(
    request: Request, t: Annotated[Tenant, Depends(current_tenant, scope="function")]
) -> m.StatementNext:
    demo = t.db.execute(
        "SELECT is_demo FROM users WHERE id=%s", (t.user_id,)
    ).fetchone()[0]
    # Nobody should be asked for a real statement in the demo, or for one we cannot read.
    if demo or not _reader_on(request.app):
        return m.StatementNext(ask=False, month=None, reason=None)
    rows = t.db.execute(
        """SELECT c.result->'statement'->>'from_day',c.result->'statement'->>'to_day',r.saved_at
        FROM captures c JOIN requests r ON r.user_id=c.user_id AND r.key=c.idempotency_key
        WHERE c.user_id=%s AND c.result->'statement'->>'from_day' IS NOT NULL
        AND c.result->'statement'->>'to_day' IS NOT NULL""",
        (t.user_id,),
    ).fetchall()
    read = [
        (date.fromisoformat(a), date.fromisoformat(b), at.astimezone(IST).date())
        for a, b, at in rows
    ]
    return next_statement(datetime.now(UTC).astimezone(IST).date(), read)
