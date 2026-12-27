from datetime import timedelta
from uuid import uuid4

import pytest

from contracts.models import DraftConfirm
from services import capture, confirm, edit, leaks, undo
from services.categories import guess, shop_key
from services.state import LedgerError
from services.test_services import NOW, add, alert, book, manual

DAY = timedelta(days=1)


@pytest.mark.parametrize(
    ("name", "want"),
    [
        ("SWIGGY", "food"),
        ("Swiggy Instamart", "groceries"),
        ("NETFLIX.COM", "entertainment"),
        ("Amazon Prime", "entertainment"),
        ("Amazon Pay India Pvt Ltd", "shopping"),
        ("UPI-IRCTC-WEB", "travel"),
        ("राज मेडिकल", "health"),
        ("Domino's", "food"),
        # A person, part of a word, or words that disagree: no guess.
        ("Sunita", None),
        ("Nicola Stores", None),
        ("School Canteen", None),
        ("", None),
        (None, None),
    ],
)
def test_guess(name, want):
    assert guess(name) == want


def test_an_alert_gets_a_category():
    ledger = book()
    assert add(ledger, merchant_raw="Swiggy").transaction.category == "food"
    assert add(ledger, merchant_raw="Sunita", ref_id="B").transaction.category is None
    # Money received or taken from an ATM is not a kind of spending.
    got = add(ledger, merchant_raw="Swiggy", direction="credit", txn_type="refund", ref_id="C")
    assert got.transaction.category is None


def test_captured_small_spends_are_now_found_as_a_leak():
    ledger = book()
    for n in range(12):
        when = NOW - (n * 3 + 1) * DAY
        capture(
            ledger,
            alert(merchant_raw="Swiggy", amount_paise=12000, ref_id=str(n), event_time=when, posted_at=when),
            uuid4(),
            NOW,
        )
    assert [x.kind for x in leaks(ledger, NOW).items] == ["small_daily_spends"]


def test_the_persons_choice_is_remembered_for_the_shop():
    ledger = book()
    first = add(ledger, merchant_raw="Raju Corner").transaction
    second = add(ledger, merchant_raw="RAJU CORNER PVT LTD", ref_id="B").transaction
    assert (first.category, second.category) == (None, None)
    body = manual(merchant="Raju Corner", category="food")
    done = edit(ledger, first.id, first.version, body, NOW).transaction
    assert done.category == "food" and done.version == first.version + 1
    # Its earlier unmarked payment and the next one follow. The choice beats a known name.
    assert next(t for t in ledger.transactions if t.id == second.id).category == "food"
    assert add(ledger, merchant_raw="Raju Corner", ref_id="C").transaction.category == "food"
    ledger.shop_categories[shop_key("Swiggy")] = "groceries"
    assert add(ledger, merchant_raw="Swiggy", ref_id="D").transaction.category == "groceries"


def test_a_typed_payment_without_a_category_is_filled_and_other_is_not_learned():
    ledger = book()
    got = capture(ledger, manual(merchant="Uber", category=None), uuid4(), NOW)
    assert got.transaction.category == "travel" and not ledger.shop_categories
    capture(ledger, manual(merchant="Blinkit", category="other"), uuid4(), NOW)
    assert not ledger.shop_categories


def test_a_category_changed_in_review_is_remembered():
    ledger = book()
    draft = add(ledger, merchant_raw="Raju Corner", confidence=0.5).draft
    assert draft.proposed.category is None
    final = manual(merchant="Raju Corner", category="food")
    confirm(ledger, draft.id, draft.version, DraftConfirm(final=final, merge_into=None), NOW)
    assert ledger.shop_categories == {shop_key("Raju Corner"): "food"}


def test_edit_refuses_a_stale_deleted_or_future_payment():
    ledger = book()
    tx = add(ledger).transaction
    with pytest.raises(LedgerError, match="VERSION_CONFLICT"):
        edit(ledger, tx.id, tx.version + 1, manual(), NOW)
    with pytest.raises(LedgerError, match="VALIDATION"):
        edit(ledger, tx.id, tx.version, manual(event_time=NOW + DAY), NOW)
    undo(ledger, tx.id, tx.version, NOW)
    with pytest.raises(LedgerError, match="NOT_FOUND"):
        edit(ledger, tx.id, tx.version + 1, manual(), NOW)
    # The same alert again does not bring a deleted payment back.
    assert add(ledger).outcome == "ignored"
