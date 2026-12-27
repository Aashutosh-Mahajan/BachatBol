"""Typed payments and live alerts next to an uploaded document. Fakes only."""
from datetime import timedelta
from uuid import uuid4

import pytest

from contracts.models import CaptureNotification, Draft, DraftConfirm, DraftProposal, DraftRef
from services import LedgerError, capture, confirm, confirm_many
from services.test_services import DAY, NOW, alert, book, manual


def row(ledger, amount=900, when=NOW - DAY, merchant="Tea", file="a", ref=None, kind="statement", txn_type="spend"):
    """One open Review draft, stored the way api/documents.py stores it."""
    draft = Draft(
        id=uuid4(), version=1, missing=[], reason="low_confidence", possible_duplicate_of=None, status="open",
        proposed=DraftProposal(
            txn_type=txn_type, direction="debit", amount_paise=amount, original_amount_minor=None,
            original_currency=None, merchant=merchant, category="other", essential=False,
            account_last4=None, event_time=when),
    )
    ledger.drafts.append(draft)
    ledger.draft_captures[draft.id] = draft.id
    ledger.alerts[draft.id] = CaptureNotification(
        device_id=uuid4(), source_app=f"doc.{kind}", source_kind="bank_app", sender=None, txn_type=txn_type,
        direction="debit", status="success", amount_paise=amount, currency="INR", original_amount_minor=None,
        original_currency=None, merchant_raw=merchant, ref_id=ref, account_last4=None, balance_paise=None,
        balance_as_of=None, event_time=when, posted_at=NOW, fingerprint=f"doc:{file}:{draft.id}",
        confidence=0.6, parser_version="documents-1")
    return draft


def answer(ledger, draft, same=None):
    final = manual(**draft.proposed.model_dump(exclude={"original_amount_minor", "original_currency"}))
    return confirm(ledger, draft.id, draft.version, DraftConfirm(final=final, merge_into=same), NOW)


def add(ledger, **kw):
    return capture(ledger, manual(**kw), uuid4(), NOW)


def test_repeated_typed_payments_are_never_questioned():
    ledger = book()
    for days in (3, 2, 1, 0, 0):
        assert add(ledger, event_time=NOW - days * DAY).outcome == "created"
    assert add(ledger, merchant="Bus").outcome == "created"
    assert len(ledger.transactions) == 6 and ledger.drafts == []


@pytest.mark.parametrize("days,asks", [(0, True), (3, True), (4, False)])
def test_typed_after_a_saved_statement_row(days, asks):
    ledger = book()
    saved = answer(ledger, row(ledger, when=NOW - 5 * DAY)).transaction
    typed = add(ledger, event_time=NOW - 5 * DAY + days * DAY)
    assert typed.outcome == ("review" if asks else "created")
    if asks:
        assert typed.draft.possible_duplicate_of == saved.id
        assert answer(ledger, typed.draft, same=saved.id).outcome == "merged"
        # Already paired with a typed payment, so the next one is another payment.
        assert add(ledger, event_time=NOW - 5 * DAY + days * DAY).outcome == "created"


def test_typed_while_the_statement_row_waits_in_review():
    ledger = book()
    waiting, other = row(ledger), row(ledger, amount=800)
    typed = add(ledger, event_time=NOW - DAY)
    assert typed.outcome == "created"
    assert waiting.possible_duplicate_of == typed.transaction.id
    assert (waiting.reason, waiting.missing, waiting.version) == ("possible_duplicate", ["same_or_new"], 2)
    assert other.version == 1
    answer(ledger, waiting, same=typed.transaction.id)
    assert len(ledger.transactions) == 1


def test_one_typed_payment_questions_one_of_two_equal_rows():
    ledger = book()
    first, second = row(ledger), row(ledger)
    add(ledger, event_time=NOW - DAY)
    assert sorted(d.version for d in (first, second)) == [1, 2]


def test_rows_of_one_statement_never_question_each_other():
    ledger = book()
    first, second, third = row(ledger), row(ledger), row(ledger, file="b")
    answer(ledger, first)
    assert second.version == 1 and third.version == 2
    answer(ledger, second)
    assert len(ledger.transactions) == 2


