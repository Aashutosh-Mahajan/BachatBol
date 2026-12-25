"""Plain-Python parsers for receipts, UPI screenshots, and bank statement text.

Zero LLM money math: all amounts are parsed into integer paise. Every output
is a Review draft (`DocumentDraft`), never an automatic ledger commit.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal, InvalidOperation
import re
from typing import Any, Optional
import unicodedata

from .models import DocumentDraft, DocumentParseResult

MAX_PAISE = 2**53 - 1

_AMOUNT_RE = re.compile(
    r"(?:₹|\brs\.?\s*|\binr\s*)?\s*(\d{1,3}(?:,\d{2,3})+(?:\.\d{1,2})?|\d+(?:\.\d{1,2})?)",
    re.IGNORECASE,
)
_REF_ID_RE = re.compile(
    r"(?:upi\s*ref(?:erence)?(?:\s*no\.?)?|utr|txn\s*id|transaction\s*id|ref(?:\s*no\.?)?)\s*[:#\-]?\s*([A-Za-z0-9]{6,32})",
    re.IGNORECASE,
)
_UPI_SLASH_REF_RE = re.compile(r"\b(?:upi|imps|neft|rtgs)/(\d{6,32})\b", re.IGNORECASE)
_BARE_LONG_ID_RE = re.compile(r"(?<![₹\d.,])\b\d{9,}\b(?![.,]\d)")
_EXPLICIT_GRAND_TOTAL_RE = re.compile(
    r"\b(?:grand\s+total|total\s+payable|net\s+total|net\s+payable|amount\s+paid|total\s+amount)\b",
    re.IGNORECASE,
)
_DATE_DMY_RE = re.compile(r"\b(\d{1,2})[/\-](\d{1,2})[/\-](\d{2,4})\b")
_DATE_ISO_RE = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
_TIME_RE = re.compile(r"\b\d{1,2}:\d{2}(?::\d{2})?(?:\s*[AaPp][Mm])?\b")
_EXPLICIT_CURR_AMOUNT_RE = re.compile(
    r"(?:₹|\brs\.?\s*|\binr\s*)\s*(\d{1,3}(?:,\d{2,3})+(?:\.\d{1,2})?|\d+(?:\.\d{1,2})?)",
    re.IGNORECASE,
)
_DR_CR_SPLIT_RE = re.compile(r"\b(?:dr|cr|debit|credit)\b", re.IGNORECASE)

_GRAND_TOTAL_RE = re.compile(
    r"\b(?:grand\s+total|total\s+payable|net\s+total|net\s+payable|amount\s+paid|total\s+amount|total)\b",
    re.IGNORECASE,
)
_SUBTOTAL_RE = re.compile(r"\b(?:sub[\s\-]*total|taxable\s+value|item\s+total)\b", re.IGNORECASE)
_TAX_RE = re.compile(r"\b(?:cgst|sgst|igst|gst|vat|tax)\b", re.IGNORECASE)
_RECEIPT_CUE_RE = re.compile(
    r"\b(?:receipt|invoice|bill|tax\s+invoice|total|grand\s+total|subtotal|gst|cgst|sgst|paid|order|upi|utr|merchant|thank\s+you)\b",
    re.IGNORECASE,
)
_FAILED_STATUS_RE = re.compile(r"\b(?:failed|declined|reversed|unsuccessful|cancelled|canceled)\b", re.IGNORECASE)
_PENDING_STATUS_RE = re.compile(r"\b(?:pending|processing|awaiting)\b", re.IGNORECASE)
_CREDIT_RE = re.compile(r"\b(?:cr|credit|credited|refund|cashback|received|salary)\b", re.IGNORECASE)
_DEBIT_RE = re.compile(r"\b(?:dr|debit|debited|paid|spent|purchase)\b", re.IGNORECASE)
_SKIP_STMT_LINE_RE = re.compile(
    r"\b(?:opening\s+balance|closing\s+balance|brought\s+forward|carried\s+forward|page\s+\d+|statement\s+summary|date\s+description)\b",
    re.IGNORECASE,
)

_CATEGORY_HINTS: list[tuple[str, tuple[str, ...]]] = [
    ("food", ("chai", "coffee", "restaurant", "cafe", "pizza", "burger", "swiggy", "zomato", "food", "bakery", "bistro")),
    ("groceries", ("grocery", "mart", "dmart", "bigbasket", "blinkit", "zepto", "supermarket", "kirana", "vegetables")),
    ("travel", ("uber", "ola", "rapido", "metro", "irctc", "petrol", "fuel", "airlines", "auto", "cab")),
    ("bills", ("electricity", "bescom", "airtel", "jio", "vodafone", "broadband", "bill", "recharge", "gas")),
    ("health", ("apollo", "pharmacy", "hospital", "clinic", "medplus", "diagnostic", "chemist")),
    ("shopping", ("amazon", "flipkart", "myntra", "ajio", "store", "retail", "mall")),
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


def _to_paise(raw: str) -> Optional[int]:
    try:
        val = Decimal(raw.replace(",", ""))
        paise = int((val * 100).quantize(Decimal("1")))
    except (InvalidOperation, OverflowError, ValueError):
        return None
    if paise <= 0 or paise > MAX_PAISE:
        return None
    return paise


def _to_paise_allow_zero(raw: str) -> Optional[int]:
    try:
        val = Decimal(raw.replace(",", ""))
        paise = int((val * 100).quantize(Decimal("1")))
    except (InvalidOperation, OverflowError, ValueError):
        return None
    if paise < 0 or paise > MAX_PAISE:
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


def _strip_date_and_ref(line: str) -> str:
    """Remove ISO/DMY dates, times, UPI/IMPS slash refs, labeled refs, and bare long IDs."""
    cleaned = _DATE_ISO_RE.sub(" ", line)
    cleaned = _DATE_DMY_RE.sub(" ", cleaned)
    cleaned = _TIME_RE.sub(" ", cleaned)
    cleaned = _REF_ID_RE.sub(" ", cleaned)
    cleaned = _UPI_SLASH_REF_RE.sub(" ", cleaned)
    cleaned = _BARE_LONG_ID_RE.sub(" ", cleaned)
    return cleaned


def _amount_after_label(line: str, label_re: re.Pattern[str]) -> Optional[int]:
    """Return the first amount bound right after a label (e.g. 'Grand Total Rs 236 (includes GST Rs 36)')."""
    cleaned = _strip_date_and_ref(line)
    m = label_re.search(cleaned)
    if m:
        tail = cleaned[m.end() :]
        for am in _AMOUNT_RE.finditer(tail):
            p = _to_paise(am.group(1))
            if p is not None:
                return p
    return _last_amount_in_line(line)


def _last_amount_in_line(line: str) -> Optional[int]:
    cleaned = _strip_date_and_ref(line)
    matches = [_to_paise(m.group(1)) for m in _AMOUNT_RE.finditer(cleaned)]
    valid = [p for p in matches if p is not None]
    return valid[-1] if valid else None


def _parse_date(line: str) -> Optional[str]:
    iso = _DATE_ISO_RE.search(line)
    if iso:
        try:
            return date(int(iso.group(1)), int(iso.group(2)), int(iso.group(3))).isoformat()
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
    replacement_ratio = stripped.count("\ufffd") / len(stripped)
    if replacement_ratio > 0.05:
        return True
    alnum = sum(1 for ch in stripped if ch.isalnum())
    if alnum / len(stripped) < 0.35:
        return True
    return False


def _first_merchant_line(lines: list[str]) -> Optional[str]:
    for line in lines[:4]:
        cleaned = line.strip()
        if not cleaned or len(cleaned) > 60:
            continue
        if _RECEIPT_CUE_RE.search(cleaned) and any(k in cleaned.lower() for k in ("invoice", "receipt", "bill", "tax")):
            continue
        if _AMOUNT_RE.search(cleaned) and not any(ch.isalpha() for ch in cleaned):
            continue
        if any(ch.isalpha() for ch in cleaned):
            return cleaned
    return None


def parse_receipt_text(text: str, *, file_fingerprint: str = "") -> DocumentParseResult:
    """Parse extracted receipt text, preferring grand total over subtotal/tax."""
    normalized = _normalize(text)
    if _is_blurry(normalized):
        return DocumentParseResult(
            status="rejected",
            kind="receipt",
            reason="blurry_or_unreadable",
            file_fingerprint=file_fingerprint,
        )

    lines = [ln.strip() for ln in normalized.splitlines() if ln.strip()]
    has_cue = bool(_RECEIPT_CUE_RE.search(normalized))
    subtotal_paise: Optional[int] = None
    tax_paise = 0
    saw_tax = False
    grand_total_paise: Optional[int] = None
    total_line_raw = ""

    for ln in lines:
        amt = _last_amount_in_line(ln)
        if amt is None:
            continue
        if _SUBTOTAL_RE.search(ln):
            subtotal_paise = amt
        elif _EXPLICIT_GRAND_TOTAL_RE.search(ln):
            grand_total_paise = _amount_after_label(ln, _EXPLICIT_GRAND_TOTAL_RE) or amt
            total_line_raw = ln
        elif _TAX_RE.search(ln):
            tax_paise += amt
            saw_tax = True
        elif _GRAND_TOTAL_RE.search(ln) and grand_total_paise is None:
            grand_total_paise = _amount_after_label(ln, _GRAND_TOTAL_RE) or amt
            total_line_raw = ln

    if grand_total_paise is None and not has_cue:
        return DocumentParseResult(
            status="rejected",
            kind="receipt",
            reason="not_a_receipt",
            file_fingerprint=file_fingerprint,
        )

    if grand_total_paise is None:
        return DocumentParseResult(
            status="rejected",
            kind="receipt",
            reason="total_not_found",
            file_fingerprint=file_fingerprint,
        )

    warnings: list[str] = []
    confidence = 0.92
    effective_tax = tax_paise if saw_tax else None
    if subtotal_paise is not None and effective_tax is not None:
        if subtotal_paise + effective_tax != grand_total_paise:
            warnings.append("subtotal_tax_mismatch")
            confidence = 0.60
    elif subtotal_paise is None and effective_tax is None:
        confidence = 0.78

    merchant = _first_merchant_line(lines)
    event_date = _parse_date(normalized)
    ref_id = _extract_ref_id(normalized)
    category = _infer_category(merchant or normalized)

    draft = DocumentDraft(
        amount_paise=grand_total_paise,
        direction="debit",
        merchant=merchant,
        category=category,
        ref_id=ref_id,
        event_time=event_date,
        confidence=confidence,
        reason="subtotal_tax_mismatch" if warnings else "receipt_parsed",
        raw_line=total_line_raw or normalized[:120],
    )
    return DocumentParseResult(
        status="review" if warnings else "ok",
        kind="receipt",
        reason="subtotal_tax_mismatch" if warnings else None,
        drafts=[draft],
        total_paise=grand_total_paise,
        subtotal_paise=subtotal_paise,
        tax_paise=effective_tax,
        file_fingerprint=file_fingerprint,
        warnings=warnings,
    )


def parse_screenshot_text(text: str, *, file_fingerprint: str = "") -> DocumentParseResult:
    """Parse UPI payment screenshot text into a Review draft."""
    normalized = _normalize(text)
    if _is_blurry(normalized):
        return DocumentParseResult(
            status="rejected",
            kind="screenshot",
            reason="blurry_or_unreadable",
            file_fingerprint=file_fingerprint,
        )

    has_upi_cue = bool(re.search(r"\b(?:paid\s+to|payment|upi|utr|sent\s+to|received\s+from|transaction)\b", normalized, re.IGNORECASE))
    amt = None
    amt_line = ""
    for ln in normalized.splitlines():
        cleaned_ln = _strip_date_and_ref(ln)
        curr_matches = [_to_paise(m.group(1)) for m in _EXPLICIT_CURR_AMOUNT_RE.finditer(cleaned_ln)]
        valid_curr = [p for p in curr_matches if p is not None]
        if valid_curr:
            amt = valid_curr[-1]
            amt_line = ln.strip()
            break
        # Fallback: only accept a decimal money figure (e.g. 250.00), never bare integers like times/IDs
        dec_matches = [
            _to_paise(m.group(1))
            for m in _AMOUNT_RE.finditer(cleaned_ln)
            if "." in m.group(1)
        ]
        valid_dec = [p for p in dec_matches if p is not None]
        if valid_dec and amt is None:
            amt = valid_dec[-1]
            amt_line = ln.strip()

    if not has_upi_cue or amt is None:
        return DocumentParseResult(
            status="rejected",
            kind="screenshot",
            reason="not_a_receipt",
            file_fingerprint=file_fingerprint,
        )

    ref_id = _extract_ref_id(normalized)
    event_date = _parse_date(normalized)

    merchant_match = re.search(r"(?:paid\s+to|sent\s+to|received\s+from)\s+([^\n₹]+)", normalized, re.IGNORECASE)
    merchant = merchant_match.group(1).strip()[:60] if merchant_match else None

    tx_status = "success"
    reason = "screenshot_parsed"
    doc_status = "ok"
    confidence = 0.90 if ref_id else 0.72
    if _FAILED_STATUS_RE.search(normalized):
        tx_status = "failed"
        reason = "payment_not_completed"
        doc_status = "review"
        confidence = 0.50
    elif _PENDING_STATUS_RE.search(normalized):
        tx_status = "pending"
        reason = "payment_not_completed"
        doc_status = "review"
        confidence = 0.55

    direction = "credit" if re.search(r"\b(?:received\s+from|credited|refund)\b", normalized, re.IGNORECASE) else "debit"

    draft = DocumentDraft(
        amount_paise=amt,
        direction=direction,
        merchant=merchant,
        category=_infer_category(merchant or normalized),
        ref_id=ref_id,
        event_time=event_date,
        confidence=confidence,
        reason=reason,
        raw_line=amt_line or normalized[:120],
        status=tx_status,  # type: ignore[arg-type]
    )
    return DocumentParseResult(
        status=doc_status,  # type: ignore[arg-type]
        kind="screenshot",
        reason=None if doc_status == "ok" else reason,
        drafts=[draft],
        total_paise=amt if tx_status == "success" else None,
        file_fingerprint=file_fingerprint,
    )


def parse_statement_text(text: str, *, file_fingerprint: str = "") -> DocumentParseResult:
    """Parse bank statement text/table rows, joining wrapped descriptions across pages."""
    normalized = _normalize(text)
    if _is_blurry(normalized):
        return DocumentParseResult(
            status="rejected",
            kind="statement",
            reason="blurry_or_unreadable",
            file_fingerprint=file_fingerprint,
        )

    raw_lines = [ln.strip() for ln in normalized.splitlines() if ln.strip()]
    # Join continuation lines that do not start with a date and are not headers/footers.
    merged_rows: list[str] = []
    for ln in raw_lines:
        if _SKIP_STMT_LINE_RE.search(ln):
            continue
        if _parse_date(ln) is not None:
            merged_rows.append(ln)
        elif merged_rows and not _AMOUNT_RE.search(_strip_date_and_ref(merged_rows[-1])):
            merged_rows[-1] = f"{merged_rows[-1]} {ln}"

    drafts: list[DocumentDraft] = []
    for row in merged_rows:
        event_date = _parse_date(row)
        if event_date is None:
            continue
        row_without_meta = _strip_date_and_ref(row)
        drcr_match = _DR_CR_SPLIT_RE.search(row_without_meta)
        money_zone = row_without_meta[drcr_match.end() :] if drcr_match else row_without_meta
        raw_amounts = [
            p for m in _AMOUNT_RE.finditer(money_zone)
            if (p := _to_paise_allow_zero(m.group(1))) is not None
        ]
        if not raw_amounts and drcr_match:
            raw_amounts = [
                p for m in _AMOUNT_RE.finditer(row_without_meta[: drcr_match.start()])
                if (p := _to_paise_allow_zero(m.group(1))) is not None
            ]
        if not raw_amounts:
            continue
        # When running balance is appended at the end (2+ amounts), pick the transaction amount.
        amount_paise = raw_amounts[0] if len(raw_amounts) >= 2 else raw_amounts[-1]
        if amount_paise <= 0:
            continue
        direction = "credit" if (_CREDIT_RE.search(row) and not _DEBIT_RE.search(row)) else "debit"
        ref_id = _extract_ref_id(row)

        desc = _AMOUNT_RE.sub(" ", row_without_meta)
        desc = re.sub(r"\b(?:dr|cr|debit|credit|upi|imps|neft)\b", " ", desc, flags=re.IGNORECASE)
        desc = re.sub(r"\s+", " ", desc).strip(" -|/,")
        merchant = desc[:60] if desc else None

        drafts.append(DocumentDraft(
            amount_paise=amount_paise,
            direction=direction,  # type: ignore[arg-type]
            merchant=merchant,
            category=_infer_category(merchant or row),
            ref_id=ref_id,
            event_time=event_date,
            confidence=0.82 if ref_id else 0.70,
            reason="statement_row",
            raw_line=row[:180],
        ))

    if not drafts:
        return DocumentParseResult(
            status="rejected",
            kind="statement",
            reason="no_transactions_found",
            file_fingerprint=file_fingerprint,
        )

    return DocumentParseResult(
        status="ok",
        kind="statement",
        reason=None,
        drafts=drafts,
        file_fingerprint=file_fingerprint,
    )


def filter_overlapping_drafts(
    drafts: list[DocumentDraft],
    existing_txns: Optional[list[dict[str, Any]]],
) -> tuple[list[DocumentDraft], int]:
    """Exclude duplicates within batch or overlapping already-captured alerts.

    - Exact `ref_id` duplicates within the same batch are deduplicated.
    - Exact `ref_id` matching an existing transaction is skipped.
    - Distinct `ref_id`s on the same date/amount/direction are NEVER suppressed
      (two real identical payments both survive).
    - Fallback `(amount_paise, direction, date)` matching runs only when either
      the draft or the existing transaction lacks a `ref_id`.
    """
    existing_refs: set[str] = {
        str(t["ref_id"]).strip().lower()
        for t in (existing_txns or [])
        if t.get("ref_id")
    }
    existing_keys_no_ref: set[tuple[int, str, str]] = set()
    existing_keys_any: set[tuple[int, str, str]] = set()
    for t in (existing_txns or []):
        amt = t.get("amount_paise")
        direction = t.get("direction")
        ev = str(t.get("event_time") or "")[:10]
        if isinstance(amt, int) and direction in ("debit", "credit") and len(ev) == 10:
            existing_keys_any.add((amt, direction, ev))
            if not t.get("ref_id"):
                existing_keys_no_ref.add((amt, direction, ev))

    seen_batch_refs: set[str] = set()
    kept: list[DocumentDraft] = []
    skipped = 0
    for draft in drafts:
        dref = draft.ref_id.strip().lower() if draft.ref_id else None
        if dref:
            if dref in seen_batch_refs or dref in existing_refs:
                skipped += 1
                continue
            seen_batch_refs.add(dref)
            if draft.event_time and (draft.amount_paise, draft.direction, draft.event_time[:10]) in existing_keys_no_ref:
                skipped += 1
                continue
            kept.append(draft)
            continue
        if draft.event_time and (draft.amount_paise, draft.direction, draft.event_time[:10]) in existing_keys_any:
            skipped += 1
            continue
        kept.append(draft)
    return kept, skipped
