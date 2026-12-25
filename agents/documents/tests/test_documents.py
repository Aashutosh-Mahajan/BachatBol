"""Fake-provider tests for agents.documents (receipt, screenshot, statement PDF)."""
from __future__ import annotations

from typing import Optional

from agents.documents import (
    MAX_DOCUMENT_BYTES,
    compute_file_fingerprint,
    process_document,
)

KEY = b"unit-test-hmac-key"


class FakeDocAI:
    def __init__(self, text: str) -> None:
        self.text = text
        self.calls = 0

    def extract_text(self, file_bytes: bytes, mime_type: str, *, password: Optional[str] = None) -> str:
        self.calls += 1
        return self.text


def test_receipt_picks_grand_total_over_subtotal_and_tax() -> None:
    text = """
    Chai Point
    Tax Invoice
    Date: 25/12/2026
    Subtotal: Rs 200.00
    CGST: Rs 18.00
    SGST: Rs 18.00
    Grand Total: Rs 236.00
    UPI Ref: 436012345678
    """
    provider = FakeDocAI(text)
    res = process_document(b"fake-img", "image/jpeg", "receipt", provider, secret_key=KEY)
    assert provider.calls == 1
    assert res.status == "ok"
    assert res.subtotal_paise == 20_000
    assert res.tax_paise == 3_600
    assert res.total_paise == 23_600
    assert len(res.drafts) == 1
    assert res.drafts[0].amount_paise == 23_600
    assert res.drafts[0].event_time == "2026-12-25"
    assert res.drafts[0].ref_id == "436012345678"
    assert res.drafts[0].confidence >= 0.9


def test_receipt_subtotal_tax_mismatch_flags_review() -> None:
    text = """
    Cafe Mocha
    Invoice
    Subtotal: Rs 200.00
    GST: Rs 36.00
    Grand Total: Rs 250.00
    """
    res = process_document(b"fake-img", "image/png", "receipt", FakeDocAI(text), secret_key=KEY)
    assert res.status == "review"
    assert "subtotal_tax_mismatch" in res.warnings
    assert res.drafts[0].confidence <= 0.65


def test_blurry_and_non_receipt_rejected() -> None:
    res_blur = process_document(b"img", "image/jpeg", "receipt", FakeDocAI("a\ufffd\ufffd\ufffd??"), secret_key=KEY)
    assert res_blur.status == "rejected"
    assert res_blur.reason == "blurry_or_unreadable"

    res_non = process_document(b"img", "image/jpeg", "receipt", FakeDocAI("Happy birthday! Have a great weekend ahead."), secret_key=KEY)
    assert res_non.status == "rejected"
    assert res_non.reason == "not_a_receipt"


def test_upi_screenshot_success_and_failed() -> None:
    ok_text = """
    Payment Successful
    Paid to Metro Cafe
    ₹120.00
    UPI Ref No: 512345678901
    26/12/2026
    """
    res_ok = process_document(b"shot", "image/png", "screenshot", FakeDocAI(ok_text), secret_key=KEY)
    assert res_ok.status == "ok"
    assert res_ok.drafts[0].amount_paise == 12_000
    assert res_ok.drafts[0].ref_id == "512345678901"

    fail_text = """
    Payment Failed
    Paid to Metro Cafe
    ₹120.00
    """
    res_fail = process_document(b"shot", "image/png", "screenshot", FakeDocAI(fail_text), secret_key=KEY)
    assert res_fail.status == "review"
    assert res_fail.drafts[0].status == "failed"
    assert res_fail.total_paise is None


