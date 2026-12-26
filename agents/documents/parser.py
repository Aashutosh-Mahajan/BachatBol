"""Proof-based plain-Python parsers for receipts, UPI screenshots, and bank statements.

Zero LLM money math: all amounts are parsed into integer paise.
Design rule: return `status="ok"` ONLY when the amount (and direction) is backed
by arithmetic proof or unambiguous explicit evidence. Otherwise return `review`
or `rejected` with no guessed amount.
"""
from __future__ import annotations

from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
import re
from typing import Any, Optional
import unicodedata

from services.same_payment import (
    NEAR_DAYS,
    refs_rule_out,
    shops_fit,
    types_differ,
    types_rule_out,
    words,
)

from .models import DocumentDraft, DocumentParseResult

MAX_PAISE = 2**53 - 1
_IST = timezone(timedelta(hours=5, minutes=30))

_MONTHS: dict[str, int] = {
    "jan": 1, "january": 1,
    "feb": 2, "february": 2,
    "mar": 3, "march": 3,
    "apr": 4, "april": 4,
    "may": 5,
    "jun": 6, "june": 6,
    "jul": 7, "july": 7,
    "aug": 8, "august": 8,
    "sep": 9, "sept": 9, "september": 9,
    "oct": 10, "october": 10,
    "nov": 11, "november": 11,
    "dec": 12, "december": 12,
}

# Dates
_DATE_ISO_RE = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
_DATE_DMY_RE = re.compile(r"\b(\d{1,2})[/\-](\d{1,2})[/\-](\d{2,4})\b")
_DATE_MON_DMY_RE = re.compile(
    r"\b(\d{1,2})[\s\-]+(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|"
    r"aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)[\s\-,]+(\d{2,4})\b",
    re.IGNORECASE,
)
_TIME_RE = re.compile(r"\b\d{1,2}:\d{2}(?::\d{2})?(?:\s*[AaPp][Mm])?\b")
_PERCENT_RE = re.compile(r"(?:@\s*)?\b\d+(?:\.\d+)?\s*%")

# References and non-money IDs
_REF_ID_RE = re.compile(
    r"(?:upi\s*ref(?:erence)?(?:\s*no\.?)?|utr|txn\s*id|transaction\s*id|ref(?:\s*no\.?)?)\s*[:#\-]?\s*([A-Za-z0-9]{6,32})",
    re.IGNORECASE,
)
_UPI_SLASH_REF_RE = re.compile(r"\b(?:upi|imps|neft|rtgs)/(?:(?:dr|cr|p2a|p2m|p2p)/)?(\d{6,32})(?:/|\b)", re.IGNORECASE)
_CHQ_AC_ID_RE = re.compile(
    r"\b(?:chq|cheque|check|invoice|inv|order|account|acct?|a/c|shop\s+no\.?|bill\s+no\.?|no\.?)\s*[:#\-]?\s*[A-Za-z0-9]*\d[A-Za-z0-9]*\b",
    re.IGNORECASE,
)
_BARE_LONG_ID_RE = re.compile(r"(?<![₹\d.,])\b\d{9,}\b(?![.,]\d)")

# Money tokens
_FOREIGN_AMOUNT_RE = re.compile(
    r"(?:[\$€£]|\b(?:usd|eur|gbp|dollars?|euros?|pounds?)\s*)\s*\d+(?:,\d{2,3})*(?:\.\d{1,2})?"
    r"|\b\d+(?:,\d{2,3})*(?:\.\d{1,2})?\s*(?:usd|eur|gbp|dollars?|euros?|pounds?)\b",
    re.IGNORECASE,
)
_FOREIGN_SYMBOL_RE = re.compile(r"[\$€£]|\b(?:usd|eur|gbp|dollars?|euros?|pounds?)\b", re.IGNORECASE)
_INR_MARK_AMOUNT_RE = re.compile(
    r"(?:₹|\brs\.?\s*|\binr\s*)\s*(\d{1,3}(?:,\d{2,3})+(?:\.\d{1,2})?|\d+(?:\.\d{1,2})?)",
    re.IGNORECASE,
)
_DECIMAL_AMOUNT_RE = re.compile(
    r"(?<![A-Za-z0-9.])(-?(?:\d{1,3}(?:,\d{2,3})+(?:\.\d{2})|\d+\.\d{2}))(?!\d)"
)
_MULTI_DOT_NUM_RE = re.compile(r"\b\d+\.\d+\.\d+\b")
_GENERIC_AMOUNT_RE = re.compile(
    r"(?:₹|\brs\.?\s*|\binr\s*)?\s*(\d{1,3}(?:,\d{2,3})+(?:\.\d{1,2})?|\d+(?:\.\d{1,2})?)",
    re.IGNORECASE,
)

# Statement Dr/Cr markers
_DR_CR_TOKEN_RE = re.compile(r"\b(dr|cr|debit|credit)\b", re.IGNORECASE)
_CREDIT_CARD_RE = re.compile(r"\bcredit\s+card\b", re.IGNORECASE)
_CREDIT_WORDS_RE = re.compile(r"\b(?:cr|credit|credited|refund|reversal|cashback|received|salary|payroll)\b", re.IGNORECASE)
_DEBIT_WORDS_RE = re.compile(r"\b(?:dr|debit|debited|paid|spent|purchase)\b", re.IGNORECASE)
_STMT_COLUMNS_RE = re.compile(
    r"\b(?:debit|withdrawal)\b.*\b(?:credit|deposit)\b.*\bbalance\b|"
    r"\b(?:credit|deposit)\b.*\b(?:debit|withdrawal)\b.*\bbalance\b",
    re.IGNORECASE,
)
_STMT_CREDIT_FIRST_RE = re.compile(
    r"\b(?:credit|deposit)\b.*\b(?:debit|withdrawal)\b.*\bbalance\b",
    re.IGNORECASE,
)
_OPENING_BAL_RE = re.compile(r"\bopening\s+balance\b", re.IGNORECASE)
_SKIP_STMT_LINE_RE = re.compile(
    r"\b(?:opening\s+balance|closing\s+balance|brought\s+forward|carried\s+forward|"
    r"page\s+\d+(?:\s+of\s+\d+)?|statement\s+summary|date\s+description|"
    r"account\s+\d+\s+statement)\b",
    re.IGNORECASE,
)

