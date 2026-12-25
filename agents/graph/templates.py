"""Prewritten sentence rendering from contracts/sentences.json.

Every line containing a verdict or a number is rendered strictly by Python
from reviewed/approved templates. Unsupported languages fall back to en-IN.
"""
from __future__ import annotations

from datetime import date
from functools import lru_cache
import json
from pathlib import Path
from typing import Any

_SENTENCES_PATH = Path(__file__).resolve().parents[2] / "contracts" / "sentences.json"

_MONTHS_EN = (
    "", "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
)
_MONTHS_HI = (
    "", "जनवरी", "फ़रवरी", "मार्च", "अप्रैल", "मई", "जून",
    "जुलाई", "अगस्त", "सितंबर", "अक्टूबर", "नवंबर", "दिसंबर",
)


@lru_cache(maxsize=1)
def load_sentences() -> dict[str, Any]:
    with _SENTENCES_PATH.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def supported_template_lang(lang: str) -> str:
    data = load_sentences()
    languages = data.get("languages", {})
    if lang in languages:
        return lang
    return "en-IN"


def _indian_group(integer_part: str) -> str:
    if len(integer_part) <= 3:
        return integer_part
    last3 = integer_part[-3:]
    rest = integer_part[:-3]
    groups: list[str] = []
    while len(rest) > 2:
        groups.append(rest[-2:])
        rest = rest[:-2]
    if rest:
        groups.append(rest)
    groups.reverse()
    return ",".join(groups) + "," + last3


def format_rupees(paise: int) -> str:
    sign = "-" if paise < 0 else ""
    abs_paise = abs(paise)
    rupees, rem = divmod(abs_paise, 100)
    grouped = _indian_group(str(rupees))
    if rem:
        return f"{sign}Rs {grouped}.{rem:02d}"
    return f"{sign}Rs {grouped}"


def format_date_spoken(iso_date: str | date, lang: str) -> str:
    parsed = iso_date if isinstance(iso_date, date) else date.fromisoformat(iso_date)
    if lang == "hi-IN":
        return f"{parsed.day} {_MONTHS_HI[parsed.month]}"
    return f"{parsed.day} {_MONTHS_EN[parsed.month]}"


def render_sentence(key: str, lang: str, **fields: Any) -> str:
    """Render a template from contracts/sentences.json with English fallback."""
    data = load_sentences()
    entry = data["sentences"][key]
    resolved_lang = supported_template_lang(lang)
    template = entry.get(resolved_lang) or entry["en-IN"]
    spec = entry.get("fields", {})
    formatted: dict[str, str] = {}
    for name, kind in spec.items():
        value = fields[name]
        if kind == "money":
            formatted[name] = format_rupees(int(value))
        elif kind == "date":
            formatted[name] = format_date_spoken(value, resolved_lang)
        else:
            formatted[name] = str(value)
    return template.format(**formatted)


def render_verdict_line(
    solver_result: dict[str, Any],
    *,
    item: str,
    lang: str,
) -> str:
    """Build the authoritative verdict line in Python (never translated)."""
    verdict = solver_result.get("verdict")
    reason = solver_result.get("reason_code")
    price_paise = solver_result.get("price_paise", 0)

    if verdict == "ASK":
        missing = solver_result.get("missing") or []
        first = missing[0] if missing else "balance"
        if first == "fresh_balance":
            return render_sentence("ask_fresh_balance", lang)
        if first == "next_income_date":
            return render_sentence("ask_next_income_date", lang)
        return render_sentence("ask_balance", lang)

    if verdict == "BUY":
        if reason == "within_essential_limit":
            return render_sentence("buy_essential", lang, item=item, price=price_paise)
        if reason == "fits_spare_money":
            essentials = solver_result.get("essentials_set_aside_paise") or 0
            return render_sentence(
                "buy_spare_money", lang, item=item, price=price_paise, essentials=essentials
            )
        return render_sentence("buy_within_today", lang, item=item, price=price_paise)

    if verdict == "WAIT":
        wait_until = solver_result.get("wait_until")
        if reason == "fits_next_cycle":
            return render_sentence(
                "wait_next_income", lang, item=item, price=price_paise, date=wait_until
            )
        return render_sentence("wait_until", lang, item=item, price=price_paise, date=wait_until)

    if reason == "over_essential_limit":
        limit = solver_result.get("essential_limit_today_paise") or 0
        return render_sentence("essential_over_limit", lang, limit=limit)
    return render_sentence("skip", lang, item=item, price=price_paise)


def render_safe_to_spend_line(result: dict[str, Any], lang: str) -> str:
    """Build the deterministic home safe-to-spend sentence from Python output."""
    home_state = result.get("home_state")
    if home_state == "need_info":
        missing = result.get("missing") or []
        first = missing[0] if missing else "balance"
        if first == "fresh_balance":
            return render_sentence("ask_fresh_balance", lang)
        if first == "next_income_date":
            return render_sentence("ask_next_income_date", lang)
        return render_sentence("ask_balance", lang)
    if home_state == "essentials_covered":
        return render_sentence("home_essentials_covered", lang)
    if home_state == "tight_month":
        return render_sentence(
            "home_tight_month",
            lang,
            short=result.get("essentials_shortfall_paise") or 0,
            guide=result.get("daily_guide_paise") or 0,
        )
    safe = result.get("safe_today_paise") or 0
    if safe <= 0:
        return render_sentence("home_nothing_left", lang)
    return render_sentence("home_safe_today", lang, safe=safe)
