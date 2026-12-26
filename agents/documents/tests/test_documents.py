"""Tests for agents.documents (proof-based rules, safety guardrails, fakes only)."""
from __future__ import annotations

import random

from agents.documents import (
    DocumentDraft,
    DocumentParseResult,
    MAX_DOCUMENT_BYTES,
    compute_file_fingerprint,
    filter_overlapping_drafts,
    parse_receipt_text,
    parse_screenshot_text,
    parse_statement_text,
    process_document,
)

KEY = b"test-only-hmac-key-not-a-secret"


class FakeDocAI:
    def __init__(self, text: str) -> None:
        self.text = text
        self.calls = 0

    def extract_text(self, file_bytes: bytes, mime_type: str, *, password: str | None = None) -> str:
        self.calls += 1
        return self.text


def test_receipt_picks_grand_total_and_always_returns_review() -> None:
    text = """
    Asha Cafe
    Subtotal Rs 400.00
    CGST Rs 36.00
    SGST Rs 36.00
    Grand Total Rs 472.00
    UPI Ref 123456789012
    25/12/2026
    """
    res = process_document(b"fake-png", "image/png", "receipt", FakeDocAI(text), secret_key=KEY)
    assert res.status == "review"  # Lead rule: receipts never return ok
    assert res.total_paise == 47_200
    assert res.subtotal_paise == 40_000
    assert res.tax_paise == 7_200
    assert res.drafts[0].amount_paise == 47_200
    assert res.drafts[0].ref_id == "123456789012"


def test_receipt_non_completed_and_malformed_return_empty() -> None:
    for text in (
        "Asha Traders\nQUOTATION / ESTIMATE\nTotal Rs 5,000",
        "Asha Traders\nInvoice\nTotal Rs 5,000\nPayment status: UNPAID",
        "Chai Corner\nTotal Rs 5,000\nAdvance paid Rs 2,000\nBalance due Rs 3,000",
        "HDFC Card statement bill\nTotal Amount Due Rs 12,000\nMinimum Amount Due Rs 600",
        "Chai Corner\nInvoice 14\nTotal Rs 1.200.00",
        "Chai Corner\nरसीद\nबकाया ₹500.00",
    ):
        res = parse_receipt_text(text)
        assert res.status != "ok"
        assert res.drafts == []
        assert res.total_paise is None


def test_receipt_discount_amount_paid_and_inline_gst() -> None:
    # Codex check: generic Total Rs 687, Discount Rs 50, Amount Paid Rs 637 -> 637
    r1 = parse_receipt_text("Demo Shop\nTotal Rs 687\nDiscount Rs 50\nAmount Paid Rs 637")
    assert r1.status == "review"
    assert r1.drafts[0].amount_paise == 63_700

    r2 = parse_receipt_text("Demo Cafe\nGrand Total (incl GST 18%) Rs 236")
    assert r2.status == "review"
    assert r2.drafts[0].amount_paise == 23_600

    r3 = parse_receipt_text("Demo Cafe\nGrand Total Rs 236 (includes GST Rs 36)")
    assert r3.status == "review"
    assert r3.drafts[0].amount_paise == 23_600


def test_screenshot_safety_and_non_completed() -> None:
    ok_shot = "Paid to Chai Corner\n₹150.00\nCompleted\nUPI Ref 444555666777\n25/12/2026 14:37"
    r_ok = parse_screenshot_text(ok_shot)
    assert r_ok.status == "review"  # Lead rule: screenshots never return ok
    assert r_ok.drafts[0].amount_paise == 15_000

    # Non-completed, noise-only, and time-only screenshots must return EMPTY
    for bad in (
        "Payment not successful\nPaid to Asha ₹250\nUPI Ref 612345678901",
        "Payment successful\n25/12/2026 14:37\nUPI Ref 123456789012",
        "Payment successful\nGST Rs 18\nUPI Ref 123456789012",
        "Payment successful\nSavings Rs 50\nUPI Ref 123456789012",
        "Congratulations! ₹5,000 credited, claim now\nupi link",
        "Payment successful offers: loan up to ₹2,00,000\nUPI",
        "Paid to Asha ₹250\nCompleted\nAmount returned to your bank\nUPI Ref 612345678901",
        "Payment request from Ravi\n₹900\nPay  Decline\nUPI",
        "भुगतान असफल\n₹250\nUPI Ref 612345678901",
    ):
        r = parse_screenshot_text(bad)
        assert r.status != "ok", bad
        assert r.drafts == [], bad


