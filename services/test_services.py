from datetime import UTC, date, datetime, timedelta, timezone
from uuid import uuid4

import pytest
from pydantic import ValidationError

from contracts.models import (
    MAX_PAISE,
    AffordabilityRequest,
    CaptureManual,
    CaptureNotification,
    DraftConfirm,
    Profile,
)
from services import (
    Bill,
    Ledger,
    LedgerError,
    affordability,
    capture,
    confirm,
    reject,
    safe,
    split,
    undo,
)

NOW = datetime(2026, 12, 29, 12, tzinfo=timezone(timedelta(hours=5, minutes=30)))
DAY = timedelta(days=1)


def book(balance=3000000, days=30, daily=40000, now=NOW):
    return Ledger(
        profile=Profile(
            language="en-IN",
            balance_paise=balance,
            balance_as_of=now - timedelta(hours=2),
            next_income_date=now.date() + days * DAY,
            next_income_paise=None,
            income_confirmed=False,
            buffer_paise=0,
            daily_essentials_paise=daily,
        )
    )


def ask(ledger, price, essential=False, now=NOW, lang="en-IN"):
    return affordability(
        ledger,
        AffordabilityRequest(
            item="Tea", price_paise=price, essential=essential, language=lang
        ),
        now,
    )


def manual(**kw):
    return CaptureManual.model_validate(
        {
            "txn_type": "spend",
            "direction": "debit",
            "amount_paise": 900,
            "account_last4": None,
            "merchant": "Tea",
            "category": None,
            "essential": False,
            "event_time": NOW,
        }
        | kw
    )


def alert(**kw):
    return CaptureNotification.model_validate(
        {
            "device_id": uuid4(),
            "source_app": "upi",
            "source_kind": "upi_app",
            "sender": None,
            "txn_type": "spend",
            "direction": "debit",
            "status": "success",
            "amount_paise": 900,
            "currency": "INR",
            "original_amount_minor": None,
            "original_currency": None,
            "merchant_raw": "Tea",
            "ref_id": "A",
            "account_last4": "1234",
            "balance_paise": None,
            "balance_as_of": None,
            "event_time": NOW,
            "posted_at": NOW,
            "fingerprint": str(uuid4()),
            "parser_version": "1",
            "confidence": 0.98,
        }
        | kw
    )


def add(ledger, **kw):
    return capture(ledger, alert(**kw), uuid4(), NOW)


def test_plan():
    ledger = book()
    assert safe(ledger, NOW).safe_today_paise == 100000
    v = ask(ledger, 200000)
    assert (v.verdict, v.left_after_paise, v.caution) == ("BUY", 1600000, False)
    assert v.essentials_set_aside_paise == 1200000
    big = ask(ledger, 1800000)
    assert big.caution and big.safe_today_after_paise == big.left_after_paise == 0
    assert not ask(ledger, 900000).caution
    capture(ledger, manual(amount_paise=1800000), uuid4(), NOW)
    assert safe(ledger, NOW).home_state == "essentials_covered"
    assert safe(ledger, NOW + DAY).safe_today_paise == 40000
    capture(ledger, manual(amount_paise=40000, essential=True), uuid4(), NOW)
    assert safe(ledger, NOW + DAY).safe_today_paise == 0


def test_tight():
    ledger = book(500000, 20)
    s = safe(ledger, NOW)
    assert (s.home_state, s.essentials_shortfall_paise, s.daily_guide_paise) == (
        "tight_month",
        300000,
        25000,
    )
    assert ask(ledger, 25000, True).verdict == "BUY"
    assert ask(ledger, 30000, True).left_after_paise == -5000
    assert ask(ledger, 30000, True).verdict == "SKIP"
    capture(ledger, manual(amount_paise=10000, essential=True), uuid4(), NOW)
    assert safe(ledger, NOW).essential_limit_today_paise == 15000
    assert ask(ledger, 15001, True).verdict == "SKIP"
    capture(ledger, manual(amount_paise=70000, essential=True), uuid4(), NOW)
    assert safe(ledger, NOW).essentials_set_aside_paise == 760000


