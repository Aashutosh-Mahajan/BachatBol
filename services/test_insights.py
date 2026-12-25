import json
import random
from calendar import monthrange
from datetime import date, datetime, timedelta
from pathlib import Path
from uuid import UUID

import pytest

from contracts.models import ForecastPurchase, Profile, Transaction
from services import (
    Bill,
    Ledger,
    LedgerError,
    demo_history,
    forecast,
    leaks,
    safe,
    spending,
)
from services.money import IST, TEXT

EXAMPLES = Path(__file__).parents[1] / "contracts" / "examples" / "valid"
DAY = timedelta(days=1)


def at(day, hour=10):
    return datetime(day.year, day.month, day.day, hour, tzinfo=IST)


def pay(day, rupees, merchant="Shop", *, hour=9, **kw):
    pay.n += 1
    return Transaction.model_validate(
        {
            "id": UUID(int=pay.n),
            "version": 1,
            "txn_type": "spend",
            "direction": "debit",
            "status": "success",
            "amount_paise": rupees * 100,
            "merchant": merchant,
            "category": None,
            "essential": False,
            "ref_id": None,
            "account_last4": None,
            "event_time": at(day, hour),
            "source": "manual",
            "confidence": 1.0,
            "evidence_count": 1,
            "is_demo": True,
            "deleted_at": None,
        }
        | kw
    )


pay.n = 0


def profile(today, payday, balance=3000000, income=6000000, daily=40000, buffer=100000):
    return Profile(
        language="en-IN",
        balance_paise=balance,
        balance_as_of=at(today, 9) - timedelta(minutes=30),
        next_income_date=payday,
        next_income_paise=income,
        income_confirmed=income is not None,
        buffer_paise=buffer,
        daily_essentials_paise=daily,
    )


def month_later(day, months):
    """Separate from the code under test: counts months from the first date."""
    years, month = divmod(day.month - 1 + months, 12)
    year = day.year + years
    return date(year, month + 1, min(day.day, monthrange(year, month + 1)[1]))


# ---------- forecast ----------


@pytest.mark.parametrize("name", ["thirty_days", "with_purchase"])
def test_forecast_matches_the_contract_example(name):
    want = json.loads((EXAMPLES / f"Forecast.{name}.json").read_text("utf8"))
    today = date(2026, 12, 26)
    rent = Bill(
        id=UUID("00000000-0000-4000-8000-000000000041"),
        name="Rent",
        amount_paise=800000,
        due_date=date(2026, 12, 29),
        repeats="monthly",
    )
    p = profile(today, date(2027, 1, 5)).model_copy(
        update={"balance_as_of": datetime.fromisoformat(want["as_of"])}
    )
    book = Ledger(profile=p, bills=[rent], goal_paise=200000, version=12)
    buy = want["purchase"] and ForecastPurchase.model_validate_json(
        json.dumps(want["purchase"])
    )
    got = forecast(book, at(today), "en-IN", buy)
    assert json.loads(got.model_dump_json()) == want


def check_against_rolled_ledgers(rng):
    """Every day must equal safe() on a ledger rolled forward to that morning."""
    today = date(2027, 1, 1) + rng.randrange(800) * DAY
    now = at(today)
    payday = today + rng.randint(1, 45) * DAY
    daily = rng.choice([None, 0, rng.randrange(90000)])
    income = rng.choice([None, rng.randrange(1, 9000000)])
    p = profile(today, payday, rng.randrange(6000000), income, daily, rng.randrange(300000))
    goal = rng.randrange(400000)
    bills = [
        Bill(
            amount_paise=rng.randrange(1, 900000),
            due_date=today + rng.randint(-20, 50) * DAY,
            repeats=rng.choice(["once", "monthly"]),
            paid=rng.random() < 0.2,
        )
        for _ in range(rng.randrange(5))
    ]
    paid_today = [
        pay(today, rng.randrange(1, 900), essential=rng.random() < 0.5)
        for _ in range(rng.randrange(3))
    ]
    book = Ledger(profile=p, bills=bills, goal_paise=goal, transactions=paid_today)
    buy = None
    if rng.random() < 0.7:
        buy = ForecastPurchase(
            item="Lamp",
            price_paise=rng.randrange(1, 2500000),
            buy_on=today + rng.randrange(30) * DAY,
        )
    got = forecast(book, now, "en-IN", buy)
    assert got.base.days[0].safe_paise == safe(book, now).safe_today_paise

    dues = []
    for b in bills:
        for k in range(5 if b.repeats == "monthly" else 1):
            if not b.paid:
                dues.append((max(today, month_later(b.due_date, k)), b.amount_paise))
    incomes = [month_later(payday, k) for k in range(4)]
    essential = sum(t.amount_paise for t in paid_today if t.essential)
    for series, bought in ((got.base, None), (got.with_purchase, buy)):
        if series is None:
            continue
        balance = p.balance_paise - sum(t.amount_paise for t in paid_today)
        for n, day in enumerate(series.days):
            when = today + n * DAY
            assert day.date == when
            received = income if income and when in incomes else 0
            assert day.income_paise == received
            balance += received
            price = bought.price_paise if bought and bought.buy_on == when else 0
            if n:
                rolled = p.model_copy(
                    update={
                        "balance_paise": balance,
                        "balance_as_of": at(when, 1),
                        "next_income_date": min(d for d in incomes if d > when),
                    }
                )
                left = [
                    Bill(amount_paise=a, due_date=d) for d, a in dues if d >= when
                ]
                spent = [pay(when, 1, amount_paise=price)] if price else []
                expected = safe(
                    Ledger(profile=rolled, bills=left, goal_paise=goal, transactions=spent),
                    at(when),
                ).safe_today_paise
                if income is None and when >= payday:
                    expected = None
                assert day.safe_paise == expected
            elif price:
                bought_now = book.model_copy(
                    update={
                        "transactions": [*paid_today, pay(when, 1, amount_paise=price)]
                    }
                )
                assert day.safe_paise == safe(bought_now, now).safe_today_paise
            due = [a for d, a in dues if d == when]
            assert sorted(b.amount_paise for b in day.bills) == sorted(due)
            needs = daily or 0
            balance -= sum(due) + price + (needs if n else max(0, needs - essential))
            assert day.balance_paise == balance
        totals = [d.balance_paise for d in series.days]
        assert series.lowest.balance_paise == min(totals)
        assert series.lowest.date == series.days[totals.index(min(totals))].date
        below = [d.date for d in series.days if d.balance_paise < 0]
        assert series.runs_out_on == (below[0] if below else None)