def test_statement_running_balance_and_column_reconciliation() -> None:
    # Proven oldest-first statement
    stmt_ok = """
    Opening Balance 30,000.00
    24/12/2026 UPI Swiggy Ref 999888777666 Dr 450.00 29,550.00
    25/12/2026 Cashback Refund Cr 200.00 29,750.00
    26/12/2026 DMart
    Groceries 1,250.00 28,500.00
    """
    existing = [
        {"ref_id": "999888777666", "amount_paise": 45_000, "direction": "debit", "event_time": "2026-12-24T12:00:00+05:30"},
        {"ref_id": None, "amount_paise": 20_000, "direction": "credit", "event_time": "2026-12-25T15:00:00+05:30", "merchant": "Cashback Refund"},
    ]
    import io
    import pikepdf

    out = io.BytesIO()
    with pikepdf.Pdf.new() as pdf:
        pdf.add_blank_page()
        pdf.save(out)
    res = process_document(out.getvalue(), "application/pdf", "statement", FakeDocAI(stmt_ok), secret_key=KEY, existing_txns=existing)
    assert res.status == "review"  # Statements also always go to review
    assert res.skipped_duplicates == 2
    assert len(res.drafts) == 1
    assert res.drafts[0].amount_paise == 125_000

    # Codex check: opening 2000, delta 637, claimed 687 -> MUST NOT be accepted (neither raw nor 3-column)
    bad_raw = "Opening Balance 2,000.00\n25/12/2026 Books Dr 687.00 1,363.00"
    r_raw = parse_statement_text(bad_raw)
    assert r_raw.status == "review"
    assert r_raw.drafts == []

    bad_cols = "Date Description Debit Credit Balance\nOpening Balance 2,000.00\n25/12/2026 Books 687.00 0.00 1,363.00"
    r_cols = parse_statement_text(bad_cols)
    assert r_cols.status == "review"
    assert r_cols.drafts == []


def test_statement_newest_first_and_dedup_rules() -> None:
    newest = "26/12/2026 RAVI 500.00 1,400.00\n25/12/2026 CAFE 100.00 900.00"
    r = parse_statement_text(newest)
    assert r.status == "review"  # First row seeds balance, second row is proven
    assert [(d.amount_paise, d.direction) for d in r.drafts] == [(50_000, "credit")]

    def _d(amt: int, ref: str | None, day: str = "2026-12-25") -> DocumentDraft:
        return DocumentDraft(
            amount_paise=amt, direction="debit", merchant="x", category="other",
            ref_id=ref, event_time=day, confidence=0.8, reason="", raw_line="",
        )

    # 1-to-1 matching: two equal no-ref drafts, one captured -> keep 1
    kept, _ = filter_overlapping_drafts(
        [_d(12000, None), _d(12000, None)],
        [{"amount_paise": 12000, "direction": "debit", "event_time": "2026-12-25", "ref_id": None, "merchant": "x"}],
    )
    assert len(kept) == 1

    # Distinct ref_id survives; duplicate ref_id within batch deduplicates
    kept_ref, skipped_ref = filter_overlapping_drafts(
        [_d(30000, "ABC123"), _d(30000, "ABC123")],
        [{"amount_paise": 30000, "direction": "debit", "event_time": "2026-12-25", "ref_id": "XYZ789"}],
    )
    assert len(kept_ref) == 1 and skipped_ref == 1 and kept_ref[0].ref_id == "ABC123"

    # UTC evening converts to next day IST
    _, skipped_utc = filter_overlapping_drafts(
        [_d(12000, None, "2026-12-26")],
        [{"amount_paise": 12000, "direction": "debit", "event_time": "2026-12-25T20:00:00Z", "ref_id": None, "merchant": "x"}],
    )
    assert skipped_utc == 1


def test_locked_huge_duplicate_and_bad_mime_rejected_before_provider() -> None:
    provider = FakeDocAI("never called")
    assert process_document(b"%PDF-1.4 /Encrypt 10 0 R", "application/pdf", "statement", provider, secret_key=KEY).reason == "invalid_pdf"
    assert process_document(b"x" * (MAX_DOCUMENT_BYTES + 1), "image/png", "receipt", provider, secret_key=KEY).reason == "file_too_large"
    assert process_document(b"abc", "video/mp4", "receipt", provider, secret_key=KEY).reason == "unsupported_mime_type"
    content = b"same-receipt-bytes"
    fp = compute_file_fingerprint(content, KEY)
    assert process_document(content, "image/png", "receipt", provider, secret_key=KEY, seen_fingerprints={fp}).reason == "duplicate_file"
    assert provider.calls == 0


