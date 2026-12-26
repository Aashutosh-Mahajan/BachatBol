"""Bank statements printed in two columns, or with a Dr/Cr mark and no balance. All rows are invented."""
from __future__ import annotations

import json
import random
from collections import Counter
from pathlib import Path

import pytest

from agents.documents.parser import parse_statement_text

HEAD = "Date Description Dr/Cr Amt"
CAFE = (10_000, "debit", "2026-12-10")
METRO = (125_000, "credit", "2026-12-16")
FUEL = (45_050, "debit", "2026-12-11")
BOOKS = (3_000, "debit", "2026-12-17")


def _rows(text: str) -> list[tuple[int, str, str]]:
    return [(d.amount_paise, d.direction, d.event_time) for d in parse_statement_text(text).drafts]


@pytest.mark.parametrize("text,expected", [
    # Read one column after the other.
    (f"{HEAD}\n2026-12-10 Cafe Dr 100.00\n2026-12-11 Fuel Dr 450.50\n{HEAD}\n2026-12-16 Metro Cr 1,250.00", [CAFE, FUEL, METRO]),
    # Read straight across both columns.
    (f"{HEAD} {HEAD}\n10/12/2026 Cafe Dr 100.00 16/12/2026 Metro Cr 1,250.00\n11/12/2026 Fuel Dr 450.50 17/12/2026 Books Dr 30.00",
     [CAFE, METRO, FUEL, BOOKS]),
    # The left column is longer.
    (f"{HEAD} {HEAD}\n10/12/2026 Cafe Dr 100.00 16/12/2026 Metro Cr 1,250.00\n11/12/2026 Fuel Dr 450.50", [CAFE, METRO, FUEL]),
    # A table, with the mark after the amount and a rupee sign.
    ("Date | Particulars | Amount (INR) | Dr/Cr\n10 Dec 2026 | Shop no 12 | ₹100.00 | Dr\n16 Dec 2026 | Metro | 1,250.00 | Cr", [CAFE, METRO]),
    # Every cell on its own line.
    ("Date\nDescription\nDr/Cr\nAmount\n10/12/2026\nCafe\nDr\n100.00\n16/12/2026\nMetro\nCr\n1,250.00", [CAFE, METRO]),
    # A long name that wraps to a second line.
    (f"{HEAD}\n10/12/2026 Cafe on the\nsecond floor Dr 100.00\n16/12/2026 Metro Cr 1,250.00", [CAFE, METRO]),
    # "Debit" and "Credit" in full, and a credit card bill paid from the account.
    ("Date Details Amount Debit/Credit\n10/12/2026 Credit card bill 100.00 Debit\n16/12/2026 Metro 1,250.00 Credit", [CAFE, METRO]),
])
def test_clear_rows_are_read(text: str, expected: list[tuple[int, str, str]]) -> None:
    result = parse_statement_text(text)
    assert _rows(text) == expected
    assert result.status == "review"  # Never saved without the person's yes.
    assert "no_running_balance" in result.warnings


def test_two_columns_with_a_balance_are_put_in_order_and_still_proven() -> None:
    head = "Date Description Debit Credit Balance"
    text = (
        f"{head} {head}\nOpening Balance 1,000.00\n"
        "10/12/2026 A 100.00 0.00 900.00 12/12/2026 C 0.00 50.00 750.00\n"
        "11/12/2026 B 200.00 0.00 700.00 13/12/2026 D 50.00 0.00 700.00"
    )
    assert _rows(text) == [
        (10_000, "debit", "2026-12-10"), (20_000, "debit", "2026-12-11"),
        (5_000, "credit", "2026-12-12"), (5_000, "debit", "2026-12-13"),
    ]
    assert (99_900, "debit", "2026-12-10") not in _rows(text.replace("A 100.00", "A 999.00"))


def test_value_date_beside_the_date_is_still_one_entry() -> None:
    text = "Opening Balance 1,000.00\n10/12/2026 11/12/2026 Cafe Dr 100.00 900.00"
    assert _rows(text) == [CAFE]