def test_statement_parses_rows_and_skips_overlap_with_alerts() -> None:
    stmt = """
    Date Description Amount Balance
    Opening Balance 30,000.00
    24/12/2026 UPI Swiggy Ref 999888777666 Dr 450.00 29,550.00
    25/12/2026 Cashback Refund Cr 200.00 29,750.00
    26/12/2026 DMart
    Groceries 1,250.00 28,500.00
    Closing Balance 28,500.00
    """
    existing = [
        {"ref_id": "999888777666", "amount_paise": 45_000, "direction": "debit", "event_time": "2026-12-24T12:00:00+05:30"},
        {"ref_id": None, "amount_paise": 20_000, "direction": "credit", "event_time": "2026-12-25T15:00:00+05:30"},
    ]
    res = process_document(
        b"%PDF-1.4 fake",
        "application/pdf",
        "statement",
        FakeDocAI(stmt),
        secret_key=KEY,
        existing_txns=existing,
    )
    assert res.status == "ok"
    assert res.skipped_duplicates == 2
    assert len(res.drafts) == 1
    assert res.drafts[0].amount_paise == 125_000
    assert res.drafts[0].event_time == "2026-12-26"


def test_locked_huge_duplicate_and_bad_mime_rejected_before_provider() -> None:
    provider = FakeDocAI("never called")

    locked_pdf = b"%PDF-1.4 /Encrypt 10 0 R"
    res_lock = process_document(locked_pdf, "application/pdf", "statement", provider, secret_key=KEY)
    assert res_lock.status == "rejected"
    assert res_lock.reason == "password_required"

    huge = b"x" * (MAX_DOCUMENT_BYTES + 1)
    res_huge = process_document(huge, "image/png", "receipt", provider, secret_key=KEY)
    assert res_huge.status == "rejected"
    assert res_huge.reason == "file_too_large"

    bad_mime = process_document(b"abc", "video/mp4", "receipt", provider, secret_key=KEY)
    assert bad_mime.status == "rejected"
    assert bad_mime.reason == "unsupported_mime_type"

    content = b"same-receipt-bytes"
    fp = compute_file_fingerprint(content, KEY)
    res_dup = process_document(content, "image/png", "receipt", provider, secret_key=KEY, seen_fingerprints={fp})
    assert res_dup.status == "rejected"
    assert res_dup.reason == "duplicate_file"

    assert provider.calls == 0


def test_codex_regressions_grand_total_utr_slash_zero_and_dedup() -> None:
    # 1) "Grand Total Rs 236" followed by "Total GST Rs 36" -> Rs 236, not Rs 36
    receipt_gst = """
    Demo Cafe
    Subtotal Rs 200.00
    Grand Total Rs 236.00
    Total GST Rs 36.00
    """
    r1 = process_document(b"img1", "image/png", "receipt", FakeDocAI(receipt_gst), secret_key=KEY)
    assert r1.status == "ok"
    assert r1.total_paise == 23_600
    assert r1.drafts[0].amount_paise == 23_600

    # 2) Same-line trailing UTR must never become the total
    receipt_utr = """
    Demo Store
    Grand Total Rs 450.00 UTR 998877665544
    """
    r2 = process_document(b"img2", "image/png", "receipt", FakeDocAI(receipt_utr), secret_key=KEY)
    assert r2.status == "ok"
    assert r2.total_paise == 45_000
    assert r2.drafts[0].ref_id == "998877665544"

    # 3) Screenshot with only status, date, and UPI ref -> rejected, NOT Rs 2026
    shot_no_amt = """
    Payment successful
    25/12/2026
    UPI Ref 123456789012
    """
    r3 = process_document(b"img3", "image/png", "screenshot", FakeDocAI(shot_no_amt), secret_key=KEY)
    assert r3.status == "rejected"
    assert r3.drafts == []

    # 4) Statement: UPI/<ref>/Cafe picks 120.00 (not ref), Dr 0.00 980.00 skipped (not 980.00)
    stmt = """
    Date Description Amount Balance
    24/12/2026 UPI/123456789012/Cafe Dr 120.00 980.00
    25/12/2026 UPI/222333444555/Zero Dr 0.00 980.00
    """
    r4 = process_document(b"%PDF-1.4", "application/pdf", "statement", FakeDocAI(stmt), secret_key=KEY)
    assert r4.status == "ok"
    assert len(r4.drafts) == 1
    assert r4.drafts[0].amount_paise == 12_000
    assert r4.drafts[0].ref_id == "123456789012"

    # 5) Repeated ref ABC123 within one statement dedups; distinct ABC123 survives XYZ789
    stmt_refs = """
    Date Description Amount Balance
    24/12/2026 Swiggy Ref ABC123 Dr 300.00 9,700.00
    24/12/2026 Swiggy Ref ABC123 Dr 300.00 9,400.00
    """
    existing = [
        {"ref_id": "XYZ789", "amount_paise": 30_000, "direction": "debit", "event_time": "2026-12-24T12:00:00+05:30"},
    ]
    r5 = process_document(
        b"%PDF-1.4",
        "application/pdf",
        "statement",
        FakeDocAI(stmt_refs),
        secret_key=KEY,
        existing_txns=existing,
    )
    assert r5.status == "ok"
    assert len(r5.drafts) == 1
    assert r5.skipped_duplicates == 1
    assert r5.drafts[0].ref_id == "ABC123"


