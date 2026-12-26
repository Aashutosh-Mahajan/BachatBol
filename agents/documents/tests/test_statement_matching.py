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


def _split(kept):
    return len([d for d in kept if not d.ask_duplicate]), len([d for d in kept if d.ask_duplicate])


def _check(rows, saved, new=0, ask=0, skipped=0):
    kept, count = filter_overlapping_drafts(rows, saved)
    assert (*_split(kept), count) == (new, ask, skipped)
    return kept


def test_shop_names_in_other_scripts_are_compared() -> None:
    _check([_draft(200, "2026-12-10", "UBER")], [_saved(200, "2026-12-10", "चाय वाला")], ask=1)
    _check([_draft(200, "2026-12-10", "चाय वाला")], [_saved(200, "2026-12-10", "चाय वाला")], skipped=1)


def test_part_of_a_word_is_not_the_same_shop() -> None:
    _check([_draft(200, "2026-12-10", "COLA HOUSE")], [_saved(200, "2026-12-10", "Ola")], ask=1)
    _check([_draft(200, "2026-12-10", "UPI SWIGGY LIMITED")], [_saved(200, "2026-12-10", "Swiggy")], skipped=1)


def test_payment_typed_without_a_shop_asks() -> None:
    _check([_draft(200, "2026-12-10", "DMART")], [_saved(200, "2026-12-10", None)], ask=1)


def test_turned_down_rows_only_hide_themselves() -> None:
    for kind in ("rejected", "removed"):
        old = [_saved(200, "2026-12-07", "Swiggy", kind=kind)]
        _check([_draft(200, "2026-12-08", "Uber")], old, new=1)
        _check([_draft(200, "2026-12-07", "Uber")], old, new=1)
        _check([_draft(200, "2026-12-07", "Swiggy")], old, skipped=1)


def test_a_turned_down_copy_does_not_hide_a_second_real_payment() -> None:
    old = [_saved(200, "2026-12-07"), _saved(200, "2026-12-07", kind="rejected", txn_id="copy")]
    _check([_draft(200, "2026-12-07"), _draft(200, "2026-12-07")], old, new=1, skipped=1)


def test_references() -> None:
    a, b = "111111111111", "222222222222"
    # The exact reference wins, whatever the order of the rows.
    both = [_saved(100, "2026-12-10"), _saved(100, "2026-12-10", ref=b, txn_id="two")]
    _check([_draft(100, "2026-12-10", ref=b), _draft(100, "2026-12-10", ref=a)], both, skipped=2)
    # Two references of one kind are two payments.
    _check([_draft(100, "2026-12-08", ref=b)], [_saved(100, "2026-12-07", ref=a)], new=1)
    _check([_draft(100, "2026-12-08", ref="B2")], [_saved(100, "2026-12-07", ref="A1")], new=1)
    # The bank's own id and a UPI reference can be the same payment.
    _check([_draft(100, "2026-12-10", ref="S99")], [_saved(100, "2026-12-10", ref=a)], ask=1)


def test_nearest_payment_is_the_one_asked_about() -> None:
    saved = [_saved(100, "2026-12-07", txn_id="far"), _saved(100, "2026-12-09", txn_id="near")]
    assert _check([_draft(100, "2026-12-10")], saved, ask=1)[0].possible_duplicate_of == "near"


def test_answered_question_is_not_asked_again() -> None:
    saved = _saved(100, "2026-12-10", "Tea")
    saved["also"] = [{"event_time": "2026-12-11", "merchant": "RAMESH K", "ref_id": None}]
    _check([_draft(100, "2026-12-11", "RAMESH K")], [saved], skipped=1)


def test_own_money_moves() -> None:
    saved = [_saved(50_000, "2026-12-10", "Cash")]
    kept = parse_statement_text(
        "Opening Balance 10,000.00\n10/12/2026 ATM CASH WITHDRAWAL Dr 500.00 9,500.00\n"
    ).drafts
    _check(kept, saved, new=1)


def test_money_in_is_named() -> None:
    drafts = parse_statement_text(
        "Opening Balance 1,000.00\n01/12/2026 NEFT SALARY ACME Cr 20,000.00 21,000.00\n"
        "02/12/2026 REFUND AMAZON Cr 100.00 21,100.00\n"
    ).drafts
    assert [d.txn_type for d in drafts] == ["income", "refund"]


def test_a_shop_called_self_is_spending() -> None:
    drafts = parse_statement_text(
        "Opening Balance 1,000.00\n01/12/2026 UPI to Self Service Cafe Dr 300.00 700.00\n"
        "02/12/2026 UPI to Self Dr 100.00 600.00\n03/12/2026 Self Transfer Dr 100.00 500.00\n"
    ).drafts
    assert [d.txn_type for d in drafts] == ["spend", "self_transfer", "self_transfer"]


def test_a_statement_as_sarvam_reads_it() -> None:
    """Made-up rows in the shape of a real reading, 27 Dec 2026."""
    result = parse_statement_text(
        "Period: 01/11/2026 to 30/11/2026\nOpening Balance: 18,250.00\n"
        "Date | Narration | Chq/Ref No | Withdrawal (Dr) | Deposit (Cr) | Balance\n"
        "01/11/2026 | UPI/DR/630500100001/ROHAN K/HDFC/rent | 630500100001 | 12,000.00 | 6,250.00\n"
        "05/11/2026 | NEFT CR SAMPLE TECH SALARY NOV | SBINN52026110501 | 42,000.00 | 48,250.00\n"
        "SAMPLE BANK Page 2 of 2\nPeriod: 01/11/2026 to 30/11/2026\n"
        "06/11/2026 | BILLPAY MSEDCL ELECTRICITY | BD0611202601 | 1,840.00 | 46,410.00\n"
        "07/11/2026 | POS REFUND 7 ELEVEN | 000000598765 | 100.00 | 46,510.00\n"
        "08/11/2026 | UPI/SHOPPER STOP/shop@okaxis/630500100002 | 100.00 | 46,410.00\n"
    )
    assert "unproven_statement_row" not in result.warnings
    assert [d.merchant for d in result.drafts] == [
        "ROHAN K", "SAMPLE TECH SALARY NOV", "BILLPAY MSEDCL ELECTRICITY", "POS REFUND 7 ELEVEN",
        result.drafts[4].merchant,
    ]
    assert "SHOPPER STOP" in result.drafts[4].merchant
    assert result.drafts[0].ref_id == "630500100001"


def test_a_payment_without_a_readable_amount_is_still_reported() -> None:
    result = parse_statement_text(
        "Opening Balance 1,000.00\n01/12/2026 UPI Cafe Dr 300.00 700.00\n02/12/2026 value 03/12/2026 UPI Shop ???\n"
    )
    assert "unproven_statement_row" in result.warnings