# Receipt labels
_RECEIPT_CUE_RE = re.compile(
    r"\b(?:receipt|invoice|bill|tax\s+invoice|total|grand\s+total|subtotal|sub[\s\-]*total|"
    r"gst|cgst|sgst|igst|net\s+amount|net\s+payable|amount\s+paid|paid|order|upi|utr|merchant|thank\s+you)\b|"
    r"(?:रसीद|कुल|बिल)",
    re.IGNORECASE,
)
_RECEIPT_NOISE_LABEL_RE = re.compile(
    r"\b(?:total\s+items?|total\s+qty|total\s+quantity|qty|quantity|item\s+count|"
    r"total\s+savings?|you\s+saved|savings?|balance|cash\s+tendered|tendered)\b",
    re.IGNORECASE,
)
_RECEIPT_REFUND_RE = re.compile(r"\b(?:refund\s+receipt|credit\s+note|refunded)\b", re.IGNORECASE)
_CHANGE_LABEL_RE = re.compile(r"\b(?:change(?:\s+due|\s+returned)?)\b", re.IGNORECASE)
_AMOUNT_PAID_LABEL_RE = re.compile(r"\b(?:amount\s+paid|cash\s+paid|paid\s+amount)\b", re.IGNORECASE)
_NON_COMPLETED_WORDS_RE = re.compile(
    r"\b(?:unpaid|not\s+successful|not\s+paid|failed|declined|reversed|unsuccessful|"
    r"cancelled|canceled|pending|processing|awaiting|not\s+completed|could\s+not\s+be\s+completed|could\s+not\s+credit|"
    r"outstanding|credit\s+note|cash\s+on\s+delivery|scheduled|autopay\s+set\s+up|request(?:ed|ing)?|"
    r"returned|quotation|quote|estimate|proforma|amount\s+due|minimum\s+amount\s+due|"
    r"balance\s+due|part\s+paid|partial|advance\s+paid|loan|offer(?:s)?|claim|congratulations)\b|"
    r"(?:अवैतनिक|बाकी|बकाया|असफल|अनुरोध|वापस|लोन|कर्ज़|कर्ज|ऑफ़र|ऑफर|क्लेम|कोटेशन|लंबित)",
    re.IGNORECASE,
)
_GRAND_TOTAL_LABEL_RE = re.compile(
    r"\b(?:amount\s+charged|grand\s+total|total\s+payable|net\s+total|net\s+payable|net\s+amount|total\s+amount)\b",
    re.IGNORECASE,
)
_GENERIC_TOTAL_LABEL_RE = re.compile(r"(?:\btotal\b|कुल)", re.IGNORECASE)
_SUBTOTAL_LABEL_RE = re.compile(r"\b(?:sub[\s\-]*total|taxable\s+value|item\s+total)\b", re.IGNORECASE)
_DISCOUNT_LABEL_RE = re.compile(r"\b(?:discount|disc\.?|off|coupon)\b", re.IGNORECASE)
_ROUND_OFF_LABEL_RE = re.compile(r"\bround[\s\-]*off\b", re.IGNORECASE)
_TAX_LABEL_RE = re.compile(r"\b(?:cgst|sgst|igst|gst|vat|tax)\b", re.IGNORECASE)

# Screenshot labels
_SCREENSHOT_COMPLETED_RE = re.compile(
    r"\b(?:paid\s+to|sent\s+to|received\s+from|payment\s+successful|upi\s+payment|debited|credited|completed)\b|"
    r"(?:भुगतान\s+सफल|सफलतापूर्वक|भेजे\s+गए|प्राप्त\s+हुए)",
    re.IGNORECASE,
)
_SCREENSHOT_REQUEST_RE = re.compile(
    r"\b(?:payment\s+request|collect\s+request|request\s+from|requesting|decline|pay\s+now)\b",
    re.IGNORECASE,
)
_SCREENSHOT_NOISE_LINE_RE = re.compile(
    r"\b(?:cashback|won\b|reward|scratch|offer|discount|saved|savings?|gst|cgst|sgst|igst|tax|vat|will\s+be\s+refunded)\b",
    re.IGNORECASE,
)
_BALANCE_CLAUSE_RE = re.compile(
    r"\b(?:available|avail\.?|avl\.?|closing|opening|current|remaining|ledger)?\s*bal(?:ance)?\s*[:\-]?\s*"
    r"(?:₹|\brs\.?\s*|\binr\s*)?\s*\d{1,3}(?:,\d{2,3})*(?:\.\d{1,2})?",
    re.IGNORECASE,
)
_FAILED_STATUS_RE = re.compile(r"\b(?:failed|declined|reversed|unsuccessful|cancelled|canceled)\b", re.IGNORECASE)
_PENDING_STATUS_RE = re.compile(r"\b(?:pending|processing|awaiting)\b", re.IGNORECASE)

_CATEGORY_HINTS: list[tuple[str, tuple[str, ...]]] = [
    ("food", ("chai", "coffee", "restaurant", "cafe", "pizza", "burger", "swiggy", "zomato", "food", "bakery", "bistro", "tea")),
    ("groceries", ("grocery", "mart", "dmart", "bigbasket", "blinkit", "zepto", "supermarket", "kirana", "vegetables", "7 eleven")),
    ("travel", ("uber", "ola", "rapido", "metro", "irctc", "petrol", "fuel", "airlines", "auto", "cab")),
    ("bills", ("electricity", "bescom", "airtel", "jio", "vodafone", "broadband", "bill", "recharge", "gas", "credit card")),
    ("health", ("apollo", "pharmacy", "hospital", "clinic", "medplus", "diagnostic", "chemist")),
    ("shopping", ("amazon", "amzn", "flipkart", "myntra", "ajio", "store", "retail", "mall")),
]


def _normalize(text: str) -> str:
    nfc = unicodedata.normalize("NFC", text or "")
    out: list[str] = []
    for ch in nfc:
        if "0" <= ch <= "9":
            out.append(ch)
        else:
            try:
                out.append(str(unicodedata.digit(ch)))
            except ValueError:
                out.append(ch)
    return "".join(out)


def _to_paise(raw: str, *, allow_zero: bool = False, allow_negative: bool = False) -> Optional[int]:
    try:
        val = Decimal(raw.replace(",", ""))
        paise = int((val * 100).quantize(Decimal("1")))
    except (InvalidOperation, OverflowError, ValueError):
        return None
    if (paise < 0 and not allow_negative) or (paise == 0 and not allow_zero) or abs(paise) > MAX_PAISE:
        return None
    return paise


def _extract_ref_id(text: str) -> Optional[str]:
    m = _REF_ID_RE.search(text)
    if m:
        return m.group(1)
    m2 = _UPI_SLASH_REF_RE.search(text)
    if m2:
        return m2.group(1)
    return None


def _strip_metadata(line: str, *, strip_chq_ac: bool = False) -> str:
    """Strip dates, times, percentages, refs, foreign amounts, and long non-money IDs."""
    cleaned = _DATE_ISO_RE.sub(" ", line)
    cleaned = _DATE_MON_DMY_RE.sub(" ", cleaned)
    cleaned = _DATE_DMY_RE.sub(" ", cleaned)
    cleaned = _TIME_RE.sub(" ", cleaned)
    cleaned = _PERCENT_RE.sub(" ", cleaned)
    cleaned = _REF_ID_RE.sub(" ", cleaned)
    cleaned = _UPI_SLASH_REF_RE.sub(" ", cleaned)
    cleaned = _FOREIGN_AMOUNT_RE.sub(" ", cleaned)
    if strip_chq_ac:
        cleaned = _CHQ_AC_ID_RE.sub(" ", cleaned)
    cleaned = _BARE_LONG_ID_RE.sub(" ", cleaned)
    return cleaned