def test_demo():
    ledger = book(days=10)
    ledger.bills = [Bill(amount_paise=800000, due_date=NOW.date() + 3 * DAY)]
    ledger.goal_paise = 200000
    ledger.profile.buffer_paise = 100000
    ledger.profile.next_income_paise = 6000000
    ledger.profile.income_confirmed = True
    assert safe(ledger, NOW).safe_today_paise == 190000
    v = ask(ledger, 2500000)
    assert (
        v.verdict == "WAIT"
        and v.wait_is_estimate
        and v.wait_until == ledger.profile.next_income_date
    )
    assert ask(ledger, 3700000).verdict == "WAIT"
    assert ask(ledger, 3700001).verdict == ask(ledger, 9000000).verdict == "SKIP"
    ledger.profile.income_confirmed = False
    assert ask(ledger, 2500000).verdict == "SKIP"
    t = add(ledger, amount_paise=74000).transaction
    r = add(
        ledger, amount_paise=20000, direction="credit", txn_type="refund"
    ).transaction
    assert safe(ledger, NOW).safe_today_paise == 118000
    ledger.refund_links[r.id] = t.id
    assert safe(ledger, NOW).spent_today_paise == 54000


@pytest.mark.parametrize(
    "price,verdict,delay",
    [(2000, "BUY", None), (3000, "WAIT", 1), (6000, "WAIT", 2), (6001, "SKIP", None)],
)
def test_no_essentials(price, verdict, delay):
    ledger = book(6000, 3, None)
    result = ask(ledger, price)
    assert result.verdict == verdict
    assert result.wait_until == (NOW.date() + delay * DAY if delay else None)


@pytest.mark.parametrize(
    "seconds,stale,ok",
    [
        (86400, False, True),
        (86401, True, True),
        (604800, True, True),
        (604801, True, False),
        (-1, False, False),
    ],
)
def test_age(seconds, stale, ok):
    ledger = book()
    ledger.profile.balance_as_of = NOW - timedelta(seconds=seconds)
    s = safe(ledger, NOW)
    assert s.is_stale == stale and (s.status == "ok") == ok
    assert (ask(ledger, 1).verdict == "BUY") == ok


def test_missing_and_debt():
    ledger = book(None)
    ledger.profile.next_income_date = None
    assert ask(ledger, 1).missing == ["balance", "next_income_date"]
    ledger = book(-500, 3, None)
    ledger.goal_paise = 6000
    assert safe(ledger, NOW).shortfall_paise == 6500
    assert ask(ledger, 1).verdict == "SKIP"
    ledger.profile.next_income_date = NOW.date()
    assert ask(ledger, 1).verdict == "ASK"


@pytest.mark.parametrize("price", [0, -1, MAX_PAISE + 1, 2.5, True])
def test_price(price):
    with pytest.raises(ValidationError):
        ask(book(), price)


def test_range():
    assert ask(book(MAX_PAISE, 1, None), MAX_PAISE).verdict == "BUY"
    with pytest.raises(LedgerError):
        safe(book(100, 3, MAX_PAISE), NOW)


def test_calendar():
    now = datetime(2028, 2, 27, 19, tzinfo=UTC)
    ledger = book(6000, 3, None, now)
    assert ledger.profile.next_income_date == date(2028, 3, 1)
    assert safe(ledger, now).safe_today_paise == 3000
    assert ask(ledger, 6000, now=now).wait_until == date(2028, 2, 29)
    assert safe(ledger, now + DAY).safe_today_paise == 6000


def test_bills_edits_and_cutoff():
    ledger = book(6000, 3, None)
    ledger.bills = [
        Bill(amount_paise=300, due_date=NOW.date() + i * DAY) for i in (-1, 0, 1, 3)
    ]
    assert safe(ledger, NOW).safe_today_paise == 1700
    t = add(ledger, amount_paise=300).transaction
    ledger.bills[0].transaction_id = t.id
    assert safe(ledger, NOW).safe_today_paise == 1700
    ledger.bills.clear()
    ledger.transactions[0].amount_paise = 600
    assert safe(ledger, NOW).safe_today_paise == 1400
    ledger.transactions[0].event_time = NOW - DAY
    assert safe(ledger, NOW).safe_today_paise == 2000


@pytest.mark.parametrize("status", ["failed", "reversed", "success"])
def test_pending(status):
    ledger = book(6000, 3, None)
    assert add(ledger, status="pending").outcome == "created"
    assert safe(ledger, NOW).safe_today_paise == 1100
    assert add(ledger, status=status).outcome == "updated"
    assert safe(ledger, NOW).safe_today_paise == (1100 if status == "success" else 2000)
    assert len(ledger.transactions) == 1


def test_reflected_and_credit():
    ledger = book(5100, 3, None)
    ledger.profile.balance_as_of = NOW
    add(ledger, status="pending")
    assert safe(ledger, NOW).safe_today_paise == 1100
    add(ledger, direction="credit", status="pending", txn_type="refund")
    assert safe(ledger, NOW).pool_paise == 5100