def test_codex_regressions_round2_time_inline_gst_and_merchant_number() -> None:
    # 1) Screenshot with time 14:37 and no amount -> rejected, NOT Rs 37
    shot_time = """
    Payment successful
    25/12/2026 14:37
    UPI Ref 123456789012
    """
    s1 = process_document(b"s1", "image/png", "screenshot", FakeDocAI(shot_time), secret_key=KEY)
    assert s1.status == "rejected"
    assert s1.drafts == []

    # 2) Receipt inline "(includes GST Rs 36)" -> Grand Total Rs 236, NOT Rs 36
    rec_inline = """
    Demo Cafe
    Grand Total Rs 236 (includes GST Rs 36)
    """
    s2 = process_document(b"s2", "image/png", "receipt", FakeDocAI(rec_inline), secret_key=KEY)
    assert s2.status == "ok"
    assert s2.total_paise == 23_600
    assert s2.drafts[0].amount_paise == 23_600

    # 3) Statement merchant with number "Cafe 24 Dr 120.00 980.00" -> Rs 120, NOT Rs 24
    stmt_m = """
    Date Description Amount Balance
    25/12/2026 Cafe 24 Dr 120.00 980.00
    """
    s3 = process_document(b"%PDF-1.4", "application/pdf", "statement", FakeDocAI(stmt_m), secret_key=KEY)
    assert s3.status == "ok"
    assert len(s3.drafts) == 1
    assert s3.drafts[0].amount_paise == 12_000


def test_codex_regressions_round3_suffix_drcr_balance_and_gst_percent() -> None:
    # 1) Statement suffix marker order: "Cafe 120.00 Dr 980.00" -> Rs 120, NOT Rs 980
    stmt_both = """
    Date Description Amount Balance
    25/12/2026 Cafe 120.00 Dr 980.00
    26/12/2026 Cafe 24 Dr 120.00 980.00
    """
    r1 = process_document(b"%PDF-1.4", "application/pdf", "statement", FakeDocAI(stmt_both), secret_key=KEY)
    assert r1.status == "ok"
    assert [d.amount_paise for d in r1.drafts] == [12_000, 12_000]

    # 2) Screenshot with "Available balance Rs 980" -> Rs 120, NOT Rs 980
    shot_bal = """
    Payment successful
    Paid to Cafe Rs 120 Available balance Rs 980
    """
    r2 = process_document(b"b2", "image/png", "screenshot", FakeDocAI(shot_bal), secret_key=KEY)
    assert r2.status == "ok"
    assert r2.drafts[0].amount_paise == 12_000

    # 3) Receipt "Grand Total (incl GST 18%) Rs 236" -> Rs 236, NOT Rs 18
    rec_pct = """
    Demo Cafe
    Grand Total (incl GST 18%) Rs 236
    """
    r3 = process_document(b"r3", "image/png", "receipt", FakeDocAI(rec_pct), secret_key=KEY)
    assert r3.status == "ok"
    assert r3.total_paise == 23_600
    assert r3.drafts[0].amount_paise == 23_600


