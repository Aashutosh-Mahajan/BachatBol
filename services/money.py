"""Read-only calculations in integer paise, using the India calendar day."""

import json
from datetime import date, timedelta, timezone
from pathlib import Path
from uuid import uuid4

from contracts.models import (
    MAX_PAISE,
    AffordabilityRequest,
    AffordabilityResponse,
    Line,
    SafeToSpend,
)

from .state import Ledger, LedgerError

IST = timezone(timedelta(hours=5, minutes=30))
_FILE = json.loads(
    (Path(__file__).resolve().parents[1] / "contracts" / "sentences.json").read_text(
        encoding="utf8"
    )
)
TEXT, MONTHS = _FILE["sentences"], _FILE["months"]
# Moving money around, or paying a card for spending already counted, is not spending.
NOT_SPENDING = ("self_transfer", "atm", "wallet_topup", "card_bill")


SAMPLES = {"headphones", "phone", "groceries", "scooter", "laptop"}


def label(key, language, default):
    translations = TEXT.get(key, {})
    return translations.get(language) or translations.get("en-IN") or default


def _say(key, language, **values):
    # Resolve the sentence first so fallback dates and item names match it.
    if not TEXT[key].get(language):
        language = "en-IN"
    if "category_key" in values:
        values["category"] = _say(values.pop("category_key"), language)
    if str(values.get("item")).casefold() in SAMPLES:
        item = values["item"]
        values["item"] = label("item_" + item.casefold(), language, item)
    for field, value in values.items():
        if isinstance(value, date):
            values[field] = _date(value, language)
    return TEXT[key][language].format(**values)


def _money(n):
    whole, fraction = divmod(abs(n), 100)
    digits = str(whole)
    groups = [digits[-3:]]
    prefix = digits[:-3]
    while prefix:
        groups.append(prefix[-2:])
        prefix = prefix[:-2]
    grouped = ",".join(reversed(groups))
    return (
        ("-" if n < 0 else "") + f"₹{grouped}" + (f".{fraction:02}" if fraction else "")
    )


def _date(day, language):
    names = MONTHS.get(language) or MONTHS["en-IN"]
    if len(names) != 12 or not names[day.month - 1]:
        names = MONTHS["en-IN"]
    return f"{day.day} {names[day.month - 1]} {day.year}"


def _check(*numbers):
    if any(abs(n) > MAX_PAISE for n in numbers):
        raise LedgerError()


def _active(ledger, now):
    return [
        t
        for t in ledger.transactions
        if not t.deleted_at
        and t.event_time <= now
        and t.status in ("success", "pending")
    ]


def _refunds(ledger, active):
    """Money given back, by the payment it belongs to."""
    refunds = {}
    for t in active:
        if (
            t.status == "success"
            and t.direction == "credit"
            and t.txn_type == "refund"
            and t.id in ledger.refund_links
        ):
            original = ledger.refund_links[t.id]
            refunds[original] = refunds.get(original, 0) + t.amount_paise
    return refunds


def _owed(bill, active):
    """What is left of an unpaid bill after the payment linked to it."""
    paid = sum(
        t.amount_paise
        for t in active
        if t.direction == "debit" and t.id == bill.transaction_id
    )
    return 0 if bill.paid else max(0, bill.amount_paise - paid)


def _totals(ledger, now):
    p = ledger.profile
    today = now.astimezone(IST).date()
    balance, pending = p.balance_paise, 0
    spent, essential = 0, 0
    active = _active(ledger, now)
    refunds = _refunds(ledger, active)
    for t in active:
        debit = t.direction == "debit"
        if t.status == "success":
            if t.event_time > p.balance_as_of:
                balance += -t.amount_paise if debit else t.amount_paise
        elif debit and t.event_time > p.balance_as_of:
            pending += t.amount_paise

    reserved = {b.transaction_id for b in ledger.bills if b.transaction_id}
    bills = sum(
        _owed(b, active) for b in ledger.bills if b.due_date < p.next_income_date
    )
    for t in active:
        if (
            t.direction != "debit"
            or t.event_time.astimezone(IST).date() != today
            or t.txn_type in NOT_SPENDING
            or t.id in reserved
        ):
            continue
        amount = max(0, t.amount_paise - refunds.get(t.id, 0))
        if t.essential:
            essential += amount
        else:
            spent += amount
    _check(balance, bills, pending, spent, essential)
    lines = [
        Line(key=k, amount_paise=v)
        for k, v in (
            ("balance", balance),
            ("bills_due", -bills),
            ("goal_set_aside", -ledger.goal_paise),
            ("buffer", -p.buffer_paise),
            ("unreflected_pending", -pending),
        )
    ]
    return lines, spent, essential