def test_ref_and_repost():
    ledger = book()
    add(ledger, fingerprint="same")
    assert add(ledger, fingerprint="same").outcome == "ignored"
    assert add(ledger, source_app="bank").outcome == "merged"
    assert add(ledger, ref_id="B").outcome == "created"
    assert add(ledger, ref_id=None, source_app="sms").outcome == "review"
    assert len(ledger.transactions) == 2 and len(ledger.evidence) == 3
    assert add(ledger, account_last4="4321").outcome == "created"
    assert add(ledger, amount_paise=901).outcome == "review"
    assert add(ledger, status="reversed").outcome == "updated"
    assert add(ledger, status="failed", ref_id="Z").outcome == "ignored"


@pytest.mark.parametrize(
    "change,outcome",
    [
        ({}, "merged"),
        ({"source_app": "upi"}, "review"),
        ({"merchant_raw": "Store"}, "review"),
        ({"account_last4": None}, "review"),
        ({"account_last4": "1111"}, "created"),
        ({"event_time": NOW - timedelta(seconds=120)}, "merged"),
        ({"event_time": NOW - timedelta(seconds=121)}, "created"),
        ({"amount_paise": 901}, "created"),
        ({"direction": "credit"}, "created"),
        ({"balance_paise": 2000}, "review"),
    ],
)
def test_no_ref(change, outcome):
    ledger = book()
    add(ledger, ref_id=None, balance_paise=1000)
    assert add(ledger, **({"source_app": "bank"} | change)).outcome == outcome


def test_split_undo_roundtrip():
    ledger = book()
    add(ledger, ref_id=None)
    t = add(ledger, source_app="bank").transaction
    ledger = Ledger.model_validate_json(ledger.model_dump_json())
    with pytest.raises(LedgerError, match="VERSION_CONFLICT"):
        split(ledger, t.id, 1, NOW)
    parts = split(ledger, t.id, t.version, NOW).items
    assert [p.ref_id for p in parts] == [None, "A"]
    assert safe(ledger, NOW).spent_today_paise == 1800
    undo(ledger, parts[1].id, 1, NOW)
    assert safe(ledger, NOW).spent_today_paise == 900
    with pytest.raises(LedgerError, match="NOT_FOUND"):
        undo(ledger, parts[1].id, 1, NOW)


def test_review():
    ledger = book()
    t = add(ledger).transaction
    d = add(ledger, ref_id=None).draft
    body = DraftConfirm(final=manual(), merge_into=t.id)
    assert confirm(ledger, d.id, 1, body, NOW).outcome == "merged"
    with pytest.raises(LedgerError):
        reject(ledger, d.id, 1, NOW)
    fx = add(
        ledger, amount_paise=None, original_currency="USD", original_amount_minor=20
    ).draft
    assert fx.reason == "foreign_currency"
    reject(ledger, fx.id, 1, NOW)
    d = add(ledger, confidence=0.1, ref_id="Z").draft
    assert (
        confirm(
            ledger, d.id, 1, DraftConfirm(final=manual(), merge_into=None), NOW
        ).outcome
        == "created"
    )


def test_trusted_bank():
    ledger = book()
    bank = alert(source_kind="bank_app", balance_paise=10000, balance_as_of=NOW)
    capture(ledger, bank, uuid4(), NOW, trusted_balance=True)
    assert safe(ledger, NOW).pool_paise == 10000
    add(ledger, ref_id="Z", balance_paise=90, balance_as_of=NOW)
    assert safe(ledger, NOW).pool_paise == 10000


@pytest.mark.parametrize("seconds", [5, 300, 301])
def test_phone_time(seconds):
    ledger = book()
    a = alert(event_time=NOW + timedelta(seconds=seconds), ref_id=None)
    r = capture(ledger, a, uuid4(), NOW)
    if seconds <= 300:
        assert r.transaction.event_time == NOW
        assert safe(ledger, NOW).spent_today_paise == 900
    else:
        assert r.outcome == "review"
        assert not ledger.transactions
    assert capture(ledger, a, uuid4(), NOW).outcome == "ignored"


def test_same_text_new_time():
    ledger = book()
    add(ledger, ref_id=None, fingerprint="same", event_time=NOW - timedelta(minutes=8))
    r = add(ledger, ref_id=None, fingerprint="same")
    assert r.outcome == "review" and r.draft.reason == "possible_duplicate"
    assert "same_or_new" in r.draft.missing
    assert add(ledger, ref_id=None, fingerprint="same").outcome == "ignored"