def test_forecast_against_rolled_ledgers():
    for seed in range(400):
        check_against_rolled_ledgers(random.Random(seed))


def test_a_monthly_bill_on_the_31st_survives_a_leap_february():
    today = date(2028, 2, 25)
    # January's bill is paid; February's copy remembers the 31st.
    bill = Bill(
        amount_paise=1000, due_date=date(2028, 2, 29), repeats="monthly", day=31
    )
    book = Ledger(profile=profile(today, date(2028, 3, 1)), bills=[bill])
    assert [d.date for d in forecast(book, at(today)).base.days if d.bills] == [
        date(2028, 2, 29)
    ]
    later = date(2028, 3, 2)
    book = Ledger(
        profile=profile(later, date(2028, 4, 1)),
        bills=[bill],
    )
    assert [d.date for d in forecast(book, at(later)).base.days if d.bills] == [
        later,
        date(2028, 3, 31),
    ]


def test_overdue_due_today_and_part_paid_bills():
    today = date(2027, 4, 30)
    part = pay(today, 30)
    book = Ledger(
        profile=profile(today, date(2027, 5, 10)),
        transactions=[part],
        bills=[
            Bill(name="Late", amount_paise=5000, due_date=today - 3 * DAY),
            Bill(name="Now", amount_paise=7000, due_date=today),
            Bill(
                name="Part", amount_paise=9000, due_date=today, transaction_id=part.id
            ),
        ],
    )
    first = forecast(book, at(today)).base.days[0]
    assert {b.name: b.amount_paise for b in first.bills} == {
        "Late": 5000,
        "Now": 7000,
        "Part": 6000,
    }


def test_unknown_income_and_missing_details():
    today = date(2026, 12, 26)
    book = Ledger(profile=profile(today, today + 5 * DAY, income=None))
    got = forecast(book, at(today))
    assert not got.income_counted
    assert [d.safe_paise is None for d in got.base.days] == [False] * 5 + [True] * 25
    assert got.message_text.endswith(TEXT["forecast_income_not_counted"]["en-IN"])
    book = Ledger(profile=profile(today, None))
    got = forecast(book, at(today))
    assert got.status == "need_info" and got.base is None
    for day in (today - DAY, today + 30 * DAY):
        buy = ForecastPurchase(item="Lamp", price_paise=100, buy_on=day)
        with pytest.raises(LedgerError):
            forecast(Ledger(profile=profile(today, today + DAY)), at(today), None, buy)


def test_every_language_gives_text(monkeypatch):
    from services.money import TEXT

    for key, row in TEXT.items():
        if key.startswith("forecast_"):
            monkeypatch.delitem(row, "ta-IN", raising=False)
    today = date(2026, 12, 26)
    book = Ledger(profile=profile(today, today + 5 * DAY, balance=1000000))
    assert "दिसंबर" in forecast(book, at(today), "hi-IN").message_text
    assert "December" in forecast(book, at(today), "ta-IN").message_text


# ---------- leaks ----------