def _parse_date(line: str) -> Optional[str]:
    iso = _DATE_ISO_RE.search(line)
    if iso:
        try:
            return date(int(iso.group(1)), int(iso.group(2)), int(iso.group(3))).isoformat()
        except ValueError:
            pass
    mon = _DATE_MON_DMY_RE.search(line)
    if mon:
        d = int(mon.group(1))
        m = _MONTHS.get(mon.group(2).lower())
        y = int(mon.group(3))
        if y < 100:
            y += 2000
        if m is not None:
            try:
                return date(y, m, d).isoformat()
            except ValueError:
                pass
    dmy = _DATE_DMY_RE.search(line)
    if dmy:
        d, m, y = int(dmy.group(1)), int(dmy.group(2)), int(dmy.group(3))
        if y < 100:
            y += 2000
        try:
            return date(y, m, d).isoformat()
        except ValueError:
            pass
    return None


def _to_ist_date(event_time: Optional[str]) -> Optional[str]:
    """Convert an ISO timestamp (including UTC Z / +00:00) to IST YYYY-MM-DD."""
    if not event_time:
        return None
    raw = str(event_time).strip()
    if len(raw) == 10:
        return raw
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return raw[:10] if len(raw) >= 10 else None
    if dt.tzinfo is not None:
        return dt.astimezone(_IST).date().isoformat()
    return dt.date().isoformat()


def _infer_category(text: str) -> str:
    lower = text.lower()
    for cat, words in _CATEGORY_HINTS:
        if any(w in lower for w in words):
            return cat
    return "other"


def _is_blurry(text: str) -> bool:
    stripped = text.strip()
    if len(stripped) < 12:
        return True
    if stripped.count("\ufffd") / len(stripped) > 0.05:
        return True
    alnum = sum(1 for ch in stripped if ch.isalnum())
    return (alnum / len(stripped)) < 0.35


def _first_merchant_line(lines: list[str]) -> Optional[str]:
    for line in lines[:4]:
        cleaned = line.strip()
        if not cleaned or len(cleaned) > 60:
            continue
        if _RECEIPT_CUE_RE.search(cleaned) and any(k in cleaned.lower() for k in ("invoice", "receipt", "bill", "tax")):
            continue
        if _GENERIC_AMOUNT_RE.search(cleaned) and not any(ch.isalpha() for ch in cleaned):
            continue
        if any(ch.isalpha() for ch in cleaned):
            return cleaned
    return None


def _first_line_amount(line: str, label_re: Optional[re.Pattern[str]] = None) -> Optional[int]:
    """Extract money amount on a receipt line, skipping inline '(incl GST ...)' notes."""
    cleaned = _strip_metadata(line, strip_chq_ac=True)
    cleaned = re.sub(r"\([^)]*(?:gst|tax|vat|cgst|sgst|igst|incl)[^)]*\)", " ", cleaned, flags=re.IGNORECASE)
    zone = cleaned
    if label_re is not None:
        m = label_re.search(cleaned)
        if m:
            zone = cleaned[m.end() :]
    inr = [_to_paise(x.group(1)) for x in _INR_MARK_AMOUNT_RE.finditer(zone)]
    inr_valid = [p for p in inr if p is not None]
    if inr_valid:
        return inr_valid[0]
    dec = [_to_paise(x.group(1)) for x in _DECIMAL_AMOUNT_RE.finditer(zone)]
    dec_valid = [p for p in dec if p is not None]
    if dec_valid:
        return dec_valid[0]
    gen = [_to_paise(x.group(1)) for x in _GENERIC_AMOUNT_RE.finditer(zone)]
    gen_valid = [p for p in gen if p is not None]
    return gen_valid[0] if gen_valid else None


