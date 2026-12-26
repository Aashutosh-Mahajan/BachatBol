"""Tests for pure-Python bank statement summary (Task 63 Part B)."""
from __future__ import annotations

from agents.documents.models import DocumentDraft
from agents.documents.statement_summary import (
    StatementSummary,
    extract_closing_balance_paise,
    summarize_statement,
)


def _draft(
    amount_paise: int,
    direction: str,
    merchant: str | None,
    event_time: str | None,
    *,
    category: str = "other",
    raw_line: str = "",
    status: str = "success",
) -> DocumentDraft:
    return DocumentDraft(
        amount_paise=amount_paise,
        direction=direction,  # type: ignore[arg-type]
        merchant=merchant,
        category=category,
        ref_id=None,
        event_time=event_time,
        confidence=0.9,
        reason="proven",
        raw_line=raw_line or (merchant or ""),
        status=status,  # type: ignore[arg-type]
    )


def test_single_statement_dates_balance_income_and_bills_seen_once():
    drafts = [
        _draft(5_500_000, "credit", "Demo Payroll Ltd", "2026-12-01", raw_line="NEFT SALARY Demo Payroll Ltd"),
        _draft(1_400_000, "debit", "Sample House Rent", "2026-12-05", category="rent", raw_line="UPI Sample House Rent"),
        _draft(125_000, "debit", "Tata Power Electricity", "2026-12-12", category="bills"),
        _draft(49_900, "debit", "Netflix", "2026-12-15"),
        _draft(45_000, "debit", "Corner Chai", "2026-12-20", category="food"),
        _draft(20_000, "credit", "Pinecrest Refund", "2026-12-21", raw_line="Cashback Refund Pinecrest"),
        _draft(200_000, "debit", "ATM Cash Withdrawal", "2026-12-22"),
    ]
    raw_text = (
        "Opening Balance 10,000.00\n"
        "...\n"
        "Closing Balance Rs 1,25,430.50 Cr\n"
    )
    summary = summarize_statement(drafts, raw_text=raw_text)
    assert isinstance(summary, StatementSummary)
    assert summary.from_day == "2026-12-01"
    assert summary.to_day == "2026-12-22"
    assert summary.closing_balance_paise == 12_543_050

    assert len(summary.income) == 1
    assert summary.income[0].label == "Demo Payroll Ltd"
    assert summary.income[0].amount_paise == 5_500_000
    assert summary.income[0].day_of_month == 1
    assert summary.income[0].seen == 1

    bill_labels = {b.label: b for b in summary.bills}
    assert set(bill_labels) == {"Sample House Rent", "Tata Power Electricity", "Netflix"}
    # Single statement can only show a monthly bill once -> seen=1
    assert all(b.seen == 1 for b in summary.bills)
    assert bill_labels["Sample House Rent"].day_of_month == 5
    assert bill_labels["Tata Power Electricity"].amount_paise == 125_000
    assert bill_labels["Netflix"].day_of_month == 15

    # Serialization matches CaptureStatus.statement contract keys
    as_dict = summary.to_dict()
    assert set(as_dict) == {"from_day", "to_day", "closing_balance_paise", "income", "bills"}


def test_seen_increments_across_two_months_and_excludes_prior_only():
    prior = [
        _draft(5_500_000, "credit", "Demo Payroll Ltd", "2026-11-01", raw_line="SALARY Demo Payroll Ltd"),
        _draft(1_400_000, "debit", "Sample House Rent", "2026-11-05", category="rent"),
        _draft(19_900, "debit", "Old Cancelled App", "2026-11-07", category="bills"),
    ]
    current = [
        _draft(5_500_000, "credit", "Demo Payroll Ltd", "2026-12-01", raw_line="SALARY Demo Payroll Ltd"),
        _draft(1_400_000, "debit", "Sample House Rent", "2026-12-05", category="rent"),
    ]
    summary = summarize_statement(current, prior_drafts=prior)
    assert summary.from_day == "2026-12-01"
    assert summary.to_day == "2026-12-05"
    assert summary.closing_balance_paise is None
    assert len(summary.income) == 1 and summary.income[0].seen == 2
    assert len(summary.bills) == 1 and summary.bills[0].seen == 2


def test_closing_balance_negative_dr_and_ambiguous_lines():
    assert extract_closing_balance_paise("Closing Balance 1,250.50 Dr") == -125_050
    assert extract_closing_balance_paise("Closing Balance -₹500.25") == -50_025
    assert extract_closing_balance_paise("No balance line here") is None
    # Conflicting closing balances -> never guess
    assert (
        extract_closing_balance_paise("Closing Balance 1,000.00\nClosing Balance 2,000.00")
        is None
    )
    # Hindi closing balance with Devanagari digits
    assert extract_closing_balance_paise("अंतिम शेष ₹१,२५०.००") == 125_000


def test_excludes_non_bills_and_failed_or_undated_rows():
    drafts = [
        _draft(50_000, "debit", "ATM Withdrawal", "2026-12-03", category="bills"),
        _draft(300_000, "debit", "Self Transfer Own Account", "2026-12-04", category="bills"),
        _draft(800_000, "debit", "Credit Card Bill Payment", "2026-12-06", category="bills"),
        _draft(100_000, "debit", "House Rent", "2026-12-05", category="rent", status="failed"),
        _draft(100_000, "debit", "House Rent Undated", None, category="rent"),
    ]
    summary = summarize_statement(drafts)
    assert summary.bills == []
    assert summary.income == []
    assert summary.from_day == "2026-12-03"
    assert summary.to_day == "2026-12-06"


def test_empty_statement_returns_none_dates_and_empty_lists():
    summary = summarize_statement([])
    assert summary.to_dict() == {
        "from_day": None,
        "to_day": None,
        "closing_balance_paise": None,
        "income": [],
        "bills": [],
    }