@pytest.mark.parametrize("line", [
    "10/12/2026 11/12/2026 Cafe Dr 100.00",  # Which date?
    "10/12/2026 Cafe 100.00",  # No side.
    "10/12/2026 Cafe Dr Cr 100.00",  # Two sides.
    "10/12/2026 Refund Dr 100.00",  # The words and the mark disagree.
    "10/12/2026 Cafe Dr 100.00 200.00",  # Two amounts.
    "10/12/2026 Cafe 200.00 Dr 100.00",
    "10/12/2026 Cafe Dr 1 250.00",  # A lost comma.
    "10/12/2026 Cafe Dr 1, 250.00",
    "10/12/2026 Cafe 1 250.00 Dr",
    "10/12/2026 Cafe Dr -100.00",
    "10/12/2026 Cafe Dr 0.00",
    "10/12/2026 Cafe Dr 100",  # No paise printed: could be cut off.
    "10/12/2026 Cafe failed Dr 100.00",
    "10/12/2026 Cafe USD 5.00 Dr 100.00",
    "31/02/2026 Cafe Dr 100.00",
    "10/12/2026 Total Dr 100.00",
    "10/12/2026 Cafe\nTotal Dr 100.00",
    "10/12/2026 Cafe\n11 Dec Fuel Dr 100.00",  # The second date lost its year.
    "10/12/2026\n11/12/2026\nCafe\nFuel\nDr\n100.00",  # All dates first, then the rest.
    "10/12/2026 Cafe 16/12/2026 Metro\nDr 100.00",
])
def test_unclear_rows_stay_out_and_say_so(line: str) -> None:
    result = parse_statement_text(f"{HEAD}\n{line}")
    assert result.drafts == []
    assert "unproven_statement_row" in result.warnings


@pytest.mark.parametrize("extra", ["Minimum amount due 500.00", "Credit limit 50,000.00", "Loan account 4411"])
def test_card_and_loan_papers_are_not_read_this_way(extra: str) -> None:
    assert _rows(f"{extra}\n{HEAD}\n10/12/2026 Cafe Dr 100.00") == []


def test_no_marked_header_or_a_balance_column_keeps_the_strict_reading() -> None:
    assert _rows("10/12/2026 Cafe Dr 100.00") == []
    assert _rows("Date Description Dr/Cr Amount Balance\n10/12/2026 Cafe Dr 100.00 900.00") == []


def test_printed_totals_that_do_not_add_up_are_reported() -> None:
    page = f"Opening Balance 1,000.00\n{HEAD}\n10/12/2026 Cafe Dr 100.00\nClosing Balance "
    assert "closing_balance_mismatch" not in parse_statement_text(page + "900.00").warnings
    assert "closing_balance_mismatch" in parse_statement_text(page + "850.00").warnings


def test_the_two_column_sample_file() -> None:
    path = Path(__file__).resolve().parents[3] / "evals" / "files" / "expected.json"
    sample = next(f for f in json.loads(path.read_text(encoding="utf-8"))["files"] if f["id"] == "stmt_06_two_column")
    assert _rows(sample["fake_ocr"]) == [(i["amount_paise"], i["direction"], i["date"]) for i in sample["expected_items"]]


def test_damaged_pages_never_give_a_wrong_row() -> None:
    rng = random.Random(1226)
    names = ["Cafe", "Metro", "7 Eleven", "Shop no 12", "Books", "Fuel 24", "Credit card bill", "Upi/635412009182/Mart"]
    read = clean = 0
    for page in range(4_000):
        truth, cells = [], []
        for n in range(rng.randint(2, 8)):
            paise, day = rng.randint(100, 9_999_999), f"2026-12-{n + 1:02d}"
            side = rng.choice(["debit", "credit"])
            truth.append((paise, side, day))
            cells.append([f"{n + 1:02d}/12/2026", rng.choice(names), "Dr" if side == "debit" else "Cr", f"{paise / 100:,.2f}"])
        damaged = page % 4 != 0
        if damaged:  # One cell is lost, or its row is.
            row = rng.randrange(len(cells))
            if rng.random() < 0.8:
                cells[row][rng.randrange(4)] = ""
            else:
                cells[row] = ["", "", "", ""]
        layout = page // 4 % 4
        join = " | " if rng.random() < 0.5 else " "
        lines = [join.join(c for c in row if c) for row in cells]
        if layout == 1:  # Straight across.
            half = (len(lines) + 1) // 2
            lines = [join.join(p for p in (lines[i], lines[i + half] if i + half < len(lines) else "") if p) for i in range(half)]
        elif layout == 2:  # Every cell on its own line.
            lines = [c for row in cells for c in row if c]
        elif layout == 3:  # All of one kind of cell, then the next.
            lines = [row[k] for k in range(4) for row in cells if row[k]]
        got = _rows("\n".join([HEAD, *lines]))
        assert not Counter(got) - Counter(truth), lines
        read += len(got)
        if not damaged and layout != 3:
            assert Counter(got) == Counter(truth), lines
            clean += len(got)
    assert read > clean > 3_000