def parse_receipt_text(text: str, *, file_fingerprint: str = "") -> DocumentParseResult:
    """Parse receipt text using label classification + arithmetic proof."""
    normalized = _normalize(text)
    if _is_blurry(normalized):
        return DocumentParseResult(status="rejected", kind="receipt", reason="blurry_or_unreadable", file_fingerprint=file_fingerprint)

    lines = [ln.strip() for ln in normalized.splitlines() if ln.strip()]
    has_cue = bool(_RECEIPT_CUE_RE.search(normalized))

    # Lead rule: non-completed / non-payment words -> review with EMPTY amount.
    if _NON_COMPLETED_WORDS_RE.search(normalized):
        return DocumentParseResult(
            status="review",
            kind="receipt",
            reason="not_completed_payment",
            file_fingerprint=file_fingerprint,
            warnings=["not_completed_payment"],
        )

    # Reject malformed multi-dot OCR numbers like "1.200.00".
    if _MULTI_DOT_NUM_RE.search(normalized):
        return DocumentParseResult(
            status="review",
            kind="receipt",
            reason="malformed_amount",
            file_fingerprint=file_fingerprint,
            warnings=["malformed_amount"],
        )

    # Reject documents whose only amounts are foreign currency.
    if _FOREIGN_SYMBOL_RE.search(normalized) and not _INR_MARK_AMOUNT_RE.search(normalized):
        if not any(_DECIMAL_AMOUNT_RE.search(_strip_metadata(ln)) for ln in lines):
            return DocumentParseResult(status="rejected", kind="receipt", reason="foreign_currency", file_fingerprint=file_fingerprint)

    # Fold label-only lines with the following bare-amount line (e.g. "Grand Total\n436.00").
    folded: list[str] = []
    i = 0
    while i < len(lines):
        cur = lines[i]
        if (
            i + 1 < len(lines)
            and _first_line_amount(cur) is None
            and re.fullmatch(r"(?:₹|\brs\.?\s*|\binr\s*)?\d{1,3}(?:,\d{2,3})*(?:\.\d{1,2})?", lines[i + 1].strip(), re.IGNORECASE)
        ):
            folded.append(f"{cur} {lines[i + 1].strip()}")
            i += 2
        else:
            folded.append(cur)
            i += 1

    subtotal_paise: Optional[int] = None
    tax_paise = 0
    saw_tax = False
    discount_paise = 0
    round_off_paise = 0
    grand_totals: list[tuple[int, str]] = []
    generic_totals: list[tuple[int, str]] = []
    amount_paid_lines: list[tuple[int, str]] = []
    change_paise: Optional[int] = None

    for ln in folded:
        if _RECEIPT_NOISE_LABEL_RE.search(ln):
            continue
        if _CHANGE_LABEL_RE.search(ln):
            val = _first_line_amount(ln, _CHANGE_LABEL_RE)
            if val is not None:
                change_paise = val
            continue
        if _SUBTOTAL_LABEL_RE.search(ln):
            val = _first_line_amount(ln, _SUBTOTAL_LABEL_RE)
            if val is not None:
                subtotal_paise = val
            continue
        if _DISCOUNT_LABEL_RE.search(ln):
            val = _first_line_amount(ln, _DISCOUNT_LABEL_RE)
            if val is not None:
                discount_paise += val
            continue
        if _ROUND_OFF_LABEL_RE.search(ln):
            val = _first_line_amount(ln, _ROUND_OFF_LABEL_RE)
            if val is not None:
                round_off_paise += val
            continue
        if _TAX_LABEL_RE.search(ln) and not _GRAND_TOTAL_LABEL_RE.search(ln):
            val = _first_line_amount(ln, _TAX_LABEL_RE)
            if val is not None:
                tax_paise += val
                saw_tax = True
            continue
        if _AMOUNT_PAID_LABEL_RE.search(ln):
            val = _first_line_amount(ln, _AMOUNT_PAID_LABEL_RE)
            if val is not None:
                amount_paid_lines.append((val, ln))
            continue
        if _GRAND_TOTAL_LABEL_RE.search(ln):
            val = _first_line_amount(ln, _GRAND_TOTAL_LABEL_RE)
            if val is not None:
                grand_totals.append((val, ln))
            continue
        if _GENERIC_TOTAL_LABEL_RE.search(ln):
            val = _first_line_amount(ln, _GENERIC_TOTAL_LABEL_RE)
            if val is not None:
                generic_totals.append((val, ln))

    if not grand_totals and not generic_totals and not amount_paid_lines:
        return DocumentParseResult(
            status="rejected",
            kind="receipt",
            reason="not_a_receipt" if not has_cue else "total_not_found",
            file_fingerprint=file_fingerprint,
        )

    # Prefer explicit grand/net totals; if generic Total - Discount == Amount Paid, pick Amount Paid.
    if grand_totals:
        primary_candidates = grand_totals
    elif generic_totals and discount_paise > 0 and amount_paid_lines and any(
        gt - discount_paise == ap for gt, _ in generic_totals for ap, _ in amount_paid_lines
    ):
        primary_candidates = amount_paid_lines
    else:
        primary_candidates = generic_totals if generic_totals else amount_paid_lines
    # Remove tender line if Grand Total + Change == Amount Paid (already excluded because primary_candidates is grand_totals).
    distinct_vals = {p for p, _ in primary_candidates}
    chosen_paise: Optional[int] = None
    chosen_raw = ""
    proven = False
    warnings: list[str] = []

    if len(distinct_vals) == 1:
        chosen_paise, chosen_raw = primary_candidates[-1]
        if subtotal_paise is not None:
            expected_total = subtotal_paise + tax_paise - discount_paise + round_off_paise
            if expected_total == chosen_paise:
                proven = True
            else:
                # Check if discount was already included in subtotal or tax is inclusive.
                if subtotal_paise + tax_paise == chosen_paise or subtotal_paise + round_off_paise == chosen_paise:
                    proven = True
                else:
                    warnings.append("subtotal_tax_mismatch")
        elif generic_totals and grand_totals and discount_paise > 0:
            # Proof: generic Total - Discount == Net Amount
            if any(gt - discount_paise == chosen_paise for gt, _ in generic_totals):
                proven = True
        elif amount_paid_lines and change_paise is not None:
            if any(ap - change_paise == chosen_paise for ap, _ in amount_paid_lines):
                proven = True
        # Single explicit grand/net/total line with no conflicting arithmetic -> ok
        if not warnings:
            proven = True
    else:
        return DocumentParseResult(
            status="review",
            kind="receipt",
            reason="ambiguous_total",
            file_fingerprint=file_fingerprint,
            warnings=["ambiguous_total"],
        )

    if chosen_paise is None:
        return DocumentParseResult(status="review", kind="receipt", reason="total_not_found", file_fingerprint=file_fingerprint)

    direction = "credit" if _RECEIPT_REFUND_RE.search(normalized) else "debit"
    merchant = _first_merchant_line(lines)
    event_date = _parse_date(normalized)
    ref_id = _extract_ref_id(normalized)
    confidence = 0.94 if (proven and not warnings) else 0.58

    draft = DocumentDraft(
        amount_paise=chosen_paise,
        direction=direction,  # type: ignore[arg-type]
        merchant=merchant,
        category=_infer_category(merchant or normalized),
        ref_id=ref_id,
        event_time=event_date,
        confidence=confidence,
        reason="subtotal_tax_mismatch" if warnings else "receipt_parsed",
        raw_line=chosen_raw[:160],
    )
    return DocumentParseResult(
        status="review",
        kind="receipt",
        reason="subtotal_tax_mismatch" if warnings else "confirm_amount",
        drafts=[draft],
        total_paise=chosen_paise,
        subtotal_paise=subtotal_paise,
        tax_paise=tax_paise if saw_tax else None,
        file_fingerprint=file_fingerprint,
        warnings=warnings or ["confirm_amount"],
    )