TODAY = date(2026, 12, 26)
OLD = pay(TODAY - 80 * DAY, 700, "Old Shop")


def find(*payments, bills=(), links=None, today=TODAY):
    book = Ledger(
        profile=profile(today, today + 5 * DAY),
        transactions=[OLD, *payments],
        bills=list(bills),
        refund_links=links or {},
    )
    got = leaks(book, at(today, 23))
    ids = [e.transaction_id for x in got.items for e in x.evidence]
    assert len(ids) == len(set(ids)), "one payment used for two leaks"
    assert got.total_yearly_paise == sum(x.yearly_paise for x in got.items)
    assert all(x.yearly_paise == 12 * x.monthly_paise for x in got.items)
    return {x.kind: x for x in got.items}


def monthly(*amounts, merchant="Sample Stream", **kw):
    kw.setdefault("category", "entertainment")
    days = [date(2026, 12 - k, 10) for k in range(len(amounts))][::-1]
    return [pay(d, a, merchant, **kw) for d, a in zip(days, amounts)]


def test_price_rise_counts_only_the_increase():
    got = find(*monthly(199, 199, 299))
    assert list(got) == ["price_rise"]
    assert got["price_rise"].monthly_paise == 10000
    assert "₹199" in got["price_rise"].finding_text
    assert "₹299" in got["price_rise"].finding_text


def test_repeat_and_duplicate_subscriptions():
    got = find(*monthly(149, 149, 149, merchant="Music"))
    assert got["repeat_autopay"].monthly_paise == 14900
    got = find(*monthly(149, 149, merchant="Music"), *monthly(149, 149, merchant="Music"))
    assert list(got) == ["duplicate_subscription"]
    assert got["duplicate_subscription"].monthly_paise == 14900


def test_fees_and_small_spends():
    chai = [pay(TODAY - k * DAY, 60, "Sample Chai", category="food") for k in (2, 5, 9, 14, 20)]
    got = find(*chai, pay(TODAY - 4 * DAY, 118, "Late payment fee"))
    assert got["small_daily_spends"].monthly_paise == 30000
    assert got["fee"].monthly_paise == 11800 and got["fee"].merchant is None


@pytest.mark.parametrize("category", ["rent", "bills", "health", "transfer"])
def test_needs_are_never_leaks(category):
    assert not find(*monthly(199, 199, 299, category=category))


@pytest.mark.parametrize("category", [None, "other", "entertainment"])
@pytest.mark.parametrize(
    "merchant, rupees",
    [("Bajaj Finance EMI", 2500), ("Groww Mutual Fund", 5000), ("LIC Premium", 900), ("School Van", 1500)],
)
def test_loans_savings_and_school_are_never_leaks(merchant, rupees, category):
    assert not find(*monthly(rupees, rupees, rupees, merchant=merchant, category=category))
    assert not find(*monthly(rupees, rupees, rupees + 100, merchant=merchant, category=category))


@pytest.mark.parametrize("category", [None, "other"])
def test_unmarked_payments_are_not_called_leaks(category):
    assert not find(*monthly(2000, 2000, 2000, merchant="Sunita", category=category))
    assert not find(*monthly(2000, 2000, 2500, merchant="Sunita", category=category))
    tea = [pay(TODAY - k * DAY, 30, "Raju", category=category) for k in range(1, 21)]
    assert not find(*tea)
    # A well-known subscription is clear without a category.
    assert "repeat_autopay" in find(*monthly(199, 199, 199, merchant="NETFLIX.COM", category=category))


@pytest.mark.parametrize("category", [None, "food"])
def test_daily_milk_is_a_need(category):
    assert not find(*[pay(TODAY - k * DAY, 30, "Nandini Milk", category=category) for k in range(1, 21)])


def test_a_shop_name_is_not_a_fee():
    assert not find(pay(TODAY - 2 * DAY, 900, "Charge Zone EV"))
    assert not find(pay(TODAY - 2 * DAY, 9000, "School fees"))
    for name in ("Late payment fee", "ATM charges", "Bank SMS charge", "Fuel surcharge"):
        assert list(find(pay(TODAY - 2 * DAY, 50, name))) == ["fee"], name


def test_other_payments_are_not_leaks():
    assert not find(*monthly(199, 199, 199, essential=True))
    assert not find(*monthly(199, 199, 199, txn_type="self_transfer"))
    assert not find(*monthly(199, 199, 199, txn_type="emi"))
    assert not find(*monthly(199, 199, 199, status="failed"))
    assert not find(*monthly(199, 199, 199, deleted_at=at(TODAY)))
    named = Bill(name="sample stream", amount_paise=1, due_date=TODAY)
    assert not find(*monthly(199, 199, 199), bills=[named])
    # Two visits that happen to be a month apart, for different amounts.
    assert not find(*monthly(450, 700, merchant="Cafe", category="food"))
    # Stopped two months ago.
    assert not find(pay(date(2026, 9, 30), 199, "Gym"), pay(date(2026, 10, 30), 199, "Gym"))