def _allowance(pool, days, spent, reserve):
    cap = pool if reserve is None else pool - reserve
    return max(0, min(cap, (pool + spent) // days - spent))


def safe(ledger: Ledger, now, language=None) -> SafeToSpend:
    if now.utcoffset() is None:
        raise LedgerError()
    p = ledger.profile
    language = language or p.language
    today = now.astimezone(IST).date()
    age = now - p.balance_as_of if p.balance_as_of else None
    missing = []
    if p.balance_paise is None or age is None or age < timedelta(0):
        missing.append("balance")
    elif age > timedelta(days=7):
        missing.append("fresh_balance")
    if not p.next_income_date or p.next_income_date <= today:
        missing.append("next_income_date")
    common = {
        "missing": missing,
        "next_income_date": p.next_income_date,
        "as_of": p.balance_as_of,
        "ledger_version": ledger.version,
        "balance_age_minutes": None
        if age is None or age < timedelta(0)
        else age // timedelta(minutes=1),
        "is_stale": age is not None and age > timedelta(days=1),
    }
    if missing:
        return SafeToSpend(
            **common,
            status="need_info",
            home_state="need_info",
            message_text=_say("ask_" + missing[0], language),
            lines=[],
            safe_today_paise=None,
            pool_paise=None,
            shortfall_paise=None,
            spent_today_paise=None,
            days_left=None,
            essentials_set_aside_paise=None,
            essentials_shortfall_paise=None,
            essential_limit_today_paise=None,
            daily_guide_paise=None,
        )

    days = (p.next_income_date - today).days
    lines, spent, essential = _totals(ledger, now)
    pool = sum(line.amount_paise for line in lines)
    _check(pool)
    daily = p.daily_essentials_paise
    reserve = short = limit = guide = None
    if daily is not None:
        reserve = daily * (days - 1) + max(0, daily - essential)
        short = max(0, reserve - pool)
        _check(reserve, short)
        # Reconstruct today's opening allowance so paying in instalments cannot reset it.
        opening = max(0, (pool + spent + essential) // days)
        limit = max(0, min(pool, min(daily, opening) - essential))
    amount = _allowance(pool, days, spent, reserve)
    state = "normal"
    if short:
        state = "tight_month"
        guide = max(0, pool // days)
        message = _say(
            "home_tight_month", language, short=_money(short), guide=_money(guide)
        )
    elif amount:
        message = _say("home_safe_today", language, safe=_money(amount))
    elif reserve:
        state = "essentials_covered"
        message = _say("home_essentials_covered", language)
    else:
        message = _say("home_nothing_left", language)
    return SafeToSpend(
        **common,
        status="ok",
        home_state=state,
        message_text=message,
        lines=lines,
        safe_today_paise=amount,
        pool_paise=pool,
        shortfall_paise=max(0, -pool),
        days_left=days,
        spent_today_paise=spent,
        essentials_set_aside_paise=reserve,
        essentials_shortfall_paise=short,
        essential_limit_today_paise=limit,
        daily_guide_paise=guide,
    )


def _next_surplus(ledger, s):
    p = ledger.profile
    if not p.income_confirmed or not p.next_income_paise:
        return 0
    reserves = -sum(
        line.amount_paise
        for line in s.lines
        if line.key in ("buffer", "bills_due", "goal_set_aside")
    )
    return (
        p.next_income_paise
        - reserves
        - 30 * p.daily_essentials_paise
        - s.essentials_shortfall_paise
    )


def affordability(
    ledger: Ledger, request: AffordabilityRequest, now
) -> AffordabilityResponse:
    lang, price = request.language, request.price_paise
    s = safe(ledger, now, lang)
    pool, amount = s.pool_paise, s.safe_today_paise
    reserve, limit = s.essentials_set_aside_paise, s.essential_limit_today_paise
    common = {
        "verdict_id": uuid4(),
        "missing": s.missing,
        "essential": request.essential,
        "price_paise": price,
        "safe_today_paise": amount,
        "essentials_set_aside_paise": reserve,
        "essential_limit_today_paise": limit,
        "coach_text": None,
        "verify_status": "pass",
        "as_of": s.as_of,
        "balance_age_minutes": s.balance_age_minutes,
        "is_stale": s.is_stale,
        "ledger_version": ledger.version,
    }
    if s.missing:
        return AffordabilityResponse(
            **common,
            verdict="ASK",
            wait_until=None,
            wait_is_estimate=False,
            reason_code="missing_info",
            left_after_paise=None,
            lines=[],
            caution=False,
            safe_today_after_paise=None,
            reply_text=s.message_text,
        )

    wait = after = None
    caution = False
    if reserve is None:
        entries = [("safe_today", amount)]
        if price <= amount:
            verdict, reason, text = "BUY", "within_safe_today", "buy_within_today"
        elif price > pool:
            verdict, reason, text = "SKIP", "over_free_money", "skip"
        else:
            verdict, reason, text = "WAIT", "above_safe_today", "wait_until"
            wait = s.next_income_date - timedelta(
                days=min(s.days_left - 1, pool // price)
            )
    elif request.essential and (price <= limit or price > pool - reserve):
        entries = [("essential_limit", limit)]
        if price <= limit:
            verdict, reason, text = "BUY", "within_essential_limit", "buy_essential"
        else:
            verdict, reason, text = (
                "SKIP",
                "over_essential_limit",
                "essential_over_limit",
            )
    else:
        entries = [("pool", pool), ("essentials", -reserve)]
        if price <= pool - reserve:
            if price <= amount:
                verdict, reason, text = "BUY", "within_safe_today", "buy_within_today"
            else:
                verdict, reason, text = "BUY", "fits_spare_money", "buy_spare_money"
            caution = price * 2 > pool - reserve
        elif price <= _next_surplus(ledger, s):
            verdict, reason, text = "WAIT", "fits_next_cycle", "wait_next_income"
            wait = s.next_income_date
        else:
            verdict, text = "SKIP", "skip"
            reason = "over_free_money" if price > pool else "would_use_essentials"
    entries.append(("price", -price))
    left = sum(value for _, value in entries)
    _check(left)
    reply = _say(
        text,
        lang,
        item=request.item,
        price=_money(price),
        date=wait or "",
        limit=_money(limit or 0),
        essentials=_money(reserve or 0),
    )
    if verdict == "BUY":
        new_reserve = reserve
        if request.essential and reserve is not None:
            new_reserve = max(
                ledger.profile.daily_essentials_paise * (s.days_left - 1),
                reserve - price,
            )
        after = _allowance(
            pool - price,
            s.days_left,
            s.spent_today_paise + (0 if request.essential else price),
            new_reserve,
        )
        reply += " " + _say(
            "buy_effect", lang, before=_money(amount), after=_money(after)
        )
        if caution:
            reply += " " + _say("buy_caution", lang, left=_money(left))
    return AffordabilityResponse(
        **common,
        verdict=verdict,
        wait_until=wait,
        wait_is_estimate=reason == "fits_next_cycle",
        reason_code=reason,
        left_after_paise=left,
        lines=[Line(key=k, amount_paise=v) for k, v in entries],
        caution=caution,
        safe_today_after_paise=after,
        reply_text=reply,
    )