def parse_screenshot_text(text: str, *, file_fingerprint: str = "") -> DocumentParseResult:
    """Parse UPI screenshot: ok only with completed cue + single distinct INR amount."""
    normalized = _normalize(text)
    if _is_blurry(normalized):
        return DocumentParseResult(status="rejected", kind="screenshot", reason="blurry_or_unreadable", file_fingerprint=file_fingerprint)

    if _SCREENSHOT_REQUEST_RE.search(normalized) or _NON_COMPLETED_WORDS_RE.search(normalized):
        return DocumentParseResult(
            status="review",
            kind="screenshot",
            reason="not_completed_payment",
            file_fingerprint=file_fingerprint,
            warnings=["not_completed_payment"],
        )

    is_failed = bool(_FAILED_STATUS_RE.search(normalized))
    is_pending = bool(_PENDING_STATUS_RE.search(normalized))
    has_completed = bool(_SCREENSHOT_COMPLETED_RE.search(normalized))
    if not (has_completed or is_failed or is_pending):
        return DocumentParseResult(status="rejected", kind="screenshot", reason="not_a_receipt", file_fingerprint=file_fingerprint)

    candidates: list[tuple[int, str]] = []
    for ln in normalized.splitlines():
        if _SCREENSHOT_NOISE_LINE_RE.search(ln):
            continue
        cleaned_ln = _BALANCE_CLAUSE_RE.sub(" ", _strip_metadata(ln))
        for m in _INR_MARK_AMOUNT_RE.finditer(cleaned_ln):
            p = _to_paise(m.group(1))
            if p is not None:
                candidates.append((p, ln.strip()))
        if not _INR_MARK_AMOUNT_RE.search(cleaned_ln):
            for m in _DECIMAL_AMOUNT_RE.finditer(cleaned_ln):
                p = _to_paise(m.group(1))
                if p is not None:
                    candidates.append((p, ln.strip()))

    distinct = {p for p, _ in candidates}
    if len(distinct) == 0:
        return DocumentParseResult(status="rejected", kind="screenshot", reason="not_a_receipt", file_fingerprint=file_fingerprint)
    if len(distinct) > 1:
        return DocumentParseResult(status="review", kind="screenshot", reason="ambiguous_amount", file_fingerprint=file_fingerprint, warnings=["ambiguous_amount"])

    amt, amt_line = candidates[0]
    ref_id = _extract_ref_id(normalized)
    event_date = _parse_date(normalized)
    merchant_match = re.search(r"(?:paid\s+to|sent\s+to|received\s+from)\s+([^\n₹]+)", normalized, re.IGNORECASE)
    merchant = merchant_match.group(1).strip()[:60] if merchant_match else None

    tx_status = "success"
    doc_status = "ok"
    reason = "screenshot_parsed"
    confidence = 0.90 if ref_id else 0.78
    if is_failed:
        tx_status = "failed"
        doc_status = "review"
        reason = "payment_not_completed"
        confidence = 0.50
    elif is_pending:
        tx_status = "pending"
        doc_status = "review"
        reason = "payment_not_completed"
        confidence = 0.55

    direction = "credit" if re.search(r"\b(?:received\s+from|paid\s+you|credited|refund)\b", normalized, re.IGNORECASE) else "debit"

    draft = DocumentDraft(
        amount_paise=amt,
        direction=direction,  # type: ignore[arg-type]
        merchant=merchant,
        category=_infer_category(merchant or normalized),
        ref_id=ref_id,
        event_time=event_date,
        confidence=confidence,
        reason=reason,
        raw_line=amt_line[:160],
        status=tx_status,  # type: ignore[arg-type]
    )
    return DocumentParseResult(
        status="review",
        kind="screenshot",
        reason=reason if (is_failed or is_pending) else "confirm_amount",
        drafts=[draft],
        total_paise=amt if tx_status == "success" else None,
        file_fingerprint=file_fingerprint,
        warnings=["confirm_amount"] if doc_status == "ok" else [reason],
    )


def _extract_statement_money_tokens(row: str) -> list[tuple[int, int, int, Optional[str]]]:
    """Return list of (paise, start, end, suffix_drcr) for decimal money figures in a row."""
    cleaned = _strip_metadata(row, strip_chq_ac=True)
    tokens: list[tuple[int, int, int, Optional[str]]] = []
    for m in _DECIMAL_AMOUNT_RE.finditer(cleaned):
        p = _to_paise(m.group(1), allow_zero=True, allow_negative=True)
        if p is None:
            continue
        after = cleaned[m.end() :]
        dr_m = re.match(r"^\s*(dr|cr)\b", after, re.IGNORECASE)
        tokens.append((p, m.start(), m.end(), dr_m.group(1).lower() if dr_m else None))
    return tokens


# "Period: 01/11/2026 to 30/11/2026" names the statement's days. It is not a payment.
_PERIOD_LINE_RE = re.compile(
    rf"(?:{_DATE_ISO_RE.pattern}|{_DATE_MON_DMY_RE.pattern}|{_DATE_DMY_RE.pattern})\s*(?:to|till|until|-|–|से)\s*"
    rf"(?:{_DATE_ISO_RE.pattern}|{_DATE_MON_DMY_RE.pattern}|{_DATE_DMY_RE.pattern})",
    re.IGNORECASE,
)
# UPI/DR/<reference>/NAME/BANK/note
_UPI_NAME_RE = re.compile(r"\b(?:upi|imps)/(?:(?:dr|cr|p2a|p2m|p2p)/)?\d{6,32}/([^/|]*[^\W\d_][^/|]*)/", re.IGNORECASE)


def _statement_name(row: str, description: str) -> Optional[str]:
    """The shop or person in a row, without bank codes and reference columns."""
    upi = _UPI_NAME_RE.search(row)
    if upi:
        name = upi.group(1)
    else:
        cells = [c.strip() for c in description.split("|")]
        name = " | ".join(c for c in cells if c and not re.fullmatch(r"(?=.*\d)[A-Za-z0-9]{6,}", c)) or description
    return re.sub(r"\s+", " ", name).strip(" -|/,")[:60] or None


def _row_direction_from_text(row: str) -> Optional[str]:
    without_card = _CREDIT_CARD_RE.sub(" ", row)
    has_cr = bool(_CREDIT_WORDS_RE.search(without_card))
    has_dr = bool(_DEBIT_WORDS_RE.search(without_card))
    if has_cr and not has_dr:
        return "credit"
    if has_dr and not has_cr:
        return "debit"
    return None


# Statements that print a Dr/Cr mark and an amount but no running balance (often two columns to a page).
_DRCR_HEAD = r"(?:dr\s*/\s*cr|cr\s*/\s*dr|debit\s*/\s*credit|credit\s*/\s*debit)"
_AMT_HEAD = r"(?:amount|amt)"
_AMOUNT_ONLY_HEADER_RE = re.compile(
    rf"\bdate\b[^\d]{{0,80}}?(?:\b{_DRCR_HEAD}\b[^\d]{{0,20}}?\b{_AMT_HEAD}\b|\b{_AMT_HEAD}\b[^\d]{{0,20}}?\b{_DRCR_HEAD}\b)",
    re.IGNORECASE,
)
_HEADER_WORDS_LINE_RE = re.compile(
    rf"(?:[\s|.()]*(?:date|description|particulars|details|narration|{_DRCR_HEAD}|{_AMT_HEAD}|inr|rs|₹))+[\s|.()]*",
    re.IGNORECASE,
)
# On these, Dr and Cr do not mean money leaving and entering the user's own account.
_OTHER_ACCOUNT_RE = re.compile(
    r"\b(?:minimum\s+(?:amount|payment)|(?:total|payment)\s+(?:amount\s+)?due|credit\s+limit|card\s+(?:number|no)|loan)\b",
    re.IGNORECASE,
)
_SUMMARY_WORDS_RE = re.compile(r"\b(?:total|sub\s*total|summary|balance|forward|b/f|c/f)\b", re.IGNORECASE)
_MARK = r"(?:dr|cr|debit|credit)"
_GAP = r"[\s|.]*(?:₹|\brs\.?|\binr\b)?[\s|]*"
_MONEY = r"\d{1,3}(?:,\d{2,3})+\.\d{2}|\d+\.\d{2}"
_MARK_THEN_AMOUNT_RE = re.compile(rf"\b({_MARK})\b{_GAP}({_MONEY})(?![\d.,]|\s+[\d.,])", re.IGNORECASE)
_AMOUNT_THEN_MARK_RE = re.compile(rf"(?<![\d.,\-])({_MONEY})[\s|]*({_MARK})\b", re.IGNORECASE)
_ANY_DATE_RE = re.compile("|".join(f"(?:{r.pattern})" for r in (_DATE_ISO_RE, _DATE_MON_DMY_RE, _DATE_DMY_RE)), re.IGNORECASE)
_LOOSE_DATE_RE = re.compile(
    r"^\W*(?:\d{1,4}\s*[/\- ]\s*\d{1,2}\b(?!\.\d)|\d{1,4}\.\d{1,2}\.\d|\d{1,2}[\s\-]*(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec))",
    re.IGNORECASE,
)


