"""Forecast, leaks and spending: read-only calculations in integer paise. No model is used."""

import re
from calendar import monthrange
from datetime import date, timedelta

from contracts.models import (
    Forecast,
    ForecastBill,
    ForecastDay,
    ForecastPoint,
    ForecastPurchase,
    ForecastSeries,
    Leak,
    LeakList,
    LeakPayment,
    Recap,
    Spending,
    SpendingCategory,
)

from .money import (
    IST,
    NOT_SPENDING,
    _active,
    _allowance,
    _check,
    _money,
    _owed,
    _refunds,
    _say,
    _totals,
    safe,
)
from .state import Ledger, LedgerError

FORECAST_DAYS = 30
LEAK_DAYS = 90
RECENT_DAYS = 30


def _today(now):
    if now.utcoffset() is None:
        raise LedgerError()
    return now.astimezone(IST).date()


def _add_month(day, keep):
    """The same day next month. `keep` is the original day, so the 31st comes back after February."""
    year, month = (day.year + 1, 1) if day.month == 12 else (day.year, day.month + 1)
    return date(year, month, min(keep, monthrange(year, month)[1]))


# ---------- forecast ----------


def _bills(ledger, active, today, until):
    """(day, bill) for every unpaid bill up to `until`, with next months' copies of monthly ones."""
    found = []
    for bill in ledger.bills:
        if bill.paid:
            continue
        owed = _owed(bill, active)
        due, keep = bill.due_date, bill.day or bill.due_date.day
        while due <= until:
            if owed:
                item = ForecastBill(bill_id=bill.id, name=bill.name, amount_paise=owed)
                found.append((max(due, today), item))
            if bill.repeats == "once":
                break
            due, owed = _add_month(due, keep), bill.amount_paise
    return found


def _series(ledger, now, today, s, purchase):
    p = ledger.profile
    daily = p.daily_essentials_paise
    counted = _income_counted(p)
    paydays = [p.next_income_date]
    while paydays[-1] <= today + timedelta(days=FORECAST_DAYS):
        paydays.append(_add_month(paydays[-1], p.next_income_date.day))
    bills = _bills(ledger, _active(ledger, now), today, paydays[-1])
    lines, spent, essential = _totals(ledger, now)
    balance = sum(
        x.amount_paise for x in lines if x.key in ("balance", "unreflected_pending")
    )
    aside = p.buffer_paise + ledger.goal_paise

    days = []
    for n in range(FORECAST_DAYS):
        day = today + timedelta(days=n)
        income = p.next_income_paise if counted and day in paydays else 0
        due = [b for d, b in bills if d == day]
        price = purchase.price_paise if purchase and purchase.buy_on == day else 0
        payday = next(d for d in paydays if d > day)
        left = (payday - day).days
        balance += income
        already = spent if n == 0 else 0
        needs = daily or 0
        if n == 0:
            needs = max(0, needs - essential)
        if n == 0 and not price:
            amount = s.safe_today_paise
        elif day >= p.next_income_date and not counted:
            amount = None
        else:
            pool = s.pool_paise
            if n:
                pool = balance - aside
                pool -= sum(b.amount_paise for d, b in bills if day <= d < payday)
            reserve = None if daily is None else daily * (left - 1) + needs
            amount = _allowance(pool - price, left, already + price, reserve)
        balance -= sum(b.amount_paise for b in due) + needs + price
        _check(balance)
        days.append(
            ForecastDay(
                date=day,
                safe_paise=amount,
                balance_paise=balance,
                bills=due,
                income_paise=income,
            )
        )
    low = min(days, key=lambda d: d.balance_paise)
    return ForecastSeries(
        days=days,
        lowest=ForecastPoint(date=low.date, balance_paise=low.balance_paise),
        runs_out_on=next((d.date for d in days if d.balance_paise < 0), None),
    )


def _income_counted(profile):
    return bool(profile.income_confirmed and profile.next_income_paise)