def test_360_generated_documents_zero_unproven_ok_and_zero_wrong() -> None:
    rng = random.Random(20261225)
    wrong = 0
    unproven_ok = 0
    empty = 0

    for i in range(120):
        subtotal = rng.randint(50, 5000) * 100
        gst = (subtotal * rng.choice([5, 12, 18])) // 100
        disc = rng.choice([0, 0, rng.randint(10, 50) * 100])
        if disc >= subtotal:
            disc = 0
        total = subtotal + gst - disc
        lines = [
            f"Subtotal Rs {subtotal / 100:.2f}",
            f"GST Rs {gst / 100:.2f}",
            f"Total Items {rng.randint(1, 9)}",
            f"Total Savings Rs {rng.randint(10, 99):.2f}",
        ]
        if disc:
            lines.append(f"Discount Rs {disc / 100:.2f}")
        lines.append(f"Grand Total Rs {total / 100:.2f}")
        rng.shuffle(lines)
        res = parse_receipt_text(f"Demo Store {i}\nInvoice {100 + i}\n" + "\n".join(lines))
        if res.status == "ok":
            unproven_ok += 1
        if not res.drafts:
            empty += 1
        elif res.drafts[0].amount_paise != total:
            wrong += 1

    for i in range(120):
        amt = rng.randint(10, 25000)
        bal = rng.randint(500, 99000)
        cb = rng.randint(5, 50)
        ref = f"6{rng.randint(10**10, 10**11 - 1)}"
        parts = [
            f"Paid to Merchant {i}",
            f"₹{amt}",
            f"Available balance ₹{bal}.00",
            f"You won ₹{cb} cashback",
            f"UPI Ref {ref}",
            f"{rng.randint(1, 28)} Dec 2026, {rng.randint(1, 12)}:{rng.randint(10, 59)} pm",
        ]
        rng.shuffle(parts)
        res = parse_screenshot_text("\n".join(parts))
        if res.status == "ok":
            unproven_ok += 1
        if not res.drafts:
            empty += 1
        elif res.drafts[0].amount_paise != amt * 100:
            wrong += 1

    for i in range(120):
        bal = rng.randint(50000, 500000) * 100
        lines = [f"Opening Balance {bal / 100:,.2f}"]
        expected: list[tuple[int, str]] = []
        for _ in range(rng.randint(2, 5)):
            amt = rng.randint(50, 4000) * 100
            direction = rng.choice(["debit", "credit"])
            if direction == "debit" and amt >= bal:
                direction = "credit"
            bal = bal - amt if direction == "debit" else bal + amt
            expected.append((amt, direction))
            marker = "Dr" if direction == "debit" else "Cr"
            day = f"{rng.randint(1, 28):02d}/12/2026"
            merchant = rng.choice(["7 ELEVEN", "CAFE 24", "METRO", "ACME PAYROLL", "SHOP NO 12"])
            if rng.random() < 0.5:
                lines.append(f"{day} {merchant} {marker} {amt / 100:,.2f} {bal / 100:,.2f}")
            else:
                lines.append(f"{day} {merchant} {amt / 100:,.2f} {marker} {bal / 100:,.2f}")
        res = parse_statement_text("\n".join(lines))
        if len(res.drafts) != len(expected):
            empty += 1
        else:
            for d, (ea, ed) in zip(res.drafts, expected):
                if (d.amount_paise, d.direction) != (ea, ed):
                    wrong += 1

    print(f"GENERATED 360: wrong={wrong}, unproven_ok={unproven_ok}, empty={empty}")
    assert wrong == 0
    assert unproven_ok == 0


def test_lead_final_checks_first_dcb_row_non_completed_and_hindi_shot() -> None:
    # 1) First row of Debit/Credit/Balance table with NO opening balance -> review, empty
    first_dcb = (
        "Date Description Debit Credit Balance\n"
        "01/12/2026 7 Eleven 663.39 0.00 52,028.01"
    )
    r_dcb = parse_statement_text(first_dcb)
    assert r_dcb.status == "review"
    assert r_dcb.drafts == []

    # 2) Additional non-completed phrases leave amount empty
    for phrase in (
        "Payment is processing ₹500",
        "Payment not completed ₹500",
        "Payment awaiting approval ₹500",
        "Payment could not be completed ₹500",
        "Bank could not credit ₹500",
        "Total Outstanding ₹500",
        "Credit Note Total ₹500",
        "Order Cash on delivery Total ₹500",
    ):
        rr = parse_receipt_text(phrase)
        rs = parse_screenshot_text(phrase)
        assert rr.status != "ok" and rr.drafts == [], phrase
        assert rs.status != "ok" and rs.drafts == [], phrase

    # Conflicting Cr marker vs debit balance delta -> review, empty
    conflict = "Opening Balance 2,000.00\n25/12/2026 Cafe Cr 637.00 1,363.00"
    r_conf = parse_statement_text(conflict)
    assert r_conf.status == "review"
    assert r_conf.drafts == []

    # 3) Normal Hindi paid screenshot suggests Rs 80 in review
    hi_shot = "भुगतान सफल\n₹80\nचाय वाला"
    r_hi = parse_screenshot_text(hi_shot)
    assert r_hi.status == "review"
    assert len(r_hi.drafts) == 1
    assert r_hi.drafts[0].amount_paise == 8_000