def _side_by_side(line: str) -> list[str]:
    """Cut a line at each printed date. One part, or none, means the line holds a single entry."""
    starts = [m.start() for m in _ANY_DATE_RE.finditer(line)]
    if len(starts) < 2 or line[: starts[0]].strip(" |"):
        return [line]
    return [line[a:b].strip(" |") for a, b in zip(starts, [*starts[1:], len(line)])]


def _unfold_columns(lines: list[str]) -> list[str]:
    """Put a page read straight across two columns back in order: all of the left, then all of the right.

    Only when every part has its own amount and balance, so a date plus a value date stays one entry.
    """
    out: list[str] = []
    block: list[list[str]] = []

    def flush() -> None:
        width = max((len(parts) for parts in block), default=0)
        for col in range(width):
            out.extend(parts[col] for parts in block if len(parts) > col)
        block.clear()

    for ln in lines:
        parts = _side_by_side(ln)
        if len(parts) > 1 and all(len(_extract_statement_money_tokens(p)) >= 2 for p in parts):
            block.append(parts)
        elif block and len(parts) == 1 and _ANY_DATE_RE.match(ln) and len(_extract_statement_money_tokens(ln)) >= 2:
            block.append(parts)  # The left column is longer than the right one.
        else:
            flush()
            out.append(ln)
    flush()
    return out


def _marked_amount(row: str) -> Optional[tuple[int, str]]:
    """(paise, direction) only when the row has one date, one Dr/Cr mark and one amount beside it."""
    if len(_ANY_DATE_RE.findall(row)) != 1 or _parse_date(row) is None:
        return None
    if _FOREIGN_SYMBOL_RE.search(row) or _SUMMARY_WORDS_RE.search(row) or _NON_COMPLETED_WORDS_RE.search(row):
        return None
    plain = _CREDIT_CARD_RE.sub(" card ", _ANY_DATE_RE.sub(" ", row))
    marks = _DR_CR_TOKEN_RE.findall(plain)
    if len(marks) != 1 or len(_DECIMAL_AMOUNT_RE.findall(plain)) != 1:
        return None
    m = _MARK_THEN_AMOUNT_RE.search(plain)
    if m:
        raw = m.group(2)
    else:
        m = _AMOUNT_THEN_MARK_RE.search(plain)
        # "1 250.00 Dr" may be 1,250.00 with a lost comma.
        if not m or re.search(r"[\d.,\-]\s*$", plain[: m.start()]):
            return None
        raw = m.group(1)
    paise = _to_paise(raw)
    if paise is None:
        return None
    direction = "debit" if marks[0].lower() in ("dr", "debit") else "credit"
    # Words such as "refund" beside a Dr mark: the side is unclear.
    said = _row_direction_from_text(_DR_CR_TOKEN_RE.sub(" ", plain))
    if said is not None and said != direction:
        return None
    return paise, direction


def _parse_marked_rows(lines: list[str], file_fingerprint: str) -> DocumentParseResult:
    """Read entries that carry their own Dr/Cr mark. Nothing here proves an amount, so all go to Review."""
    rows: list[str] = []
    unclear = 0
    open_row: Optional[str] = None  # A dated line still waiting for its amount.
    totals: dict[str, int] = {}

    def drop_open() -> None:
        nonlocal open_row, unclear
        if open_row is not None:
            unclear += 1
        open_row = None

    for ln in lines:
        label = "opening" if _OPENING_BAL_RE.search(ln) else "closing" if re.search(r"\bclosing\s+balance\b", ln, re.IGNORECASE) else None
        if label:
            drop_open()
            toks = _extract_statement_money_tokens(ln)
            if len(toks) == 1:
                totals[label] = toks[0][0]
            continue
        if _HEADER_WORDS_LINE_RE.fullmatch(ln) or _AMOUNT_ONLY_HEADER_RE.search(ln) or _SKIP_STMT_LINE_RE.search(ln):
            drop_open()
            continue
        dated = _ANY_DATE_RE.search(ln)
        if dated and not ln[: dated.start()].strip(" |"):
            if open_row is not None:
                # Two dated lines in a row with no amount: what follows could belong to either.
                drop_open()
                unclear += 1
                continue
            parts = _side_by_side(ln)
            if len(parts) > 1:
                if all(_DECIMAL_AMOUNT_RE.search(p) for p in parts):
                    rows.extend(parts)
                else:
                    unclear += len(parts)
            elif _DECIMAL_AMOUNT_RE.search(ln):
                rows.append(ln)
            else:
                open_row = ln
        elif dated or _LOOSE_DATE_RE.match(ln) or _SUMMARY_WORDS_RE.search(ln):
            drop_open()
            unclear += bool(_DECIMAL_AMOUNT_RE.search(ln))
        elif open_row is not None:
            open_row = f"{open_row} {ln}"
            if _DECIMAL_AMOUNT_RE.search(ln) and _DR_CR_TOKEN_RE.search(open_row):
                rows.append(open_row)
                open_row = None
        elif _DECIMAL_AMOUNT_RE.search(ln):
            unclear += 1
    drop_open()

    drafts: list[DocumentDraft] = []
    for row in rows:
        found = _marked_amount(row)
        if found is None:
            unclear += 1
            continue
        paise, direction = found
        desc = _DECIMAL_AMOUNT_RE.sub(" ", _strip_metadata(row, strip_chq_ac=True))
        desc = re.sub(r"\b(?:dr|cr|debit|upi|imps|neft|rtgs|rs|inr)\b\.?|₹", " ", desc, flags=re.IGNORECASE)
        desc = re.sub(r"[\s|]+", " ", desc).strip(" -|/,")
        merchant = desc[:60] or None
        drafts.append(DocumentDraft(
            amount_paise=paise,
            direction=direction,  # type: ignore[arg-type]
            merchant=merchant,
            category=_infer_category(merchant or row),
            ref_id=_extract_ref_id(row),
            event_time=_parse_date(row),
            confidence=0.7,
            reason="statement_row_without_balance",
            raw_line=row[:180],
        ))

    warnings = ["unproven_statement_row"] * unclear
    if drafts:
        warnings.append("no_running_balance")
        if len(totals) == 2:
            moved = sum(d.amount_paise if d.direction == "credit" else -d.amount_paise for d in drafts)
            if totals["opening"] + moved != totals["closing"]:
                warnings.append("closing_balance_mismatch")
    return DocumentParseResult(
        status="review" if warnings else "rejected",
        kind="statement",
        reason=warnings[0] if warnings else "no_transactions_found",
        drafts=drafts,
        file_fingerprint=file_fingerprint,
        warnings=warnings,
    )


