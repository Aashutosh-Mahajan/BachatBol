"""Typed payment after a statement must ask before saving. Fakes only."""
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from contracts.models import CaptureManual, Draft, DraftProposal
from services import Ledger, capture
from services.test_services import NOW, book


def _manual(amount=12000, merchant="Swiggy", day=NOW, txn_type="spend"):
    return CaptureManual(
        txn_type=txn_type,
        direction="debit",
        amount_paise=amount,
        merchant=merchant,
        category="food",
        essential=False,
        account_last4=None,
        event_time=day,
    )


def test_typed_after_statement_asks_when_same_day_and_shop_fit() -> None:
    ledger = book()
    draft = Draft(
        id=uuid4(),
        version=1,
        proposed=DraftProposal(
            txn_type="spend",
            direction="debit",
            amount_paise=12000,
            original_amount_minor=None,
            original_currency=None,
            merchant="Swiggy",
            category="food",
            essential=False,
            account_last4=None,
            event_time=NOW,
        ),
        missing=[],
        reason="low_confidence",
        possible_duplicate_of=None,
        status="open",
    )
    ledger.drafts.append(draft)
    result = capture(ledger, _manual(), uuid4(), NOW)
    assert result.outcome == "review"
    assert result.draft is not None
    assert result.draft.reason == "possible_duplicate"
    assert ledger.transactions == []


def test_typed_cash_spend_after_atm_withdrawal_is_saved() -> None:
    ledger = book()
    capture(
        ledger,
        _manual(amount=200000, merchant="ATM CASH", txn_type="atm"),
        uuid4(),
        NOW,
    )
    result = capture(ledger, _manual(amount=200000, merchant="Chai stall"), uuid4(), NOW)
    assert result.outcome == "created"
    assert len(ledger.transactions) == 2
    assert {t.txn_type for t in ledger.transactions} == {"atm", "spend"}
