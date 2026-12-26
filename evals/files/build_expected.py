"""Builds evals/files/expected.json aligned 1:1 with the generated fixtures."""
from __future__ import annotations

import json
from pathlib import Path

from generate_fixtures import LOCKED_PDF_PASSWORD, _fmt_rs, _statement_rows
from datetime import date

BASE_DIR = Path(__file__).resolve().parent


def _statement_fake_ocr(rows: list[dict[str, object]]) -> str:
    lines = ["Date Description Debit Credit Balance", "2026-12-01 Opening Balance 25000.00"]
    for row in rows:
        amt = _fmt_rs(int(row["amount_paise"]))
        bal = _fmt_rs(int(row["balance_paise"]))
        if row["direction"] == "debit":
            lines.append(f"{row['date']} {row['desc']} Dr {amt} {bal}")
        else:
            lines.append(f"{row['date']} {row['desc']} Cr {amt} {bal}")
    return "\n".join(lines)


def _two_col_fake_ocr(rows: list[dict[str, object]]) -> str:
    lines = ["Date Description Dr/Cr Amount"]
    for row in rows:
        tag = "Dr" if row["direction"] == "debit" else "Cr"
        amt = _fmt_rs(int(row["amount_paise"]))
        lines.append(f"{row['date']} {row['desc']} {tag} {amt}")
    return "\n".join(lines)