def parse_statement_text(text: str, *, file_fingerprint: str = "") -> DocumentParseResult:
    """Parse bank statement rows using columns or running-balance proof."""
    normalized = _normalize(text)
    if _is_blurry(normalized):
        return DocumentParseResult(status="rejected", kind="statement", reason="blurry_or_unreadable", file_fingerprint=file_fingerprint)

    # Credit card statements / overdrafts invert balance sign without Dr/Cr marks -> never guess direction.
    if re.search(r"\b(?:credit\s+card\s+statement|overdraft|amount\s+outstanding|total\s+outstanding)\b", normalized, re.IGNORECASE):
        return DocumentParseResult(
            status="review",
            kind="statement",
            reason="unsupported_statement_type",
            file_fingerprint=file_fingerprint,
            warnings=["unsupported_statement_type"],
        )

    raw_lines = [ln.strip() for ln in normalized.splitlines() if ln.strip()]
    if (
        _AMOUNT_ONLY_HEADER_RE.search(normalized)
        and not _OTHER_ACCOUNT_RE.search(normalized)
        # A balance column proves each amount, so such a statement keeps to the stricter reading below.
        and not re.search(r"\bbalance\b", re.sub(r"(?i)\b(?:opening|closing)\s+balance\b", " ", normalized), re.IGNORECASE)
    ):
        return _parse_marked_rows(raw_lines, file_fingerprint)
    raw_lines = _unfold_columns(raw_lines)
    has_dcb_columns = False
    credit_first_cols = False
    opening_balance: Optional[int] = None
    closing_balance: Optional[int] = None
    dropped_money_warnings: list[str] = []
    merged_rows: list[str] = []

    for ln in raw_lines:
        if _STMT_COLUMNS_RE.search(ln):
            has_dcb_columns = True
            # Only up to the first "Balance": a two-column page prints the same header twice on one line.
            credit_first_cols = bool(_STMT_CREDIT_FIRST_RE.search(ln[: re.search(r"\bbalance\b", ln, re.IGNORECASE).end()]))
            continue
        if _OPENING_BAL_RE.search(ln):
            toks = _extract_statement_money_tokens(ln)
            if toks:
                opening_balance = toks[-1][0]
            continue
        if re.search(r"\bclosing\s+balance\b", ln, re.IGNORECASE):
            toks = _extract_statement_money_tokens(ln)
            if toks:
                closing_balance = toks[-1][0]
            continue
        if _SKIP_STMT_LINE_RE.search(ln):
            continue
        if _PERIOD_LINE_RE.search(ln) and not _extract_statement_money_tokens(ln):
            continue
        if _parse_date(ln) is not None:
            merged_rows.append(ln)
        elif merged_rows and not _extract_statement_money_tokens(merged_rows[-1]):
            merged_rows[-1] = f"{merged_rows[-1]} {ln}"
        elif _extract_statement_money_tokens(ln):
            dropped_money_warnings.append("unparsed_date_row")

    def _solve_rows(rows: list[str], init_bal: Optional[int]) -> tuple[list[DocumentDraft], list[str]]:
        prev_bal = init_bal
        out_drafts: list[DocumentDraft] = []
        out_warnings: list[str] = []
        for row in rows:
            event_date = _parse_date(row)
            if event_date is None:
                continue
            toks = _extract_statement_money_tokens(row)
            if not toks:
                out_warnings.append("unproven_statement_row")
                continue

            amount_paise: Optional[int] = None
            direction: Optional[str] = None
            new_balance: Optional[int] = None
            confidence = 0.0

            # Proof 1: Explicit Debit/Credit/Balance or Withdrawal/Deposit/Balance 3-column table
            # ALWAYS require prev_bal proof (first row without opening balance stays review/empty).
            if has_dcb_columns and prev_bal is not None and len(toks) >= 3:
                c1, c2, bal_amt = toks[-3][0], toks[-2][0], toks[-1][0]
                dr_amt, cr_amt = (c2, c1) if credit_first_cols else (c1, c2)
                if dr_amt > 0 and cr_amt == 0 and prev_bal - dr_amt == bal_amt:
                    amount_paise, direction, new_balance, confidence = dr_amt, "debit", bal_amt, 0.94
                elif cr_amt > 0 and dr_amt == 0 and prev_bal + cr_amt == bal_amt:
                    amount_paise, direction, new_balance, confidence = cr_amt, "credit", bal_amt, 0.94
            # Proof 2: Running-balance arithmetic proof (prev_bal -/+ amt == bal)
            elif prev_bal is not None and len(toks) >= 2:
                cand_bal = toks[-1][0]
                for amt, _, _, _ in toks[:-1]:
                    if amt <= 0:
                        continue
                    if prev_bal - amt == cand_bal:
                        amount_paise, direction, new_balance, confidence = amt, "debit", cand_bal, 0.96
                        break
                    if prev_bal + amt == cand_bal:
                        amount_paise, direction, new_balance, confidence = amt, "credit", cand_bal, 0.96
                        break
            # Seed running balance from a row ONLY if it hasn't been proven yet (row itself stays unproven/review)
            if amount_paise is None and len(toks) >= 2:
                if prev_bal is None:
                    prev_bal = toks[-1][0]
                out_warnings.append("unproven_statement_row")
                continue
            if amount_paise is None or direction is None or amount_paise <= 0:
                out_warnings.append("unproven_statement_row")
                continue

            # Reject rows where an explicit Dr/Cr marker contradicts the balance arithmetic.
            text_dir = _row_direction_from_text(row)
            if text_dir is not None and text_dir != direction:
                out_warnings.append("unproven_statement_row")
                if new_balance is not None:
                    prev_bal = new_balance
                continue

            if new_balance is not None:
                prev_bal = new_balance

            ref_id = _extract_ref_id(row)
            desc = _strip_metadata(row, strip_chq_ac=True)
            desc = _DECIMAL_AMOUNT_RE.sub(" ", desc)
            desc = re.sub(r"\b(?:dr|cr|debit|credit|upi|imps|neft|rtgs)\b", " ", desc, flags=re.IGNORECASE)
            desc = re.sub(r"\s+", " ", desc).strip(" -|/,")
            merchant = _statement_name(row, desc)

            out_drafts.append(DocumentDraft(
                amount_paise=amount_paise,
                direction=direction,  # type: ignore[arg-type]
                merchant=merchant,
                category=_infer_category(desc or row),
                ref_id=ref_id,
                event_time=event_date,
                confidence=confidence,
                reason="statement_row",
                raw_line=row[:180],
                txn_type=_statement_txn_type(direction, merchant, row),
            ))
        return out_drafts, out_warnings

    drafts_fwd, warn_fwd = _solve_rows(merged_rows, opening_balance)
    if opening_balance is None and len(merged_rows) >= 2:
        drafts_rev, warn_rev = _solve_rows(list(reversed(merged_rows)), None)
        if len(drafts_rev) > len(drafts_fwd):
            drafts, warnings = drafts_rev, warn_rev
        else:
            drafts, warnings = drafts_fwd, warn_fwd
    else:
        drafts, warnings = drafts_fwd, warn_fwd

    if dropped_money_warnings:
        warnings = list(warnings) + dropped_money_warnings
    if closing_balance is not None and drafts:
        # Check last known balance against printed closing balance when available
        last_toks = _extract_statement_money_tokens(merged_rows[-1]) if merged_rows else []
        if last_toks and last_toks[-1][0] != closing_balance:
            warnings = list(warnings) + ["closing_balance_mismatch"]

    if not drafts:
        return DocumentParseResult(
            status="review" if warnings else "rejected",
            kind="statement",
            reason="unproven_statement_row" if warnings else "no_transactions_found",
            file_fingerprint=file_fingerprint,
            warnings=warnings,
        )

    return DocumentParseResult(
        status="review",
        kind="statement",
        reason=warnings[0] if warnings else "confirm_statement",
        drafts=drafts,
        file_fingerprint=file_fingerprint,
        warnings=warnings or ["confirm_statement"],
    )