def forecast(
    ledger: Ledger, now, language=None, purchase: ForecastPurchase | None = None
) -> Forecast:
    today = _today(now)
    p = ledger.profile
    language = language or p.language
    last = today + timedelta(days=FORECAST_DAYS - 1)
    if purchase and not today <= purchase.buy_on <= last:
        raise LedgerError()
    s = safe(ledger, now, language)
    base = after = None
    text = s.message_text
    if not s.missing:
        base = _series(ledger, now, today, s, None)
        values = {}
        if purchase:
            after = _series(ledger, now, today, s, purchase)
            values = {
                "item": purchase.item,
                "price": _money(purchase.price_paise),
                "purchase_date": purchase.buy_on,
            }
        shown, suffix = after or base, "_with_purchase" if purchase else ""
        if shown.runs_out_on:
            text = _say(
                "forecast_runs_out" + suffix, language, date=shown.runs_out_on, **values
            )
        else:
            text = _say(
                "forecast_low" + suffix,
                language,
                low=_money(shown.lowest.balance_paise),
                date=shown.lowest.date,
                **values,
            )
        if not _income_counted(p) and p.next_income_date <= last:
            text += " " + _say("forecast_income_not_counted", language)
    return Forecast(
        status="need_info" if s.missing else "ok",
        missing=s.missing,
        message_text=text,
        base=base,
        purchase=purchase,
        with_purchase=after,
        income_counted=_income_counted(p),
        as_of=s.as_of,
        is_stale=s.is_stale,
        ledger_version=ledger.version,
    )


# ---------- leaks ----------

# A shop can be called "Charge Zone", so a fee needs a word that says what it is for.
FEE = re.compile(
    r"\b(late|overdue|bounced?|penal|minimum balance|atm|convenience|platform|delivery|annual|card"
    r"|processing|service|bank|handling|cash withdrawal|sms)\b.*\b(fees?|charges?)\b"
    r"|\b(penalty|surcharge)\b|शुल्क|जुर्माना",
    re.IGNORECASE,
)
# Loans, savings, insurance, school and milk are never a leak, whatever the category says.
NEED = re.compile(
    r"\b(emi|loans?|finance|finserv|mutual fund|sip|insurance|assurance|lic|school|college|tuition"
    r"|society|maintenance|hostel|milk|dairy|doodh)\b|स्कूल|विद्यालय|दूध|बीमा|किस्त",
    re.IGNORECASE,
)
# Advice to cancel needs a clear subscription: marked entertainment, or one of these names.
SUBSCRIPTION = re.compile(
    r"\b(netflix|hotstar|jiohotstar|spotify|prime video|amazon prime|youtube premium|zee5|sonyliv"
    r"|sony liv|gaana|jiosaavn|audible|apple music|apple tv|icloud|google one|canva|chatgpt)\b",
    re.IGNORECASE,
)
SMALL_KINDS = ("food", "shopping", "entertainment")
# Needs and money sent to people are never called leaks.
NEVER_LEAK = ("rent", "bills", "groceries", "health", "education", "transfer")
SMALL_PAISE = 20000


def _key(name):
    return " ".join((name or "").casefold().split())


def _monthly(days):
    return len(days) >= 2 and all(
        25 <= (b - a).days <= 35 for a, b in zip(days, days[1:])
    )


def _merchant_leak(rows, today):
    """The leak in one merchant's payments, oldest first: (kind, cost a month, evidence, confidence)."""
    days = [r[1] for r in rows]
    amounts = [r[2] for r in rows]
    # Unmarked payments may be a need or a person, so they are never called a leak.
    clear = all(r[0].category == "entertainment" for r in rows) or SUBSCRIPTION.search(
        rows[-1][0].merchant
    )
    if clear and (today - days[-1]).days <= 35:
        groups = [[rows[0]]]
        for row in rows[1:]:
            near = (row[1] - groups[-1][0][1]).days <= 3
            groups[-1].append(row) if near else groups.append([row])
        if (
            all(len(g) == 2 for g in groups)
            and len(set(amounts)) == 1
            and _monthly([g[0][1] for g in groups])
        ):
            return "duplicate_subscription", amounts[0], rows, 0.7
        if _monthly(days):
            old, new = amounts[0], amounts[-1]
            if old == new and len(set(amounts)) == 1:
                return "repeat_autopay", new, rows, 0.8 if len(rows) > 2 else 0.6
            # One step up, by at most double: two unrelated purchases rarely look like that.
            if old < new <= 2 * old and amounts == sorted(amounts) and len(set(amounts)) == 2:
                return "price_rise", new - old, rows, 0.8 if len(rows) > 2 else 0.6
    recent = [r for r in rows if (today - r[1]).days < RECENT_DAYS]
    if (
        len(recent) >= 4
        and max(r[2] for r in recent) <= SMALL_PAISE
        and all(r[0].category in SMALL_KINDS for r in recent)
    ):
        return "small_daily_spends", sum(r[2] for r in recent), recent, 0.7
    return None