def test_doc_cases_33_and_dedup_rules() -> None:
    from agents.documents.models import DocumentDraft
    from agents.documents.parser import (
        filter_overlapping_drafts,
        parse_receipt_text as R,
        parse_screenshot_text as P,
        parse_statement_text as T,
    )

    H = "Chai Corner\nInvoice 14\n"
    D, C = "debit", "credit"
    cases = [
        ("R cash tendered", R, H + "Sub Total 400.00\nGST 36.00\nGrand Total 436.00\nAmount Paid 500.00\nChange 64.00", [(436, D)]),
        ("R total items first", R, H + "Total Items 5\nTea 40.00\nTotal Rs 200.00", [(200, D)]),
        ("R total qty after", R, H + "Total Rs 200.00\nTotal Qty 5", [(200, D)]),
        ("R total savings", R, H + "Total Savings Rs 50.00\nTotal Rs 200.00", [(200, D)]),
        ("R amount next line", R, H + "Subtotal\n400.00\nGrand Total\n436.00", [(436, D)]),
        ("R round off", R, H + "Sub Total 435.60\nCGST 9% 10.00\nRound off 0.40\nGrand Total 446.00", [(446, D)]),
        ("R GST percent", R, H + "Subtotal 200.00\nCGST 18.00 @ 9%\nSGST 18.00 @ 9%\nGrand Total 236.00", [(236, D)]),
        ("R total before discount", R, H + "Total 500.00\nDiscount 100.00\nNet Amount 400.00", [(400, D)]),
        ("R refund", R, H + "REFUND RECEIPT\nTotal Rs 200.00", [(200, C)]),
        ("R dollars", R, "Cafe NYC\nReceipt\nTotal $ 20.00", None),
        ("R Hindi", R, "चाय कॉर्नर\nरसीद\nकुल ₹200.00", [(200, D)]),
        ("P plain", P, "Paid to Asha Stores\n₹250\nUPI Ref 612345678901\n25 Dec 2026, 2:37 pm", [(250, D)]),
        ("P cashback first", P, "You won ₹20 cashback\nPaid to Asha Stores\n₹250\nUPI Ref 612345678901", [(250, D)]),
        ("P balance first", P, "Available balance ₹9,800.00\nPayment successful\nPaid to Asha ₹250\nUTR 612345678901", [(250, D)]),
        ("P request", P, "Payment request from Ravi\n₹900\nPay  Decline\nUPI", None),
        ("P same line balance", P, "UPI payment Rs 250 debited, Avl Bal Rs 9,800", [(250, D)]),
        ("P to be refunded", P, "Payment failed\n₹250 will be refunded in 3 days\nUPI Ref 612345678901", None),
        ("S Dr after amount", T, "25/12/2026 CAFE 120.00 Dr 980.00 Cr", [(120, D)]),
        ("S Cr after amount", T, "25/12/2026 SALARY ACME 60,000.00 Cr 90,000.00 Cr", [(60000, C)]),
        ("S columns debit", T, "Date Description Debit Credit Balance\n25/12/2026 CAFE 120.00 0.00 980.00", [(120, D)]),
        ("S columns credit", T, "Date Description Debit Credit Balance\n25/12/2026 ACME PAYROLL 0.00 60,000.00 90,000.00", [(60000, C)]),
        ("S credit by balance only", T, "25/12/2026 CAFE 100.00 1,000.00\n26/12/2026 RAVI 500.00 1,500.00", [(100, D), (500, C)]),
        ("S digit in name", T, "25/12/2026 7 ELEVEN 120.00 980.00", [(120, D)]),
        ("S month name", T, "25 Dec 2026 CAFE 120.00 980.00\n26-Dec-26 METRO 40.00 940.00", [(120, D), (40, D)]),
        ("S cheque no", T, "25/12/2026 CHQ 004512 1,500.00 8,500.00", [(1500, D)]),
        ("S header account", T, "Account 4455667 statement 01/12/2026 to 31/12/2026\n25/12/2026 CAFE 120.00 980.00", [(120, D)]),
        ("S row split", T, "25/12/2026 UPI/612345678901/ASHA\nSTORES PVT 120.00 980.00", [(120, D)]),
        ("S row split with no in name", T, "25/12/2026 SHOP NO 12\nMAIN ROAD 120.00 980.00", [(120, D)]),
        ("S credit card word", T, "25/12/2026 CREDIT CARD BILL 5,000.00 20,000.00", [(5000, D)]),
        ("S purchase refund", T, "25/12/2026 REFUND PURCHASE AMZN 700.00 Cr 9,700.00", [(700, C)]),
        ("S failed reversal", T, "25/12/2026 UPI REVERSAL ASHA 250.00 Cr 1,250.00", [(250, C)]),
        ("S wrapped after amt", T, "25/12/2026 CAFE 120.00 980.00\nPage 1 of 2\n26/12/2026 METRO 40.00 940.00", [(120, D), (40, D)]),
        ("S lakh", T, "25/12/2026 RENT Dr 1,20,000.00 3,40,000.00", [(120000, D)]),
    ]
    for name, fn, text, expected in cases:
        res = fn(text)
        got = [(d.amount_paise / 100, d.direction) for d in res.drafts]
        if expected is None:
            assert res.status != "ok", f"{name}: got ok {got}"
        else:
            want = [(float(a), b) for a, b in expected]
            assert got == want, f"{name}: got {got} want {want} (status={res.status})"

    def _d(amt: int, ref: str | None, day: str = "2026-12-25") -> DocumentDraft:
        return DocumentDraft(
            amount_paise=amt, direction="debit", merchant="x", category="other",
            ref_id=ref, event_time=day, confidence=0.8, reason="", raw_line="",
        )

    kept, _ = filter_overlapping_drafts(
        [_d(12000, None), _d(12000, None)],
        [{"amount_paise": 12000, "direction": "debit", "event_time": "2026-12-25", "ref_id": None}],
    )
    assert len(kept) == 1
    _, skipped_utc = filter_overlapping_drafts(
        [_d(12000, None, "2026-12-26")],
        [{"amount_paise": 12000, "direction": "debit", "event_time": "2026-12-25T20:00:00Z", "ref_id": None}],
    )
    assert skipped_utc == 1


