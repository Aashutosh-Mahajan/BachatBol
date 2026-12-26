"""Statement matching rules from memory 867. Fakes only."""
from __future__ import annotations

from agents.documents import DocumentDraft, filter_overlapping_drafts, parse_statement_text


def _draft(
    amount: int,
    day: str,
    merchant: str | None = "Swiggy",
    ref: str | None = None,
    direction: str = "debit",
) -> DocumentDraft:
    return DocumentDraft(
        amount_paise=amount,
        direction=direction,  # type: ignore[arg-type]
        merchant=merchant,
        category="other",
        ref_id=ref,
        event_time=day,
        confidence=0.9,
        reason="statement_row",
        raw_line="",
    )


def _saved(
    amount: int,
    day: str,
    merchant: str | None = "Swiggy",
    ref: str | None = None,
    txn_id: str = "11111111-1111-1111-1111-111111111111",
    direction: str = "debit",
    kind: str = "saved",
    txn_type: str = "spend",
) -> dict:
    return {
        "id": txn_id,
        "amount_paise": amount,
        "direction": direction,
        "event_time": day,
        "merchant": merchant,
        "ref_id": ref,
        "kind": kind,
        "txn_type": txn_type,
    }


def test_posted_one_and_three_days_later_asks() -> None:
    saved = [_saved(12_000, "2026-12-10")]
    for day in ("2026-12-11", "2026-12-13"):
        kept, skipped = filter_overlapping_drafts([_draft(12_000, day)], saved)
        assert skipped == 0
        assert len(kept) == 1
        assert kept[0].ask_duplicate is True
        assert kept[0].possible_duplicate_of == saved[0]["id"]


def test_posted_four_days_later_is_new() -> None:
    kept, skipped = filter_overlapping_drafts(
        [_draft(12_000, "2026-12-14")],
        [_saved(12_000, "2026-12-10")],
    )
    assert skipped == 0
    assert len(kept) == 1
    assert kept[0].ask_duplicate is False
    assert kept[0].possible_duplicate_of is None


def test_same_amount_two_shops_asks() -> None:
    kept, skipped = filter_overlapping_drafts(
        [_draft(12_000, "2026-12-10", merchant="DMart")],
        [_saved(12_000, "2026-12-10", merchant="Swiggy")],
    )
    assert skipped == 0
    assert len(kept) == 1
    assert kept[0].ask_duplicate is True


def test_two_real_equal_payments_keeps_the_second() -> None:
    kept, skipped = filter_overlapping_drafts(
        [_draft(12_000, "2026-12-10"), _draft(12_000, "2026-12-10")],
        [_saved(12_000, "2026-12-10")],
    )
    assert skipped == 1
    assert len(kept) == 1
    assert kept[0].ask_duplicate is False


def test_receipt_still_in_review_plus_statement_does_not_offer_as_new() -> None:
    kept, skipped = filter_overlapping_drafts(
        [_draft(25_000, "2026-12-25", merchant="Asha Cafe")],
        [_saved(25_000, "2026-12-25", merchant="Asha Cafe", kind="open", txn_id="draft-1")],
    )
    assert skipped == 1
    assert kept == []


def test_two_overlapping_statements_skip_the_repeat() -> None:
    first = [_saved(45_000, "2026-12-24", merchant="Swiggy", kind="open", txn_id="draft-a")]
    kept, skipped = filter_overlapping_drafts(
        [_draft(45_000, "2026-12-24", merchant="Swiggy"), _draft(20_000, "2026-12-25", merchant="Cafe")],
        first,
    )
    assert skipped == 1
    assert [d.amount_paise for d in kept] == [20_000]


def test_row_rejected_earlier_is_not_offered_again() -> None:
    kept, skipped = filter_overlapping_drafts(
        [_draft(12_000, "2026-12-10")],
        [_saved(12_000, "2026-12-10", kind="rejected")],
    )
    assert skipped == 1
    assert kept == []


def test_same_bank_reference_is_the_same_payment() -> None:
    kept, skipped = filter_overlapping_drafts(
        [_draft(12_000, "2026-12-14", merchant="Other", ref="ABC123")],
        [_saved(12_000, "2026-12-10", merchant="Swiggy", ref="ABC123")],
    )
    assert skipped == 1
    assert kept == []


def test_cash_withdrawal_is_typed_atm() -> None:
    text = """
    Opening Balance 10,000.00
    24/12/2026 ATM CASH WITHDRAWAL Dr 2,000.00 8,000.00
    25/12/2026 SWIGGY Dr 450.00 7,550.00
    """
    result = parse_statement_text(text)
    kinds = [(d.amount_paise, getattr(d, "txn_type", None), d.merchant) for d in result.drafts]
    assert any(amount == 200_000 and kind == "atm" for amount, kind, _ in kinds)
    assert any(amount == 45_000 and kind in (None, "spend") for amount, kind, _ in kinds)