def leaks(ledger: Ledger, now, language=None) -> LeakList:
    today = _today(now)
    language = language or ledger.profile.language
    active = _active(ledger, now)
    refunds = _refunds(ledger, active)
    seen = [t.event_time.astimezone(IST).date() for t in active]
    if not seen or (today - min(seen)).days < RECENT_DAYS:
        return LeakList(
            status="not_enough_data",
            items=[],
            total_yearly_paise=0,
            checked_from=None,
            checked_to=None,
            ledger_version=ledger.version,
        )
    start = max(min(seen), today - timedelta(days=LEAK_DAYS - 1))
    known = {b.transaction_id for b in ledger.bills if b.transaction_id}
    names = {_key(b.name) for b in ledger.bills}
    fees, merchants = [], {}
    for t in sorted(active, key=lambda t: (t.event_time, str(t.id))):
        day = t.event_time.astimezone(IST).date()
        amount = t.amount_paise - refunds.get(t.id, 0)
        if (
            t.direction != "debit"
            or t.status != "success"
            or t.txn_type not in ("spend", "unknown")
            or t.essential
            or t.category in NEVER_LEAK
            or t.id in known
            or _key(t.merchant) in names
            or NEED.search(t.merchant or "")
            or day < start
            or amount <= 0
        ):
            continue
        if t.merchant and FEE.search(t.merchant):
            if (today - day).days < RECENT_DAYS:
                fees.append((t, day, amount))
        elif t.merchant:
            merchants.setdefault(_key(t.merchant), []).append((t, day, amount))

    found = [(k, _merchant_leak(rows, today)) for k, rows in merchants.items()]
    if fees:
        found.append(("", ("fee", sum(r[2] for r in fees), fees, 0.9)))
    steps = {
        "repeat_autopay": "leak_step_cancel",
        "duplicate_subscription": "leak_step_cancel",
        "price_rise": "leak_step_price_rise",
        "small_daily_spends": "leak_step_small_spends",
        "fee": "leak_step_fee",
    }
    items = []
    for key, leak in found:
        if not leak:
            continue
        kind, monthly, rows, confidence = leak
        _check(monthly * 12)
        name = None if kind == "fee" else rows[-1][0].merchant
        text = _say(
            "leak_" + kind,
            language,
            merchant=name,
            amount=_money(monthly),
            before=_money(rows[0][2]),
            after=_money(rows[-1][2]),
        )
        items.append(
            Leak(
                id=f"{kind}:{key.replace(' ', '-')}"[:80].rstrip(":"),
                kind=kind,
                merchant=name,
                finding_text=text,
                evidence=[
                    LeakPayment(
                        transaction_id=t.id,
                        event_time=t.event_time,
                        merchant=t.merchant,
                        amount_paise=amount,
                    )
                    for t, _, amount in rows
                ],
                monthly_paise=monthly,
                yearly_paise=monthly * 12,
                confidence=confidence,
                next_step_text=_say(steps[kind], language),
            )
        )
    items.sort(key=lambda x: (-x.yearly_paise, x.id))
    return LeakList(
        status="ok",
        items=items,
        total_yearly_paise=sum(x.yearly_paise for x in items),
        checked_from=start,
        checked_to=today,
        ledger_version=ledger.version,
    )