def test_a_refunded_fee_is_not_a_leak():
    fee = pay(TODAY - 4 * DAY, 118, "Late payment fee")
    back = pay(TODAY - 3 * DAY, 118, txn_type="refund", direction="credit")
    assert not find(fee, back, links={back.id: fee.id})


def test_a_short_history_is_not_enough():
    book = Ledger(
        profile=profile(TODAY, TODAY + DAY),
        transactions=[pay(TODAY - 29 * DAY, 100)],
    )
    assert leaks(book, at(TODAY)).status == "not_enough_data"


# ---------- spending ----------


def test_spending_against_a_plain_sum():
    kinds = ["spend"] * 5 + ["emi", "self_transfer", "atm", "wallet_topup", "card_bill"]
    for seed in range(300):
        rng = random.Random(seed)
        today = date(2027, 1, 1) + rng.randrange(800) * DAY
        rows, links = [], {}
        for _ in range(rng.randrange(25)):
            row = pay(
                today - rng.randrange(75) * DAY,
                rng.randrange(1, 900),
                hour=rng.choice([0, 9]),
                category=rng.choice([None, "food", "travel", "rent"]),
                txn_type=rng.choice(kinds),
                status=rng.choice(["success", "success", "pending", "failed"]),
                direction=rng.choice(["debit", "debit", "debit", "credit"]),
            )
            rows.append(row)
            if row.direction == "debit" and rng.random() < 0.2:
                back = pay(row.event_time.astimezone(IST).date(), 50, txn_type="refund", direction="credit")
                rows.append(back)
                links[back.id] = row.id
        book = Ledger(
            profile=profile(today, today + DAY), transactions=rows, refund_links=links
        )
        got = spending(book, at(today, 23))
        previous = month_later(today, -1)
        want = {}
        earlier = False
        for t in rows:
            day = t.event_time.astimezone(IST).date()
            if (
                t.direction == "credit"
                or t.status == "failed"
                or t.txn_type in kinds[6:]
            ):
                continue
            net = max(0, t.amount_paise - 5000 * list(links.values()).count(t.id))
            earlier |= (day.year, day.month) == (previous.year, previous.month)
            for column, end in enumerate((today, previous)):
                if (day.year, day.month) == (end.year, end.month) and day <= end:
                    want.setdefault(t.category or "other", [0, 0])[column] += net
        assert (got.status == "ok") == earlier
        rows_got = {
            x.category: [x.this_month_paise, x.last_month_paise or 0] for x in got.items
        }
        assert rows_got == {k: v for k, v in want.items() if any(v)}
        assert got.this_month_total_paise == sum(v[0] for v in want.values())
        if earlier:
            assert got.last_month_to == previous
            assert got.last_month_total_paise == sum(v[1] for v in want.values())
        order = [x.this_month_paise for x in got.items]
        assert order == sorted(order, reverse=True)


def test_spending_examples():
    today = date(2027, 3, 31)
    book = Ledger(
        profile=profile(today, today + DAY),
        transactions=[
            pay(date(2027, 2, 28), 300, category="food"),
            pay(today, 420, category="food"),
        ],
    )
    got = spending(book, at(today))
    assert got.last_month_to == date(2027, 2, 28)
    assert got.finding_text == "Food: ₹120 more than by this day last month."
    first = spending(book.model_copy(update={"transactions": book.transactions[1:]}), at(today))
    assert first.status == "not_enough_data" and first.items[0].last_month_paise is None


# ---------- demo history ----------


def test_demo_history_shows_the_same_leaks_on_any_day_and_changes_no_balance():
    for n in range(800):
        today = date(2026, 12, 1) + n * DAY
        now = at(today, 0) + timedelta(minutes=n % 60)
        p = profile(today, today + 10 * DAY).model_copy(
            update={"balance_as_of": now - timedelta(minutes=10)}
        )
        empty = Ledger(profile=p, goal_paise=200000)
        book = empty.model_copy(update={"transactions": demo_history(now)})
        assert safe(book, now) == safe(empty, now)
        assert forecast(book, now) == forecast(empty, now)
        got = leaks(book, now)
        assert [(x.kind, x.monthly_paise) for x in got.items] == [
            ("small_daily_spends", 40000),
            ("repeat_autopay", 11900),
            ("fee", 11800),
            ("price_rise", 10000),
        ]
        month = spending(book, now)
        # On the 1st only one day of last month is compared, and it may have no payment.
        assert month.status == "ok"
        assert month.last_month_total_paise > 0 or today.day == 1
    assert all(t.is_demo for t in demo_history(at(TODAY)))
