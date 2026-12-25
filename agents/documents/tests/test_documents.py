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