# ---------- spending ----------


def _spent(ledger, active):
    """(day, category, amount after refunds) for every payment that is spending."""
    refunds = _refunds(ledger, active)
    for t in active:
        if t.direction == "debit" and t.txn_type not in NOT_SPENDING:
            yield (
                t.event_time.astimezone(IST).date(),
                t.category or "other",
                max(0, t.amount_paise - refunds.get(t.id, 0)),
            )


def spending(ledger: Ledger, now, language=None) -> Spending:
    today = _today(now)
    language = language or ledger.profile.language
    first = today.replace(day=1)
    last_end = first - timedelta(days=1)
    last_first = last_end.replace(day=1)
    last_to = last_end.replace(day=min(today.day, last_end.day))
    this, last, had_last = {}, {}, False
    for day, category, amount in _spent(ledger, _active(ledger, now)):
        had_last |= last_first <= day <= last_end
        if day >= first:
            this[category] = this.get(category, 0) + amount
        elif last_first <= day <= last_to:
            last[category] = last.get(category, 0) + amount
    order = sorted(
        {c for c in this if this[c]} | {c for c in last if last[c] and had_last},
        key=lambda c: (-this.get(c, 0), -last.get(c, 0), c),
    )
    total, before = sum(this.values()), sum(last.values())
    _check(total, before)
    if had_last:
        change = {c: this.get(c, 0) - last.get(c, 0) for c in order}
        top = max(order, key=lambda c: abs(change[c]), default=None)
        if top is None or not change[top]:
            text = _say("spending_same", language)
        else:
            text = _say(
                "spending_more" if change[top] > 0 else "spending_less",
                language,
                category_key="category_" + top,
                amount=_money(abs(change[top])),
            )
    elif total:
        text = _say("spending_first_month", language, total=_money(total))
    else:
        text = _say("spending_none", language)
    return Spending(
        status="ok" if had_last else "not_enough_data",
        this_month_from=first,
        this_month_to=today,
        last_month_from=last_first if had_last else None,
        last_month_to=last_to if had_last else None,
        items=[
            SpendingCategory(
                category=c,
                this_month_paise=this.get(c, 0),
                last_month_paise=last.get(c, 0) if had_last else None,
            )
            for c in order
        ],
        this_month_total_paise=total,
        last_month_total_paise=before if had_last else None,
        finding_text=text,
        ledger_version=ledger.version,
    )


# ---------- weekly recap ----------


def recap(ledger: Ledger, now, language=None) -> Recap:
    """The last seven days in a few lines to read or hear. No shop name, so it can be spoken."""
    today = _today(now)
    language = language or ledger.profile.language
    start = today - timedelta(days=6)
    active = _active(ledger, now)
    kinds, before = {}, 0
    for day, category, amount in _spent(ledger, active):
        if day >= start:
            kinds[category] = kinds.get(category, 0) + amount
        elif day >= start - timedelta(days=7):
            before += amount
    total = sum(kinds.values())
    _check(total, before)
    first = min((t.event_time.astimezone(IST).date() for t in active), default=today)
    known = first <= start - timedelta(days=7)
    top = min(kinds, key=lambda c: (-kinds[c], c)) if total else None
    lines = [
        _say("week_spent", language, total=_money(total))
        if total
        else _say("week_none", language)
    ]
    if known and total != before:
        key = "week_more" if total > before else "week_less"
        lines.append(_say(key, language, amount=_money(abs(total - before))))
    elif known and total:
        lines.append(_say("week_same", language))
    if top:
        lines.append(
            _say(
                "week_top",
                language,
                category_key="category_" + top,
                amount=_money(kinds[top]),
            )
        )
    found = leaks(ledger, now, language)
    if found.total_yearly_paise:
        lines.append(
            _say("leaks_found", language, yearly=_money(found.total_yearly_paise))
        )
    lines.append(safe(ledger, now, language).message_text)
    return Recap(
        from_day=start,
        to_day=today,
        total_paise=total,
        previous_paise=before if known else None,
        top_category=top,
        lines=lines,
        ledger_version=ledger.version,
    )