def test_bank_copy_after_undo():
    ledger = book()
    txn = add(ledger).transaction
    undo(ledger, txn.id, txn.version, NOW)
    assert add(ledger, source_app="bank").outcome == "ignored"
    assert safe(ledger, NOW).spent_today_paise == 0


def test_pending_linked_bill():
    ledger = book()
    txn = add(ledger, amount_paise=800000, status="pending").transaction
    ledger.bills = [
        Bill(amount_paise=800000, due_date=NOW.date(), transaction_id=txn.id)
    ]
    assert safe(ledger, NOW).pool_paise == 2200000
    add(ledger, amount_paise=800000, status="failed")
    assert safe(ledger, NOW).pool_paise == 2200000


@pytest.mark.parametrize("first,second", [(None, "1234"), ("1234", None)])
def test_exact_reference_with_missing_account(first, second):
    ledger = book()
    add(ledger, account_last4=first)
    assert add(ledger, source_app="bank", account_last4=second).outcome == "merged"
    assert ledger.transactions[0].account_last4 == "1234"
    assert add(ledger, source_app="bank", account_last4="5678").outcome == "created"


def test_indian_grouping():
    assert "₹1,20,000" in ask(book(), 12000000).reply_text
    assert "₹12,34,567.89" in ask(book(), 123456789).reply_text


@pytest.mark.parametrize("status", ["failed", "reversed"])
def test_retry_after_failure(status):
    ledger = book()
    add(ledger, status="pending")
    add(ledger, status=status)
    assert add(ledger, source_app="bank", ref_id=None).outcome == "created"
    assert safe(ledger, NOW).pool_paise == 2999100


@pytest.mark.parametrize("status", ["failed", "reversed"])
def test_terminal_first(status):
    ledger = book()
    assert add(ledger, status=status).outcome == "ignored"
    ledger = Ledger.model_validate_json(ledger.model_dump_json())
    assert (
        add(ledger, status="pending", event_time=NOW - timedelta(seconds=20)).outcome
        == "ignored"
    )
    assert safe(ledger, NOW).pool_paise == 3000000
    assert add(ledger, status="pending", account_last4="7890").outcome == "created"


def test_credit_reversal():
    ledger = book()
    add(ledger)
    assert (
        add(ledger, status="reversed", direction="credit", txn_type="refund").outcome
        == "updated"
    )
    assert safe(ledger, NOW).pool_paise == 3000000


def test_bank_copy_before_first_alert():
    ledger = book()
    add(ledger)
    earlier = NOW - timedelta(seconds=30)
    bank = alert(
        source_kind="bank_app",
        source_app="bank",
        event_time=earlier,
        balance_as_of=earlier,
        balance_paise=2999100,
    )
    r = capture(ledger, bank, uuid4(), NOW, trusted_balance=True)
    assert r.transaction.event_time == earlier
    assert safe(ledger, NOW).pool_paise == 2999100


def test_no_ref_after_undo():
    ledger = book()
    t = add(ledger).transaction
    undo(ledger, t.id, t.version, NOW)
    assert add(ledger, ref_id=None, source_app="bank").outcome == "review"
    assert safe(ledger, NOW).pool_paise == 3000000


@pytest.mark.parametrize("order", ["sr", "rs"])
@pytest.mark.parametrize("credit", [False, True])
@pytest.mark.parametrize("opposite", [False, True])
def test_success_reversal_orders(order, credit, opposite):
    ledger = book()
    for event in order:
        is_credit = credit ^ (opposite and event == "r")
        add(
            ledger,
            status="success" if event == "s" else "reversed",
            event_time=NOW - timedelta(seconds=int(event == "s")),
            direction="credit" if is_credit else "debit",
            txn_type="refund" if is_credit else "spend",
        )
        ledger = Ledger.model_validate_json(ledger.model_dump_json())
    assert safe(ledger, NOW).pool_paise == 3000000
    assert not ledger.drafts


@pytest.mark.parametrize("order", ["pfs", "psf", "fps", "fsp", "spf", "sfp"])
@pytest.mark.parametrize("snapshot", [False, True])
def test_newer_success_orders(order, snapshot):
    ledger = book()
    if snapshot:
        ledger.profile.balance_as_of = NOW - timedelta(milliseconds=500)
    for event in order:
        add(
            ledger,
            status={"p": "pending", "f": "failed", "s": "success"}[event],
            event_time=NOW - timedelta(seconds="sfp".index(event)),
        )
        ledger = Ledger.model_validate_json(ledger.model_dump_json())
    assert safe(ledger, NOW).pool_paise == 2999100
    assert [t.status for t in ledger.transactions] == ["success"]
    assert not ledger.drafts