def _statement_txn_type(direction: Optional[str], merchant: Optional[str], raw: str) -> str:
    text = f"{merchant or ''} {raw}".lower()
    if direction == "debit" and re.search(r"\b(atm|cash withdrawal|nfs cash|atw)\b", text):
        return "atm"
    if re.search(r"\b(self[\s-]?transfer|own account)\b", text) or words(merchant) == {"self"}:
        return "self_transfer"
    if re.search(r"\b(card bill|credit card payment|cc payment)\b", text):
        return "card_bill"
    if direction == "debit":
        return "spend"
    if re.search(r"\bcash\s?back\b", text):
        return "cashback"
    if re.search(r"\b(refund(ed)?|reversal|reversed|rev)\b", text):
        return "refund"
    return "income"


def _ref(value: Any) -> Optional[str]:
    return str(value).strip().lower() or None if value else None


def _type(value: Optional[str], direction: Optional[str]) -> str:
    return value or ("spend" if direction == "debit" else "refund")


def _day_gap(left: Optional[str], right: Optional[str]) -> Optional[int]:
    a, b = _to_ist_date(left), _to_ist_date(right)
    try:
        return abs((date.fromisoformat(a) - date.fromisoformat(b)).days) if a and b else None
    except ValueError:
        return None


def filter_overlapping_drafts(
    drafts: list[DocumentDraft],
    existing_txns: Optional[list[dict[str, Any]]],
) -> tuple[list[DocumentDraft], int]:
    """Match rows to saved payments, open drafts, and rows the person turned down.

    The whole file is matched by bank reference first, then by same day and shop, and
    only then by what is merely close. Each existing record can match one row only.
    A close match is kept and asked about. A close match to something the person
    removed is a new payment.
    """
    def turned_down(row: dict[str, Any]) -> bool:
        return row.get("kind") in ("rejected", "removed")

    def slot(row: dict[str, Any]) -> tuple:
        return row.get("amount_paise"), row.get("direction"), _to_ist_date(row.get("event_time"))

    # A copy the person turned down because the payment was already there must not
    # hide a second real payment of the same amount that day.
    kept_slots = {slot(r) for r in existing_txns or [] if not turned_down(r)}
    existing = [
        r for r in existing_txns or [] if not (turned_down(r) and slot(r) in kept_slots)
    ]
    used: set[int] = set()
    skip: set[int] = set()
    ask: dict[int, Optional[str]] = {}

    seen_refs: set[str] = set()
    for i, draft in enumerate(drafts):
        if ref := _ref(draft.ref_id):
            if ref in seen_refs:
                skip.add(i)
            seen_refs.add(ref)

    def views(row: dict[str, Any]) -> list[dict[str, Any]]:
        # A payment can be known by several records, each with its own day and shop name.
        return [row, *(row.get("also") or [])]

    def by_ref(draft: DocumentDraft, row: dict[str, Any]) -> Optional[int]:
        ref = _ref(draft.ref_id)
        return 0 if ref and any(_ref(v.get("ref_id")) == ref for v in views(row)) else None

    def close(draft: DocumentDraft, row: dict[str, Any]) -> Optional[int]:
        if (row.get("amount_paise"), row.get("direction")) != (draft.amount_paise, draft.direction):
            return None
        if types_rule_out(_type(draft.txn_type, draft.direction),
                          _type(row.get("txn_type"), row.get("direction"))):
            return None
        if any(refs_rule_out(_ref(draft.ref_id), _ref(v.get("ref_id"))) for v in views(row)):
            return None
        gaps = [g for v in views(row) if (g := _day_gap(draft.event_time, v.get("event_time"))) is not None]
        return min(gaps) if gaps and min(gaps) <= NEAR_DAYS else None

    def same(draft: DocumentDraft, row: dict[str, Any]) -> Optional[int]:
        if close(draft, row) != 0 or types_differ(
            _type(draft.txn_type, draft.direction), _type(row.get("txn_type"), row.get("direction"))
        ):
            return None
        ref = _ref(draft.ref_id)
        return 0 if any(
            _day_gap(draft.event_time, v.get("event_time")) == 0
            and shops_fit(draft.merchant, v.get("merchant"))
            and not (ref and _ref(v.get("ref_id")))
            for v in views(row)
        ) else None

    def maybe(draft: DocumentDraft, row: dict[str, Any]) -> Optional[int]:
        return None if turned_down(row) else close(draft, row)

    for rule in (by_ref, same, maybe):
        for i, draft in enumerate(drafts):
            if i in skip or i in ask:
                continue
            found = [
                (gap, turned_down(row), n) for n, row in enumerate(existing)
                if n not in used and (gap := rule(draft, row)) is not None
            ]
            if not found:
                continue
            n = min(found)[2]
            used.add(n)
            if rule is maybe:
                row = existing[n]
                saved = (row.get("kind") or "saved") == "saved" and row.get("id")
                ask[i] = str(row["id"]) if saved else None
            else:
                skip.add(i)

    kept = [
        replace(draft, ask_duplicate=True, possible_duplicate_of=ask[i]) if i in ask else draft
        for i, draft in enumerate(drafts) if i not in skip
    ]
    return kept, len(skip)
