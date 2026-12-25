"""Every number in a recap must already be in the spending, leaks or forecast result."""

from __future__ import annotations

import re
import unicodedata
from datetime import date

_DIGITS = re.compile(r"\d+")


def normalize_digits(text: str) -> str:
    out = []
    for ch in unicodedata.normalize("NFC", text or ""):
        if "0" <= ch <= "9":
            out.append(ch)
            continue
        try:
            out.append(str(unicodedata.digit(ch)))
        except ValueError:
            out.append(ch)
    return "".join(out)


def numbers_in(text: str) -> set[str]:
    """Digit groups, with commas removed, so 4,200 and 4200 are the same number."""
    plain = normalize_digits(text).replace(",", "")
    return set(_DIGITS.findall(plain))


def money_text(paise: int) -> str:
    whole, fraction = divmod(abs(paise), 100)
    digits = str(whole)
    groups = [digits[-3:]]
    prefix = digits[:-3]
    while prefix:
        groups.append(prefix[-2:])
        prefix = prefix[:-2]
    grouped = ",".join(reversed(groups))
    sign = "-" if paise < 0 else ""
    if fraction:
        return f"{sign}₹{grouped}.{fraction:02}"
    return f"{sign}₹{grouped}"


def spoken_date(day: date, language: str, months: dict[str, list[str]]) -> str:
    names = months[language]
    return f"{day.day} {names[day.month - 1]} {day.year}"


def allowed_numbers(*payloads: object) -> set[str]:
    found: set[str] = set()

    def walk(value: object, key: str = "") -> None:
        if isinstance(value, dict):
            for child_key, child in value.items():
                walk(child, child_key)
            return
        if isinstance(value, list):
            for child in value:
                walk(child, key)
            return
        if isinstance(value, bool) or value is None:
            return
        if isinstance(value, int):
            if key.endswith("_paise"):
                found.update(numbers_in(money_text(value)))
            else:
                found.add(str(abs(value)))
            return
        if isinstance(value, str):
            found.update(numbers_in(value))
            if re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
                year, month, day = value.split("-")
                found.add(str(int(day)))
                found.add(str(int(month)))
                found.add(year)

    for payload in payloads:
        walk(payload)
    return found


def template_problems(lines: dict[str, str]) -> list[str]:
    problems = []
    for key, text in lines.items():
        bare = re.sub(r"\{[^{}]*\}", "", text)
        if any(ch.isdigit() for ch in normalize_digits(bare)) or "₹" in bare:
            problems.append(f"{key}: template has a number or ₹")
    return problems


def check_recap(text: str, allowed: set[str]) -> list[str]:
    extra = sorted(numbers_in(text) - allowed)
    return [f"number {n} is not in the spending, leaks or forecast result" for n in extra]
