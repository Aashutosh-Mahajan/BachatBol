"""Pure-Python bank statement summary for setup and monthly checks (no model).

Extracts:
- `from_day` / `to_day` (ISO YYYY-MM-DD from the statement's own row dates, never upload date)
- `closing_balance_paise` (from explicit closing balance line, or None if absent/ambiguous)
- `income` suggestions (salary/payroll/stipend/pension credits; never refunds/cashback)
- `bills` suggestions (rent/EMI/utilities/subscriptions/insurance; never ATM/self-transfer)

One statement can only show a monthly bill once, so each single-statement bill
is emitted as a suggestion with `seen=1`. Passing `prior_drafts` from earlier
statements increments `seen` across distinct calendar months.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import asdict, dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
import re
from typing import Any, Mapping, Optional, Sequence
import unicodedata

from .models import DocumentDraft

_ISO_DATE_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})")
_CLOSING_BAL_LINE_RE = re.compile(
    r"\b(?:closing\s+balance|ending\s+balance|balance\s+carried\s+forward)\b|अंतिम\s+शेष",
    re.IGNORECASE,
)
_SIGNED_MONEY_RE = re.compile(
    r"(?<![A-Za-z0-9.])(-?(?:₹|\brs\.?\s*|\binr\s*)?\s*\d{1,3}(?:,\d{2,3})+(?:\.\d{1,2})?|-?(?:₹|\brs\.?\s*|\binr\s*)?\s*\d+(?:\.\d{1,2})?)\s*(dr|cr)?\b",
    re.IGNORECASE,
)

_INCOME_INCLUDE_RE = re.compile(
    r"\b(?:salary|sal\b|payroll|stipend|pension|wages|freelance\s+payout|neft[/\s\-]+sal)\b|वेतन|सैलरी|पेंशन",
    re.IGNORECASE,
)
_INCOME_EXCLUDE_RE = re.compile(
    r"\b(?:refund|reversal|reversed|cashback|interest|dividend|self\s*transfer|own\s*account|atm|wallet|deposit\s+cash|loan\s+disb)\b",
    re.IGNORECASE,
)

_BILL_INCLUDE_RE = re.compile(
    r"\b(?:rent|emi|loan|mortgage|electricity|power|bescom|msedcl|mahavitaran|tata\s*power|adani\s*elec|"
    r"water\s*bill|gas\s*bill|indane|bharat\s*gas|hp\s*gas|broadband|wifi|wi-fi|fiber|fibre|"
    r"airtel|jio|bsnl|vodafone|postpaid|recharge|netflix|spotify|prime\s*video|amazon\s*prime|"
    r"hotstar|youtube\s*prem|icloud|google\s*one|insurance|lic|policy|sip|mutual\s*fund|"
    r"society|maintenance|school\s*fee|tuition)\b|"
    r"किराया|बिजली|पानी|ईएमआई|बीमा|रिचार्ज",
    re.IGNORECASE,
)
_NON_BILL_RE = re.compile(
    r"\b(?:atm|cash\s*withdrawal|self\s*transfer|own\s*account|wallet\s*top[\s\-]?up|credit\s*card\s*bill|cc\s*bill|card\s*payment)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class StatementSuggestion:
    label: str
    amount_paise: int
    day_of_month: int
    seen: int = 1

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class StatementSummary:
    from_day: Optional[str]
    to_day: Optional[str]
    closing_balance_paise: Optional[int]
    income: list[StatementSuggestion]
    bills: list[StatementSuggestion]

    def to_dict(self) -> dict[str, Any]:
        return {
            "from_day": self.from_day,
            "to_day": self.to_day,
            "closing_balance_paise": self.closing_balance_paise,
            "income": [item.to_dict() for item in self.income],
            "bills": [item.to_dict() for item in self.bills],
        }


def _normalize_text(text: str) -> str:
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


def _extract_iso_day(value: Optional[str]) -> Optional[date]:
    if not value:
        return None
    m = _ISO_DATE_RE.match(str(value).strip())
    if not m:
        return None
    try:
        return date.fromisoformat(m.group(1))
    except ValueError:
        return None


def _parse_paise(raw_amount: str, dr_cr: Optional[str]) -> Optional[int]:
    cleaned = re.sub(r"(?:₹|\brs\.?|\binr|\s|,)", "", raw_amount, flags=re.IGNORECASE)
    if not cleaned or cleaned in ("-", "."):
        return None
    try:
        val = Decimal(cleaned)
    except InvalidOperation:
        return None
    paise = int((val * 100).quantize(Decimal("1")))
    if dr_cr and dr_cr.lower() == "dr" and paise > 0:
        paise = -paise
    return paise


def extract_closing_balance_paise(raw_text: str) -> Optional[int]:
    """Return closing balance in integer paise from an explicit closing-balance line, else None."""
    if not raw_text:
        return None
    normalized = _normalize_text(raw_text)
    matches: list[int] = []
    for line in normalized.splitlines():
        if not _CLOSING_BAL_LINE_RE.search(line):
            continue
        tokens = list(_SIGNED_MONEY_RE.finditer(line))
        if not tokens:
            continue
        last = tokens[-1]
        paise = _parse_paise(last.group(1), last.group(2))
        if paise is not None:
            matches.append(paise)
    if not matches:
        return None
    # Ambiguous conflicting closing balances -> refuse to guess
    return matches[-1] if len(set(matches)) == 1 else None


def _coerce_draft(item: DocumentDraft | Mapping[str, Any]) -> Optional[dict[str, Any]]:
    if isinstance(item, DocumentDraft):
        return {
            "amount_paise": item.amount_paise,
            "direction": item.direction,
            "merchant": item.merchant,
            "category": item.category,
            "event_time": item.event_time,
            "raw_line": item.raw_line,
            "status": item.status,
        }
    if isinstance(item, Mapping):
        amt = item.get("amount_paise")
        direction = item.get("direction")
        if type(amt) is not int or amt <= 0 or direction not in ("debit", "credit"):
            return None
        return {
            "amount_paise": amt,
            "direction": direction,
            "merchant": item.get("merchant"),
            "category": str(item.get("category") or "other"),
            "event_time": item.get("event_time"),
            "raw_line": str(item.get("raw_line") or ""),
            "status": str(item.get("status") or "success"),
        }
    return None


def _display_label(row: dict[str, Any]) -> str:
    merchant = str(row.get("merchant") or "").strip()
    if merchant:
        return merchant[:60]
    raw = str(row.get("raw_line") or "").strip()
    raw = re.sub(r"\b\d{4}-\d{2}-\d{2}\b", " ", raw)
    raw = re.sub(r"\s+", " ", raw).strip(" -|/,")
    return (raw[:60] or "Unknown").strip()


def _label_key(label: str) -> str:
    return re.sub(r"[^a-z0-9\u0900-\u097f]+", " ", label.casefold()).strip()


def _is_income_candidate(row: dict[str, Any]) -> bool:
    if row["direction"] != "credit" or row["status"] != "success":
        return False
    hay = f"{row.get('merchant') or ''} {row.get('raw_line') or ''}"
    if _INCOME_EXCLUDE_RE.search(hay):
        return False
    return bool(_INCOME_INCLUDE_RE.search(hay))


def _is_bill_candidate(row: dict[str, Any]) -> bool:
    if row["direction"] != "debit" or row["status"] != "success":
        return False
    hay = f"{row.get('merchant') or ''} {row.get('raw_line') or ''}"
    if _NON_BILL_RE.search(hay):
        return False
    if row.get("category") in {"rent", "bills"}:
        return True
    return bool(_BILL_INCLUDE_RE.search(hay))


def _group_suggestions(rows: list[dict[str, Any]]) -> list[StatementSuggestion]:
    """Group matching (normalized_label, amount_paise) entries and count distinct months."""
    buckets: dict[tuple[str, int], dict[str, Any]] = {}
    month_sets: dict[tuple[str, int], set[tuple[int, int]]] = defaultdict(set)
    order: list[tuple[str, int]] = []

    for row in rows:
        lbl = _display_label(row)
        key = (_label_key(lbl), row["amount_paise"])
        ev_day = _extract_iso_day(row.get("event_time"))
        if key not in buckets:
            buckets[key] = {
                "label": lbl,
                "amount_paise": row["amount_paise"],
                "latest_date": ev_day,
            }
            order.append(key)
        else:
            prev = buckets[key]["latest_date"]
            if ev_day is not None and (prev is None or ev_day > prev):
                buckets[key]["latest_date"] = ev_day
        if ev_day is not None:
            month_sets[key].add((ev_day.year, ev_day.month))

    out: list[StatementSuggestion] = []
    for key in order:
        info = buckets[key]
        latest: Optional[date] = info["latest_date"]
        if latest is None:
            continue
        seen = max(1, len(month_sets[key]))
        out.append(
            StatementSuggestion(
                label=info["label"],
                amount_paise=info["amount_paise"],
                day_of_month=latest.day,
                seen=seen,
            )
        )
    return out


def summarize_statement(
    drafts: Sequence[DocumentDraft | Mapping[str, Any]],
    *,
    raw_text: str = "",
    prior_drafts: Sequence[DocumentDraft | Mapping[str, Any]] = (),
) -> StatementSummary:
    """Summarize one statement's dates, closing balance, income and bill suggestions."""
    current = [c for item in drafts if (c := _coerce_draft(item)) is not None]
    prior = [c for item in prior_drafts if (c := _coerce_draft(item)) is not None]

    # Dates come strictly from the current statement's own rows (never upload date or prior statements).
    row_days = [d for r in current if (d := _extract_iso_day(r.get("event_time"))) is not None]
    from_day = min(row_days).isoformat() if row_days else None
    to_day = max(row_days).isoformat() if row_days else None

    closing_balance_paise = extract_closing_balance_paise(raw_text)

    income_candidates = [r for r in prior + current if _is_income_candidate(r)]
    bill_candidates = [r for r in prior + current if _is_bill_candidate(r)]

    # Keep only suggestions that appear in the current statement (with `seen` counting prior months too).
    current_income_keys = {
        (_label_key(_display_label(r)), r["amount_paise"])
        for r in current
        if _is_income_candidate(r)
    }
    current_bill_keys = {
        (_label_key(_display_label(r)), r["amount_paise"])
        for r in current
        if _is_bill_candidate(r)
    }

    income = [
        s for s in _group_suggestions(income_candidates)
        if (_label_key(s.label), s.amount_paise) in current_income_keys
    ]
    bills = [
        s for s in _group_suggestions(bill_candidates)
        if (_label_key(s.label), s.amount_paise) in current_bill_keys
    ]

    return StatementSummary(
        from_day=from_day,
        to_day=to_day,
        closing_balance_paise=closing_balance_paise,
        income=income,
        bills=bills,
    )
