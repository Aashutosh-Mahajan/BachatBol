from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from contracts import models as m
from services import Ledger, LedgerError, confirm_many

NOW = datetime(2026, 12, 26, 12, tzinfo=UTC)
PROFILE = m.Profile(
    language="en-IN", balance_paise=None, balance_as_of=None, next_income_date=None,
    next_income_paise=None, income_confirmed=False, buffer_paise=0, daily_essentials_paise=None,
)


def draft(**change):
    proposal = dict(
        txn_type="spend", direction="debit", amount_paise=45000, original_amount_minor=None,
        original_currency=None, merchant="Shop", category="other", essential=False,
        account_last4=None, event_time=NOW - timedelta(days=3),
    )
    proposal.update({k: v for k, v in change.items() if k in proposal})
    rest = dict(missing=[], reason="low_confidence", possible_duplicate_of=None, status="open")
    rest.update({k: v for k, v in change.items() if k in rest})
    return m.Draft(id=uuid4(), version=1, proposed=m.DraftProposal(**proposal), **rest)


def ledger(*drafts):
    return Ledger(profile=PROFILE, is_demo=False, version=1, drafts=list(drafts),
                  draft_captures={d.id: d.id for d in drafts})


def refs(*drafts):
    return [m.DraftRef(id=d.id, version=d.version) for d in drafts]


def test_saves_every_draft_with_its_own_payment():
    a, b = draft(), draft(amount_paise=100, direction="credit", txn_type="refund")
    book = ledger(a, b)
    results = confirm_many(book, refs(a, b), NOW)
    assert [r.outcome for r in results] == ["created", "created"]
    assert sorted(t.amount_paise for t in book.transactions) == [100, 45000]
    assert all(r.undo_until for r in results)
    assert {d.status for d in book.drafts} == {"confirmed"}


@pytest.mark.parametrize("bad", [
    dict(reason="possible_duplicate", missing=["same_or_new"], possible_duplicate_of=uuid4()),
    dict(possible_duplicate_of=uuid4()),
    dict(reason="conflict"),
    dict(amount_paise=None),
    dict(event_time=None),
    dict(event_time=NOW + timedelta(minutes=1)),
    dict(txn_type="unknown"),
    dict(missing=["merchant"]),
    dict(status="rejected"),
    dict(status="confirmed"),
])
def test_one_unready_draft_saves_nothing(bad):
    good, other = draft(), draft(**bad)
    book = ledger(good, other)
    with pytest.raises(LedgerError):
        confirm_many(book, refs(good, other), NOW)
    assert book.transactions == [] and book.version == 1 and good.status == "open"


def test_same_draft_twice_and_old_version_are_refused():
    a = draft()
    book = ledger(a)
    with pytest.raises(LedgerError):
        confirm_many(book, refs(a, a), NOW)
    with pytest.raises(LedgerError) as error:
        confirm_many(book, [m.DraftRef(id=a.id, version=2)], NOW)
    assert error.value.code == "VERSION_CONFLICT"
    assert book.transactions == []
