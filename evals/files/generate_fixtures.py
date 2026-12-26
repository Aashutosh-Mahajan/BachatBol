"""Deterministic generator for invented BachatBol receipt and statement fixtures.

Creates strictly fictional test files under `evals/files/receipts/` (10 PNGs) and
`evals/files/statements/` (6 PDFs). No real people, shops, accounts, or bank logos.
"""
from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path
import random

from PIL import Image, ImageDraw, ImageFilter, ImageFont
from pypdf import PdfReader, PdfWriter
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

BASE_DIR = Path(__file__).resolve().parent
RECEIPTS_DIR = BASE_DIR / "receipts"
STATEMENTS_DIR = BASE_DIR / "statements"

LOCKED_PDF_PASSWORD = "invented-test-pass"


def _load_font(size: int, *, bold: bool = False, hindi: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates: list[str] = []
    if hindi:
        candidates = [
            r"C:\Windows\Fonts\mangalb.ttf" if bold else r"C:\Windows\Fonts\mangal.ttf",
            r"C:\Windows\Fonts\Nirmala.ttc",
            "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Regular.ttf",
            "/usr/share/fonts/truetype/lohit-devanagari/Lohit-Devanagari.ttf",
        ]
    else:
        candidates = [
            r"C:\Windows\Fonts\consolab.ttf" if bold else r"C:\Windows\Fonts\consola.ttf",
            r"C:\Windows\Fonts\courbd.ttf" if bold else r"C:\Windows\Fonts\cour.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf"
            if bold
            else "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
        ]
    for path in candidates:
        if Path(path).exists():
            try:
                return ImageFont.truetype(path, size=size)
            except OSError:
                continue
    return ImageFont.load_default()


def _render_receipt(
    lines: list[tuple[str, bool]],
    *,
    width: int = 540,
    line_height: int = 28,
    font_size: int = 20,
    hindi: bool = False,
    blur_radius: float = 0.0,
    rotate_deg: float = 0.0,
) -> Image.Image:
    pad_x = 28
    pad_y = 30
    height = pad_y * 2 + line_height * len(lines) + 20
    img = Image.new("RGB", (width, height), (252, 250, 244))
    draw = ImageDraw.Draw(img)

    # Subtle paper border
    draw.rectangle((8, 8, width - 9, height - 9), outline=(210, 206, 196), width=2)

    regular = _load_font(font_size, bold=False, hindi=hindi)
    bold_font = _load_font(font_size, bold=True, hindi=hindi)

    y = pad_y
    for text, is_bold in lines:
        draw.text((pad_x, y), text, fill=(28, 28, 30), font=bold_font if is_bold else regular)
        y += line_height

    if blur_radius > 0:
        img = img.filter(ImageFilter.GaussianBlur(radius=blur_radius))
    if rotate_deg != 0:
        img = img.rotate(rotate_deg, expand=True, fillcolor=(235, 233, 228))
    return img


def generate_receipts() -> list[Path]:
    RECEIPTS_DIR.mkdir(parents=True, exist_ok=True)
    created: list[Path] = []

    # 1. Clear grocery receipt
    p = RECEIPTS_DIR / "01_clear_grocery.png"
    _render_receipt([
        ("NIMBUS MART (INVENTED)", True),
        ("Plot 14, Sample Nagar, Pune", False),
        ("Date: 2026-12-20  Time: 10:15", False),
        ("Bill No: NM-1001", False),
        ("--------------------------------", False),
        ("Whole Wheat Flour       Rs 180.00", False),
        ("Cooking Oil 1L          Rs 160.00", False),
        ("Green Peas 500g         Rs  85.00", False),
        ("--------------------------------", False),
        ("Subtotal                Rs 425.00", False),
        ("GST 5%                  Rs  21.25", False),
        ("Grand Total             Rs 446.25", True),
        ("Paid via UPI Ref 635412009182", False),
    ]).save(p, format="PNG", optimize=True)
    created.append(p)

    # 2. Clear pharmacy receipt
    p = RECEIPTS_DIR / "02_clear_pharmacy.png"
    _render_receipt([
        ("ASTRA MEDICOS (INVENTED)", True),
        ("Sector 9, Demo Town, Nashik", False),
        ("Date: 2026-12-21  Time: 18:40", False),
        ("Inv: AM-2044", False),
        ("--------------------------------", False),
        ("Bandage Pack            Rs  75.00", False),
        ("Electrolyte Sachet x4   Rs  80.00", False),
        ("Antiseptic Lotion       Rs  95.00", False),
        ("--------------------------------", False),
        ("Subtotal                Rs 250.00", False),
        ("GST 12%                 Rs  30.00", False),
        ("Grand Total             Rs 280.00", True),
        ("Payment Mode: UPI", False),
    ]).save(p, format="PNG", optimize=True)
    created.append(p)

    # 3. Clear cafe GST receipt
    p = RECEIPTS_DIR / "03_clear_cafe_gst.png"
    _render_receipt([
        ("COPPER KETTLE CAFE (INVENTED)", True),
        ("Lane 3, Fiction Park, Jaipur", False),
        ("Date: 2026-12-22  Time: 16:05", False),
        ("--------------------------------", False),
        ("Filter Coffee x2        Rs 180.00", False),
        ("Veg Toast Sandwich      Rs 140.00", False),
        ("--------------------------------", False),
        ("Subtotal                Rs 320.00", False),
        ("CGST 2.5%               Rs   8.00", False),
        ("SGST 2.5%               Rs   8.00", False),
        ("Total                   Rs 336.00", True),
        ("Thank you for visiting!", False),
    ]).save(p, format="PNG", optimize=True)
    created.append(p)

    # 4. Blurred diner receipt
    p = RECEIPTS_DIR / "04_blurred_diner.png"
    _render_receipt(
        [
            ("ORBIT TIFFIN HOUSE (INVENTED)", True),
            ("Date: 2026-12-18  Time: 20:10", False),
            ("--------------------------------", False),
            ("Masala Dosa x2          Rs 240.00", False),
            ("Lemon Soda              Rs  60.00", False),
            ("--------------------------------", False),
            ("Subtotal                Rs 300.00", False),
            ("GST 5%                  Rs  15.00", False),
            ("Grand Total             Rs 315.00", True),
        ],
        blur_radius=2.2,
    ).save(p, format="PNG", optimize=True)
    created.append(p)

    # 5. Tilted electronics receipt
    p = RECEIPTS_DIR / "05_tilted_electronics.png"
    _render_receipt(
        [
            ("PIXEL SPARES (INVENTED)", True),
            ("Shop 4, Example Arcade, Surat", False),
            ("Date: 2026-12-19  Time: 14:25", False),
            ("--------------------------------", False),
            ("USB-C Cable 2m          Rs 400.00", False),
            ("Phone Case              Rs 200.00", False),
            ("--------------------------------", False),
            ("Subtotal                Rs 600.00", False),
            ("GST 18%                 Rs 108.00", False),
            ("Grand Total             Rs 708.00", True),
        ],
        rotate_deg=7.5,
    ).save(p, format="PNG", optimize=True)
    created.append(p)

    # 6. Hindi kirana receipt
    p = RECEIPTS_DIR / "06_hindi_kirana.png"
    _render_receipt(
        [
            ("काल्पनिक किराना स्टोर", True),
            ("तारीख: 2026-12-23", False),
            ("----------------------------", False),
            ("चावल 2 किलो         ₹120.00", False),
            ("दाल 1 किलो          ₹145.00", False),
            ("चाय पत्ती           ₹ 85.00", False),
            ("----------------------------", False),
            ("कुल योग             ₹350.00", True),
            ("भुगतान: UPI", False),
        ],
        width=560,
        line_height=34,
        font_size=22,
        hindi=True,
    ).save(p, format="PNG", optimize=True)
    created.append(p)

    # 7. Long supermarket receipt (18 items)
    p = RECEIPTS_DIR / "07_long_supermarket.png"
    long_lines: list[tuple[str, bool]] = [
        ("MEADOW BAZAAR (INVENTED)", True),
        ("Block B, Mock Ring Rd, Indore", False),
        ("Date: 2026-12-24  Time: 19:30", False),
        ("Bill: MB-8890", False),
        ("--------------------------------", False),
    ]
    items = [
        ("Rice 5kg", 310),
        ("Toor Dal 1kg", 155),
        ("Sugar 1kg", 48),
        ("Salt 1kg", 26),
        ("Milk 2L", 120),
        ("Curd 500g", 42),
        ("Bread Loaf", 45),
        ("Eggs 12pc", 84),
        ("Apples 1kg", 140),
        ("Bananas 1doz", 55),
        ("Tomatoes 1kg", 38),
        ("Onions 2kg", 70),
        ("Potatoes 2kg", 62),
        ("Dish Soap", 95),
        ("Detergent 1kg", 130),
        ("Toothpaste", 78),
        ("Tea 250g", 112),
        ("Biscuits x2", 60),
    ]
    subtotal = 0
    for name, price in items:
        subtotal += price
        long_lines.append((f"{name:<20} Rs {price:>6.2f}", False))
    tax = round(subtotal * 0.05, 2)
    grand = round(subtotal + tax, 2)
    long_lines.extend([
        ("--------------------------------", False),
        (f"Subtotal             Rs {subtotal:>7.2f}", False),
        (f"GST 5%               Rs {tax:>7.2f}", False),
        (f"Grand Total          Rs {grand:>7.2f}", True),
        ("Paid via UPI", False),
    ])
    _render_receipt(long_lines, line_height=24, font_size=17).save(p, format="PNG", optimize=True)
    created.append(p)

    # 8. Not a receipt: simple abstract landscape graphic
    p = RECEIPTS_DIR / "08_not_a_receipt_landscape.png"
    img = Image.new("RGB", (540, 360), (135, 196, 238))
    d = ImageDraw.Draw(img)
    d.ellipse((390, 40, 480, 130), fill=(255, 224, 110))
    d.polygon([(0, 290), (150, 160), (310, 290)], fill=(76, 130, 82))
    d.polygon([(200, 290), (380, 140), (540, 290)], fill=(58, 108, 66))
    d.rectangle((0, 290, 540, 360), fill=(104, 162, 88))
    img.save(p, format="PNG", optimize=True)
    created.append(p)

    # 9. Not a receipt: study/todo memo
    p = RECEIPTS_DIR / "09_not_a_receipt_note.png"
    _render_receipt([
        ("WEEKEND CHECKLIST", True),
        ("--------------------------------", False),
        ("1. Clean balcony planters", False),
        ("2. Return library novel", False),
        ("3. Call cousin on Sunday", False),
        ("4. Charge laptop before trip", False),
        ("5. Pack raincoat and torch", False),
    ]).save(p, format="PNG", optimize=True)
    created.append(p)

    # 10. Receipt with subtotal + tax != grand total (tests mismatch review)
    p = RECEIPTS_DIR / "10_tax_mismatch.png"
    _render_receipt([
        ("COMET BOOKS (INVENTED)", True),
        ("Date: 2026-12-22  Time: 12:00", False),
        ("--------------------------------", False),
        ("Notebook Pack           Rs 200.00", False),
        ("Pen Set                 Rs 100.00", False),
        ("--------------------------------", False),
        ("Subtotal                Rs 300.00", False),
        ("GST 10%                 Rs  30.00", False),
        ("Grand Total             Rs 390.00", True),
        ("Note: mismatch for review test", False),
    ]).save(p, format="PNG", optimize=True)
    created.append(p)

    return created


def _statement_rows(count: int, seed: int, start_day: date) -> list[dict[str, object]]:
    rng = random.Random(seed)
    merchants = [
        ("Kestrel Mart", "debit", 18000, 95000),
        ("Helios Bakery", "debit", 6000, 32000),
        ("Metro Transit Card", "debit", 10000, 50000),
        ("Cloudleaf Books", "debit", 19900, 75000),
        ("Riverbend Cafe", "debit", 9000, 42000),
        ("Sample Utility Co", "debit", 45000, 180000),
        ("Demo Payroll Ltd", "credit", 500000, 1500000),
        ("Pinecrest Refund", "credit", 12000, 45000),
    ]
    rows: list[dict[str, object]] = []
    balance = 2500000  # Rs 25,000.00
    for i in range(count):
        ev = start_day + timedelta(days=i // 3)
        name, direction, lo, hi = merchants[i % len(merchants)]
        amt = (rng.randint(lo, hi) // 100) * 100
        if i == 0:
            direction = "debit"
            amt = 45000
        if direction == "debit":
            balance -= amt
        else:
            balance += amt
        rows.append({
            "date": ev.isoformat(),
            "desc": f"UPI/{630000000000 + seed * 1000 + i}/{name}",
            "direction": direction,
            "amount_paise": amt,
            "balance_paise": balance,
        })
    return rows


def _fmt_rs(paise: int) -> str:
    sign = "-" if paise < 0 else ""
    p = abs(paise)
    return f"{sign}{p // 100:.0f}.{p % 100:02d}"


def _write_standard_statement_pdf(path: Path, title: str, pages: int, rows_per_page: int, seed: int) -> list[dict[str, object]]:
    total_rows = pages * rows_per_page
    all_rows = _statement_rows(total_rows, seed=seed, start_day=date(2026, 12, 1))
    c = canvas.Canvas(str(path), pagesize=A4)
    w, h = A4

    for pg in range(pages):
        c.setFont("Helvetica-Bold", 12)
        c.drawString(40, h - 42, f"FICTIONAL COOPERATIVE BANK - {title}")
        c.setFont("Helvetica", 9)
        c.drawString(40, h - 56, f"Account: XXXX-0000 (INVENTED TEST DATA)   Page {pg + 1} of {pages}")
        c.line(40, h - 64, w - 40, h - 64)

        y = h - 82
        c.setFont("Helvetica-Bold", 9)
        c.drawString(40, y, "Date")
        c.drawString(110, y, "Description")
        c.drawRightString(390, y, "Debit")
        c.drawRightString(470, y, "Credit")
        c.drawRightString(555, y, "Balance")
        y -= 8
        c.line(40, y, w - 40, y)
        y -= 16

        if pg == 0:
            c.setFont("Helvetica", 9)
            c.drawString(40, y, "2026-12-01")
            c.drawString(110, y, "Opening Balance")
            c.drawRightString(555, y, "25000.00")
            y -= 18

        c.setFont("Helvetica", 9)
        chunk = all_rows[pg * rows_per_page : (pg + 1) * rows_per_page]
        for row in chunk:
            c.drawString(40, y, str(row["date"]))
            c.drawString(110, y, str(row["desc"]))
            amt_str = _fmt_rs(int(row["amount_paise"]))
            if row["direction"] == "debit":
                c.drawRightString(390, y, amt_str)
            else:
                c.drawRightString(470, y, amt_str)
            c.drawRightString(555, y, _fmt_rs(int(row["balance_paise"])))
            y -= 18

        c.setFont("Helvetica", 8)
        c.drawString(40, 32, f"End of Page {pg + 1} - Invented fixture for BachatBol Task 56")
        c.showPage()

    c.save()
    return all_rows


def _write_two_column_statement_pdf(path: Path) -> list[dict[str, object]]:
    rows = _statement_rows(12, seed=606, start_day=date(2026, 12, 10))
    c = canvas.Canvas(str(path), pagesize=A4)
    w, h = A4

    c.setFont("Helvetica-Bold", 12)
    c.drawString(36, h - 40, "FICTIONAL BANK - TWO-COLUMN STATEMENT")
    c.setFont("Helvetica", 8)
    c.drawString(36, h - 54, "Account: XXXX-9999 (INVENTED TEST DATA)   Page 1 of 1")
    c.line(36, h - 62, w - 36, h - 62)

    mid = w / 2
    c.line(mid, h - 70, mid, 60)

    for col_idx, col_rows in enumerate([rows[:6], rows[6:]]):
        x0 = 36 if col_idx == 0 else mid + 12
        y = h - 84
        c.setFont("Helvetica-Bold", 8)
        c.drawString(x0, y, "Date        Description              Dr/Cr     Amt")
        y -= 14
        c.setFont("Helvetica", 7.5)
        for row in col_rows:
            tag = "Dr" if row["direction"] == "debit" else "Cr"
            short_desc = str(row["desc"]).split("/")[-1][:18]
            amt_str = _fmt_rs(int(row["amount_paise"]))
            c.drawString(x0, y, f"{row['date']}  {short_desc:<18} {tag:>2}  {amt_str:>8}")
            y -= 20

    c.setFont("Helvetica", 8)
    c.drawString(36, 32, "Invented two-column fixture for BachatBol Task 56")
    c.showPage()
    c.save()
    return rows


def generate_statements() -> list[tuple[Path, int, bool]]:
    STATEMENTS_DIR.mkdir(parents=True, exist_ok=True)
    info: list[tuple[Path, int, bool]] = []

    specs = [
        ("01_one_page.pdf", "1-Page Statement", 1, 6, 101),
        ("02_three_pages.pdf", "3-Page Statement", 3, 8, 202),
        ("03_eight_pages.pdf", "8-Page Statement", 8, 10, 303),
        ("04_nine_pages.pdf", "9-Page Statement", 9, 10, 404),
    ]
    for fname, title, pages, rpp, seed in specs:
        p = STATEMENTS_DIR / fname
        _write_standard_statement_pdf(p, title, pages, rpp, seed)
        info.append((p, pages, False))

    # 5. Locked PDF (encrypted with pypdf)
    tmp_unlocked = STATEMENTS_DIR / "_tmp_unlocked.pdf"
    locked_path = STATEMENTS_DIR / "05_locked.pdf"
    _write_standard_statement_pdf(tmp_unlocked, "Locked Statement", 1, 4, 505)
    reader = PdfReader(str(tmp_unlocked))
    writer = PdfWriter()
    for page in reader.pages:
        writer.add_page(page)
    writer.encrypt(LOCKED_PDF_PASSWORD)
    with locked_path.open("wb") as fh:
        writer.write(fh)
    tmp_unlocked.unlink(missing_ok=True)
    info.append((locked_path, 1, True))

    # 6. Two-column statement PDF
    two_col = STATEMENTS_DIR / "06_two_column.pdf"
    _write_two_column_statement_pdf(two_col)
    info.append((two_col, 1, False))

    return info


def main() -> None:
    receipts = generate_receipts()
    statements = generate_statements()

    total_bytes = sum(p.stat().st_size for p in receipts) + sum(p.stat().st_size for p, _, _ in statements)
    print(f"Generated {len(receipts)} receipts and {len(statements)} statements ({total_bytes / 1024:.1f} KB total)")
    for p in receipts:
        print(f"  receipt   {p.name:34s} {p.stat().st_size / 1024:6.1f} KB")
    for p, pages, locked in statements:
        tag = " (LOCKED)" if locked else ""
        print(f"  statement {p.name:34s} {p.stat().st_size / 1024:6.1f} KB  {pages}p{tag}")


if __name__ == "__main__":
    main()