def test_late_alert_for_a_statement_payment():
    ledger = book()
    when = NOW - timedelta(hours=1)
    waiting = row(ledger, when=when)
    live = capture(ledger, alert(event_time=when), uuid4(), NOW)
    assert live.outcome == "created" and waiting.possible_duplicate_of == live.transaction.id

    ledger = book()
    saved = answer(ledger, row(ledger, when=when - timedelta(hours=1))).transaction
    late = capture(ledger, alert(event_time=when), uuid4(), NOW)
    assert late.outcome == "review" and late.draft.possible_duplicate_of == saved.id


def test_a_different_upi_reference_is_another_payment():
    ledger = book()
    answer(ledger, row(ledger, ref="111111111111"))
    assert capture(ledger, alert(ref_id="222222222222"), uuid4(), NOW).outcome == "created"


def test_removed_statement_payment_does_not_block_typing():
    ledger = book()
    answer(ledger, row(ledger))
    ledger.transactions[0].deleted_at = NOW
    assert add(ledger, event_time=NOW - DAY).outcome == "created"


def test_cash_withdrawal_and_cash_spend_are_two_payments():
    ledger = book()
    answer(ledger, row(ledger, amount=200000, merchant="ATM", txn_type="atm"))
    assert add(ledger, amount_paise=200000, merchant="Chai stall").outcome == "created"
    assert len(ledger.transactions) == 2


def test_stale_answer_is_refused():
    ledger = book()
    waiting = row(ledger)
    old = waiting.model_copy(deep=True)
    add(ledger, event_time=NOW - DAY)
    with pytest.raises(LedgerError):
        answer(ledger, old)
    assert len(ledger.transactions) == 1


def test_two_statements_saved_together():
    ledger = book()
    drafts = [row(ledger, when=NOW - n * DAY, file="a" if n > 5 else "b") for n in range(1, 11)]
    outside = row(ledger, when=NOW - DAY, file="c")
    confirm_many(ledger, [DraftRef(id=d.id, version=1) for d in drafts], NOW)
    assert len(ledger.transactions) == 10
    assert outside.reason == "possible_duplicate"


def upi(ledger, ref="A", shop="Tea", when=NOW, amount=900):
    """The UPI app's own alert. It is not trusted enough to be saved without a look."""
    return capture(ledger, alert(ref_id=ref, merchant_raw=shop, event_time=when, amount_paise=amount,
                                 account_last4=None, confidence=0.82, fingerprint=uuid4().hex), uuid4(), NOW)


def bank(ledger, ref="A", when=NOW, amount=900):
    return capture(ledger, alert(ref_id=ref, merchant_raw="tea@bank", event_time=when, amount_paise=amount,
                                 source_app="bank", source_kind="bank_app", confidence=0.96,
                                 fingerprint=uuid4().hex), uuid4(), NOW)


def live(ledger):
    return [t for t in ledger.transactions if not t.deleted_at]


def test_waiting_upi_alert_and_bank_alert_with_one_reference_are_one_payment():
    ledger = book()
    assert upi(ledger).outcome == "review"
    saved = bank(ledger).transaction
    draft = ledger.drafts[0]
    assert draft.possible_duplicate_of == saved.id and "same_or_new" in draft.missing
    answer(ledger, draft, same=draft.possible_duplicate_of)
    assert len(live(ledger)) == 1


def test_two_waiting_alerts_with_one_reference_are_one_payment():
    ledger = book()
    upi(ledger), upi(ledger, shop="Tea Stall")
    first, second = ledger.drafts
    answer(ledger, first)
    assert second.possible_duplicate_of == live(ledger)[0].id
    answer(ledger, second, same=second.possible_duplicate_of)
    assert len(live(ledger)) == 1


@pytest.mark.parametrize("other", [{"ref": "B"}, {"ref": None}, {"amount": 901}])
def test_waiting_alert_is_not_questioned_without_the_same_reference_and_amount(other):
    ledger = book()
    upi(ledger)
    bank(ledger, **other)
    assert ledger.drafts[0].possible_duplicate_of is None
    answer(ledger, ledger.drafts[0])
    assert len(live(ledger)) == 2