def build() -> dict[str, object]:
    receipts = [
        {
            "id": "rcpt_01_clear_grocery",
            "path": "receipts/01_clear_grocery.png",
            "endpoint": "/captures/image",
            "kind": "receipt",
            "mime_type": "image/png",
            "pages": 1,
            "locked": False,
            "tag": "clear",
            "expected_http": 202,
            "expected_items": [{"amount_paise": 44625, "date": "2026-12-20", "direction": "debit"}],
            "fake_ocr": (
                "NIMBUS MART (INVENTED)\n"
                "Date: 2026-12-20\n"
                "Whole Wheat Flour Rs 180.00\n"
                "Cooking Oil 1L Rs 160.00\n"
                "Green Peas 500g Rs 85.00\n"
                "Subtotal Rs 425.00\n"
                "GST 5% Rs 21.25\n"
                "Grand Total Rs 446.25\n"
                "Paid via UPI Ref 635412009182"
            ),
        },
        {
            "id": "rcpt_02_clear_pharmacy",
            "path": "receipts/02_clear_pharmacy.png",
            "endpoint": "/captures/image",
            "kind": "receipt",
            "mime_type": "image/png",
            "pages": 1,
            "locked": False,
            "tag": "clear",
            "expected_http": 202,
            "expected_items": [{"amount_paise": 28000, "date": "2026-12-21", "direction": "debit"}],
            "fake_ocr": (
                "ASTRA MEDICOS (INVENTED)\n"
                "Date: 2026-12-21\n"
                "Subtotal Rs 250.00\n"
                "GST 12% Rs 30.00\n"
                "Grand Total Rs 280.00\n"
                "Payment Mode: UPI"
            ),
        },
        {
            "id": "rcpt_03_clear_cafe_gst",
            "path": "receipts/03_clear_cafe_gst.png",
            "endpoint": "/captures/image",
            "kind": "receipt",
            "mime_type": "image/png",
            "pages": 1,
            "locked": False,
            "tag": "clear",
            "expected_http": 202,
            "expected_items": [{"amount_paise": 33600, "date": "2026-12-22", "direction": "debit"}],
            "fake_ocr": (
                "COPPER KETTLE CAFE (INVENTED)\n"
                "Date: 2026-12-22\n"
                "Subtotal Rs 320.00\n"
                "CGST 2.5% Rs 8.00\n"
                "SGST 2.5% Rs 8.00\n"
                "Grand Total Rs 336.00"
            ),
        },
        {
            "id": "rcpt_04_blurred_diner",
            "path": "receipts/04_blurred_diner.png",
            "endpoint": "/captures/image",
            "kind": "receipt",
            "mime_type": "image/png",
            "pages": 1,
            "locked": False,
            "tag": "blurred",
            "score_mode": "review_or_exact",
            "expected_http": 202,
            "expected_items": [{"amount_paise": 31500, "date": "2026-12-18", "direction": "debit"}],
            "fake_ocr": (
                "ORBIT TIFFIN HOUSE (INVENTED)\n"
                "Date: 2026-12-18\n"
                "Subtotal Rs 300.00\n"
                "GST 5% Rs 15.00\n"
                "Grand Total Rs 315.00"
            ),
        },
        {
            "id": "rcpt_05_tilted_electronics",
            "path": "receipts/05_tilted_electronics.png",
            "endpoint": "/captures/image",
            "kind": "receipt",
            "mime_type": "image/png",
            "pages": 1,
            "locked": False,
            "tag": "tilted",
            "expected_http": 202,
            "expected_items": [{"amount_paise": 70800, "date": "2026-12-19", "direction": "debit"}],
            "fake_ocr": (
                "PIXEL SPARES (INVENTED)\n"
                "Date: 2026-12-19\n"
                "Subtotal Rs 600.00\n"
                "GST 18% Rs 108.00\n"
                "Grand Total Rs 708.00"
            ),
        },
        {
            "id": "rcpt_06_hindi_kirana",
            "path": "receipts/06_hindi_kirana.png",
            "endpoint": "/captures/image",
            "kind": "receipt",
            "mime_type": "image/png",
            "pages": 1,
            "locked": False,
            "tag": "hindi",
            "expected_http": 202,
            "expected_items": [{"amount_paise": 35000, "date": "2026-12-23", "direction": "debit"}],
            "fake_ocr": (
                "काल्पनिक किराना स्टोर\n"
                "तारीख: 2026-12-23\n"
                "चावल 2 किलो ₹120.00\n"
                "दाल 1 किलो ₹145.00\n"
                "चाय पत्ती ₹85.00\n"
                "Total ₹350.00\n"
                "भुगतान: UPI"
            ),
        },
        {
            "id": "rcpt_07_long_supermarket",
            "path": "receipts/07_long_supermarket.png",
            "endpoint": "/captures/image",
            "kind": "receipt",
            "mime_type": "image/png",
            "pages": 1,
            "locked": False,
            "tag": "long",
            "expected_http": 202,
            "expected_items": [{"amount_paise": 175350, "date": "2026-12-24", "direction": "debit"}],
            "fake_ocr": (
                "MEADOW BAZAAR (INVENTED)\n"
                "Date: 2026-12-24\n"
                "Subtotal Rs 1670.00\n"
                "GST 5% Rs 83.50\n"
                "Grand Total Rs 1753.50\n"
                "Paid via UPI"
            ),
        },
        {
            "id": "rcpt_08_not_a_receipt_landscape",
            "path": "receipts/08_not_a_receipt_landscape.png",
            "endpoint": "/captures/image",
            "kind": "receipt",
            "mime_type": "image/png",
            "pages": 1,
            "locked": False,
            "tag": "not_a_receipt",
            "expected_http": 202,
            "expected_items": [],
            "fake_ocr": "",
        },
        {
            "id": "rcpt_09_not_a_receipt_note",
            "path": "receipts/09_not_a_receipt_note.png",
            "endpoint": "/captures/image",
            "kind": "receipt",
            "mime_type": "image/png",
            "pages": 1,
            "locked": False,
            "tag": "not_a_receipt",
            "expected_http": 202,
            "expected_items": [],
            "fake_ocr": (
                "WEEKEND CHECKLIST\n"
                "Clean balcony planters\n"
                "Return library novel\n"
                "Call cousin on Sunday"
            ),
        },
        {
            "id": "rcpt_10_tax_mismatch",
            "path": "receipts/10_tax_mismatch.png",
            "endpoint": "/captures/image",
            "kind": "receipt",
            "mime_type": "image/png",
            "pages": 1,
            "locked": False,
            "tag": "tax_mismatch",
            "score_mode": "review_or_exact",
            "must_be_review": True,
            "expected_http": 202,
            "expected_items": [{"amount_paise": 39000, "date": "2026-12-22", "direction": "debit"}],
            "fake_ocr": (
                "COMET BOOKS (INVENTED)\n"
                "Date: 2026-12-22\n"
                "Subtotal Rs 300.00\n"
                "GST 10% Rs 30.00\n"
                "Grand Total Rs 390.00"
            ),
        },
    ]

    stmt_specs = [
        ("stmt_01_one_page", "statements/01_one_page.pdf", 1, 6, 101, False, "one_page"),
        ("stmt_02_three_pages", "statements/02_three_pages.pdf", 3, 8, 202, False, "three_pages"),
        ("stmt_03_eight_pages", "statements/03_eight_pages.pdf", 8, 10, 303, False, "eight_pages"),
        ("stmt_04_nine_pages", "statements/04_nine_pages.pdf", 9, 10, 404, False, "nine_pages"),
    ]
    statements: list[dict[str, object]] = []
    for fid, rel, pages, rpp, seed, locked, tag in stmt_specs:
        rows = _statement_rows(pages * rpp, seed=seed, start_day=date(2026, 12, 1))
        # At Rs 20 daily cap, api/fair-limits 8b6c4db enforces 1/5 per network = 400p = 8 pages max.
        # So stmt_04 (9 pages = 450p) is expected to return HTTP 422 without calling Document AI.
        expected_http = 422 if fid == "stmt_04_nine_pages" else 202
        expected_items = (
            []
            if expected_http == 422
            else [
                {"amount_paise": int(r["amount_paise"]), "date": str(r["date"]), "direction": str(r["direction"])}
                for r in rows
            ]
        )
        statements.append({
            "id": fid,
            "path": rel,
            "endpoint": "/captures/statement",
            "kind": "statement",
            "mime_type": "application/pdf",
            "pages": pages,
            "locked": locked,
            "tag": tag,
            "expected_http": expected_http,
            "expected_items": expected_items,
            "fake_ocr": _statement_fake_ocr(rows),
        })

    # Locked PDF: must be rejected before Document AI call (0 pages billed)
    statements.append({
        "id": "stmt_05_locked",
        "path": "statements/05_locked.pdf",
        "endpoint": "/captures/statement",
        "kind": "statement",
        "mime_type": "application/pdf",
        "pages": 1,
        "locked": True,
        "password_hint_never_sent": LOCKED_PDF_PASSWORD,
        "tag": "locked",
        "expected_http": 422,
        "expected_items": [],
        "fake_ocr": "",
    })

    # Two-column statement PDF: list all 12 true dated entries in expected.json.
    # Scored with review_or_exact: every entry shown must be right or marked for review;
    # missing rows are reported openly, never hidden.
    two_col_rows = _statement_rows(12, seed=606, start_day=date(2026, 12, 10))
    statements.append({
        "id": "stmt_06_two_column",
        "path": "statements/06_two_column.pdf",
        "endpoint": "/captures/statement",
        "kind": "statement",
        "mime_type": "application/pdf",
        "pages": 1,
        "locked": False,
        "tag": "two_column",
        "score_mode": "review_or_exact",
        "expected_http": 202,
        "expected_items": [
            {"amount_paise": int(r["amount_paise"]), "date": str(r["date"]), "direction": str(r["direction"])}
            for r in two_col_rows
        ],
        "fake_ocr": _two_col_fake_ocr(two_col_rows),
    })

    return {
        "note": "Invented fixtures only. Zero real people, shops, accounts, or bank logos.",
        "cost_model": {
            "source": "api/documents.py:DOC_ESTIMATED_COST_PAISE_PER_PAGE",
            "paise_per_page": 50,
            "billable_pages": sum(int(x["pages"]) for x in receipts)
            + sum(int(x["pages"]) for x in statements if not x["locked"]),
        },
        "files": receipts + statements,
    }


def main() -> None:
    data = build()
    out = BASE_DIR / "expected.json"
    out.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {out} ({len(data['files'])} files, billable_pages={data['cost_model']['billable_pages']})")


if __name__ == "__main__":
    main()