def test_360_generated_documents_zero_wrong_ok() -> None:
    import random
    from agents.documents.parser import (
        parse_receipt_text,
        parse_screenshot_text,
        parse_statement_text,
    )

    rng = random.Random(20261225)
    wrong = 0
    empty = 0

    # 120 randomized receipts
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
        text = f"Demo Store {i}\nInvoice {100 + i}\n" + "\n".join(lines)
        res = parse_receipt_text(text)
        if not res.drafts or res.status != "ok":
            empty += 1
        elif res.drafts[0].amount_paise != total:
            wrong += 1

    # 120 randomized screenshots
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
        if not res.drafts or res.status != "ok":
            empty += 1
        elif res.drafts[0].amount_paise != amt * 100:
            wrong += 1

    # 120 randomized multi-row statements with running balance proof
    for i in range(120):
        bal = rng.randint(50000, 500000) * 100
        lines = [f"Opening Balance {bal / 100:,.2f}"]
        expected: list[tuple[int, str]] = []
        for r in range(rng.randint(2, 5)):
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
        if res.status != "ok" or len(res.drafts) != len(expected):
            empty += 1
        else:
            for d, (ea, ed) in zip(res.drafts, expected):
                if (d.amount_paise, d.direction) != (ea, ed):
                    wrong += 1

    print(f"GENERATED 360: wrong={wrong}, empty_or_review={empty}")
    assert wrong == 0, f"Found {wrong} wrong ok results out of 360 generated docs"
