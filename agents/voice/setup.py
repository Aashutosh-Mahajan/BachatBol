"""Read spoken income, bills and goals into setup drafts. Plain Python, no model does any of this.

Nothing here is saved. A value that is missing, vague or said twice in different ways stays None,
so the person fills it in on the setup screen.
"""
from __future__ import annotations

from calendar import monthrange
from dataclasses import dataclass, replace
from datetime import date, timedelta
from decimal import Decimal
import re
from typing import Optional

from .parser import (
    _CLOCK_TIME_RE,
    _CURRENCY_WORDS,
    _FRACTION_MODIFIERS,
    _HALF_WORDS,
    _MULTIPLIERS,
    _NOISE_WORDS,
    _NON_MONEY_AFTER_RE,
    _NON_MONEY_BEFORE_RE,
    _NUMERIC_TOKEN_RE,
    _PAISE_WORDS,
    _PERCENT_OFF_RE,
    _RUPEE_PAISE_PAIR_RE,
    _UNIT_WORDS,
    _extract_word_amounts,
    _normalize_text,
    _rupees_to_paise,
    MAX_TRANSCRIPT_CHARS,
)

MAX_ITEMS = 10
SMALLEST_BARE_PAISE = 1_000  # "rent 8" without "rupees" is more likely a cut-off number


@dataclass(frozen=True)
class SetupItem:
    kind: str  # income, bill or goal
    name: Optional[str] = None
    amount_paise: Optional[int] = None
    day: Optional[date] = None
    monthly_paise: Optional[int] = None  # goals: what to set aside each month
    repeats: Optional[str] = None  # bills: monthly or once


def _words(text: str) -> frozenset[str]:
    return frozenset(text.split())


# Whole words only. Python's \b breaks inside Hindi words, so segments are compared word by word.
_GOAL = _words(
    "goal goals save saving savings target buy bachat bachana bachane bachani jodna jodne jodni "
    "kharidna khareedna kharidne khareedne kharidni khareedni lakshya laksh emergency "
    "गोल लक्ष्य बचत बचाना बचाने बचानी जोड़ना जोड़ने जोड़नी खरीदना ख़रीदना खरीदने खरीदनी इमरजेंसी"
)
_INCOME = _words(
    "salary income stipend earn earning earnings kamata kamati paycheck payday pagaar pagar tankhwah tankha tankhah tankhwa aamdani kamai "
    "सैलरी वेतन तनख्वाह तनख़्वाह पगार आमदनी कमाई आय इनकम स्टाइपेंड"
)
_BILL = _words(
    "rent bill bills emi loan electricity bijli wifi internet broadband recharge netflix spotify hotstar "
    "subscription insurance premium fees fee maintenance kiraya kiraaya gas water cylinder tuition postpaid "
    "maid driver cook kaamwali "
    "किराया बिल ईएमआई लोन बिजली वाईफाई इंटरनेट रिचार्ज सब्सक्रिप्शन बीमा प्रीमियम फीस फ़ीस गैस पानी सिलेंडर ट्यूशन"
)
_PAID_TO_STAFF = _words("maid driver cook kaamwali")

_FILLER = _NOISE_WORDS | _GOAL - _words("emergency इमरजेंसी") | _INCOME | _words(
    "is are be am has have had and also then due date comes come coming goes every each per month months monthly "
    "year next this want wants would like need needs about around only just once there its it's i'm i've "
    "our your his her their will gets get getting receive received credited arrives arrive "
    "aana aata aati aate aayega aayegi aayenge hai hain hota hoti hote hoga hogi tha thi "
    "mera meri mere mujhe mujhko main mai hum hamara hamari hamare har mahine mahina maheene tak wala wali "
    "liye lie chahiye chahta chahti chahte karna karne karni hu hoon hun dena deni dene deta deti dete "
    "bharna bharni jaata jaati jata jati tareekh tarikh tareek taareekh din saal ek yeh ye vo woh "
    "है हैं हूँ हूं होता होती होते होगा होगी आती आता आते आएगी आएगा मेरा मेरी मेरे मुझे मैं हम हमारा हमारी हर महीने महीना तक "
    "चाहिए चाहता चाहती करना करने करनी देना देनी देने देता देती देते भरना भरनी जाता जाती तारीख दिन साल यह ये वह वो और एक "
    "maybe or approx approximately roughly shayad lagbhag kareeb karib ya शायद लगभग करीब या "
    "please okay ok so well total amount each kal कल"
)

_UNSURE = _words(
    "around about approx approximately roughly maybe perhaps or minus plus shayad lagbhag kareeb karib ya "
    "शायद लगभग करीब या dollar dollars euro euros pound pounds dirham dirhams usd eur gbp aed"
)
_NOT_REAL = _words("if suppose agar maano अगर मानो don't dont cancelled canceled band बंद")
_NO = _words("nahi nahin nahee नहीं नही not never")
_CORRECTION = _words("no nope sorry actually oops nahi nahin नहीं नही माफ")
_LAST_DAY = _words("last end aakhri akhri aakhiri आखिरी आख़िरी अंतिम")

_MONTHLY_RE = re.compile(
    r"(?:\b(?:every|each|per|a)\s+month\b|\bmonthly\b|\b(?:har|prati)\s+(?:mahine|maheene|mahina|month)\b"
    r"|(?:हर|प्रति)\s+(?:महीने|महीना|माह)|मासिक)",
    re.IGNORECASE,
)
_ONCE_RE = re.compile(r"\b(?:one\s+time|once|ek\s+baar|ek\s+hi\s+baar)\b|एक\s+बार", re.IGNORECASE)

_MONTHS: dict[str, int] = {
    word: number
    for number, words in enumerate(
        (
            "january jan janvari जनवरी", "february feb farvari फरवरी फ़रवरी", "march mar मार्च",
            "april apr aprail अप्रैल", "may मई", "june jun जून", "july jul julai जुलाई",
            "august aug agast अगस्त", "september sep sept sitambar सितंबर सितम्बर",
            "october oct aktubar अक्टूबर अक्तूबर", "november nov navambar नवंबर नवम्बर",
            "december dec disambar दिसंबर दिसम्बर",
        ),
        start=1,
    )
    for word in words.split()
}
_ORDINALS: dict[str, int] = {
    "first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5, "sixth": 6, "seventh": 7, "eighth": 8,
    "ninth": 9, "tenth": 10, "fifteenth": 15, "twentieth": 20, "thirtieth": 30,
    "pehli": 1, "pahli": 1, "पहली": 1,
}
_DATE_WORDS = _words("tareekh tarikh tareek taareekh date तारीख तारीख़")
_DAYS = _words("day days din दिन")
_WEEKS = _words("week weeks hafte hafta हफ्ते हफ़्ते")
_MONTH_WORDS = _words("month months mahine maheene mahina महीने महीना माह")
_YEARS = _words("year years saal साल")
_AFTER_ORDINAL = _words("of every ko को")
_IN = _words("in within mein me main में")

# A full stop ends a sentence, but not in "Rs. 500" or "1.5".
_SPLIT_RE = re.compile(
    r"(?:,(?!\d)|;|\n|\||।|(?<!\brs)(?<!\bno)[.?!](?!\d)|\band\b|\bthen\b|\balso\b|\baur\b|\bphir\b|&"
    r"|(?<!\S)(?:और|फिर)(?!\S))",
    re.IGNORECASE,
)
_NUMBER = r"\d+(?:\.\d+)?"
_MULT = "|".join(sorted((re.escape(w) for w in _MULTIPLIERS), key=len, reverse=True))
# "1 lakh 20 hazaar" is one amount.
_CHAIN_RE = re.compile(rf"(?:{_NUMBER}\s*(?:{_MULT})\s+)+{_NUMBER}\s*(?:{_MULT})(?!\w)", re.IGNORECASE)
_PART_RE = re.compile(rf"({_NUMBER})\s*({_MULT})", re.IGNORECASE)
_BHK_RE = re.compile(r"\b\d\s*bhk\b", re.IGNORECASE)
_SYMBOL_RE = re.compile(r"[$€£]|(?<![\w])-\s*(?:₹|rs\.?\s*)?\d", re.IGNORECASE)


def _tokens(text: str) -> list[str]:
    return [t for t in (w.strip(".,!?;:\"'()[]{}₹").lower() for w in text.split()) if t]


def _join_chain(match: re.Match[str]) -> str:
    total, last = Decimal(0), None
    for number, word in _PART_RE.findall(match.group(0)):
        size = _MULTIPLIERS[word.lower()]
        if last is not None and size >= last:
            return match.group(0)  # not one number, so it stays as two and is unclear
        total, last = total + Decimal(number) * size, size
    return f"₹{total.quantize(Decimal('0.01'))}"


# ---------- dates ----------


def _day_number(token: str) -> Optional[int]:
    match = re.fullmatch(r"(\d{1,2})(?:st|nd|rd|th)?", token)
    value = int(match.group(1)) if match else _ORDINALS.get(token) or _UNIT_WORDS.get(token)
    return value if value and 1 <= value <= 31 else None


def _is_ordinal(token: str) -> bool:
    return token in _ORDINALS or bool(re.fullmatch(r"\d{1,2}(?:st|nd|rd|th)", token))


def _add_months(day: date, months: int, keep: Optional[int] = None) -> date:
    index = day.year * 12 + day.month - 1 + months
    year, month = divmod(index, 12)
    return date(year, month + 1, min(keep or day.day, monthrange(year, month + 1)[1]))


def _next_day_of_month(number: int, today: date) -> date:
    here = _add_months(today, 0, number)
    return here if here >= today else _add_months(today, 1, number)


def _named_date(number: int, month: int, year: Optional[int], today: date) -> Optional[date]:
    try:
        if year:
            found = date(year, month, number)
            return found if found >= today else None
        found = date(today.year, month, number)
        return found if found >= today else date(today.year + 1, month, number)
    except ValueError:  # 31 June, or 29 February in a normal year
        return None


def _take_dates(segment: str, today: date) -> tuple[str, list[Optional[date]]]:
    """Return the segment without its date words, and every date said. None marks an unusable date."""
    words = segment.split()
    clean = [(_tokens(w) or [""])[0] for w in words]
    used: set[int] = set()
    dates: list[Optional[date]] = []
    n = len(words)

    def year_at(i: int) -> Optional[int]:
        return int(clean[i]) if i < n and re.fullmatch(r"20\d\d", clean[i]) else None

    i = 0
    while i < n:
        number = _day_number(clean[i])
        following = i + 1 < n and clean[i + 1]
        after = i + 2 if following in ("of", "ki", "की") else i + 1
        if number and after < n and clean[after] in _MONTHS:  # 5 January, 5th of January
            year = year_at(after + 1)
            dates.append(_named_date(number, _MONTHS[clean[after]], year, today))
            end = after + (2 if year else 1)
        elif clean[i] in _MONTHS and i + 1 < n and _day_number(clean[i + 1]) and clean[i] not in ("may", "mar"):
            year = year_at(i + 2)  # January 5
            dates.append(_named_date(_day_number(clean[i + 1]) or 0, _MONTHS[clean[i]], year, today))
            end = i + (3 if year else 2)
        elif number and following in _DATE_WORDS:  # 5 tareekh
            dates.append(_next_day_of_month(number, today))
            end = i + 2
        elif number and following in _YEARS | _MONTH_WORDS | _WEEKS | _DAYS and not _is_ordinal(clean[i]):
            end = i + 2  # "in 6 months", "6 mahine mein". Any other length of time is only skipped.
            if (i and clean[i - 1] in _IN) or (end < n and clean[end] in _IN):
                dates.append(
                    _add_months(today, number * 12) if following in _YEARS
                    else _add_months(today, number) if following in _MONTH_WORDS
                    else today + timedelta(days=number * (7 if following in _WEEKS else 1))
                )
        elif clean[i] in _LAST_DAY and any(w in _MONTH_WORDS | _DAYS for w in clean[i + 1:i + 5]):
            dates.append(_add_months(today, 0, 31))
            end = i + 1 + next(k for k, w in enumerate(clean[i + 1:i + 5]) if w in _MONTH_WORDS | _DAYS) + 1
        elif _is_ordinal(clean[i]) and (  # on the 5th, the first. Not "my first goal".
            clean[i] not in _ORDINALS or i + 1 >= n or clean[i + 1] in _AFTER_ORDINAL
        ):
            dates.append(_next_day_of_month(number or 0, today))
            end = i + 1
        elif clean[i] in ("today", "aaj", "आज"):
            dates.append(today)
            end = i + 1
        elif clean[i] == "tomorrow":  # "kal" can also mean yesterday, so it is left out
            dates.append(today + timedelta(days=1))
            end = i + 1
        elif clean[i] in _MONTHS and clean[i] not in ("may", "mar"):
            dates.append(None)  # "by June" names no day
            end = i + (2 if year_at(i + 1) else 1)
        else:
            i += 1
            continue
        used.update(range(i, min(end, n)))
        i = end
    return " ".join(w for k, w in enumerate(words) if k not in used), dates


# ---------- amounts ----------


def _take_amounts(segment: str) -> tuple[str, list[Optional[int]]]:
    """Return the segment without digits, and every amount said. None marks an unclear one."""
    found: list[Optional[int]] = []
    text = _CLOCK_TIME_RE.sub(" ", _PERCENT_OFF_RE.sub(" ", _BHK_RE.sub(" ", segment)))

    def pair(match: re.Match[str]) -> str:
        found.append(int(match.group(1)) * 100 + int(match.group(2)))
        return " "

    text = _RUPEE_PAISE_PAIR_RE.sub(pair, _CHAIN_RE.sub(_join_chain, text))
    rest, last = [], 0
    for match in _NUMERIC_TOKEN_RE.finditer(text):
        rest += [text[last:match.start()], " "]
        last = match.end()
        prefix, digits, suffix = match.group(1), match.group(2).replace(",", ""), (match.group(3) or "").lower()
        marked = bool(prefix or suffix)
        if not marked and (
            _NON_MONEY_AFTER_RE.match(text[match.end():]) or _NON_MONEY_BEFORE_RE.search(text[:match.start()])
        ):
            continue
        if suffix in _PAISE_WORDS:
            found.append(int(Decimal(digits)) or None)
            continue
        size = 1000 if suffix == "k" else _MULTIPLIERS.get(suffix, 1)
        paise = _rupees_to_paise(Decimal(digits) * size)
        found.append(paise if paise and (marked or paise >= SMALLEST_BARE_PAISE) else None)
    rest.append(text[last:])
    text = "".join(rest)
    for paise, confidence, marked in _extract_word_amounts(text):
        # "two fifty" is a guess, and a lone small number word is often not money.
        clear = confidence > 0.6 and (marked or paise >= SMALLEST_BARE_PAISE)
        found.append(paise if clear else None)
    return text, found


def _only(values: list) -> Optional[object]:
    """The value, when everything said agrees. Two different ones are unclear."""
    return values[0] if values and all(v == values[0] for v in values) else None


def _name(text: str) -> Optional[str]:
    numbers = {*_UNIT_WORDS, *_MULTIPLIERS, *_HALF_WORDS, *_FRACTION_MODIFIERS, *_PAISE_WORDS, *_CURRENCY_WORDS}
    skip = _FILLER | numbers | _NO | _CORRECTION
    words = [w.strip(".,!?;:\"'()[]{}₹") for w in text.split()]
    kept = [w for w in words if len(w) > 1 and w.lower() not in skip]
    if not kept or len(kept) > 4:
        return None
    name = " ".join(kept)[:60]
    return name[0].upper() + name[1:]


# ---------- whole clip ----------


def _kind(tokens: frozenset[str]) -> Optional[str]:
    if tokens & _GOAL:
        return "goal"
    if tokens & _INCOME and not tokens & _PAID_TO_STAFF:
        return "income"
    return "bill" if tokens & _BILL else None


def _segments(text: str) -> list[str]:
    if not text or len(text) > MAX_TRANSCRIPT_CHARS:
        return []
    return [s.strip() for s in _SPLIT_RE.split(_normalize_text(text)) if s and s.strip()]


def _add(items: list[SetupItem], new: SetupItem, correcting: bool) -> None:
    """Join a segment to the item before it, or start a new item."""
    if new.name and not correcting:  # "save 3000 a month for a laptop, the laptop costs 60000"
        at = next((k for k, i in enumerate(items) if (i.kind, (i.name or "").lower()) == (new.kind, new.name.lower())), None)
        if at is not None:
            items.append(items.pop(at))
            new = replace(new, name=None)
    last = items[-1] if items else None
    if last and correcting:
        items[-1] = replace(
            last,
            amount_paise=new.amount_paise or last.amount_paise,
            monthly_paise=new.monthly_paise or last.monthly_paise,
            day=new.day or last.day,
        )
        return
    if last and last.kind == new.kind and (
        new.name is None or new.kind == "income" or (last.name is None and last.amount_paise is None)
    ):
        def merged(field: str):
            old, said = getattr(last, field), getattr(new, field)
            return said if old is None else old if said is None or said == old else None

        items[-1] = SetupItem(
            new.kind, last.name or new.name, merged("amount_paise"), merged("day"),
            merged("monthly_paise"), last.repeats or new.repeats,
        )
        return
    items.append(new)


def parse_setup(text: str, today: date) -> list[SetupItem]:
    """Read one clip. `today` is the date in India."""
    items: list[SetupItem] = []
    correcting = False
    for segment in _segments(text):
        tokens = frozenset(_tokens(segment))
        if tokens <= _CORRECTION:
            correcting = bool(items)
            continue
        first = _tokens(segment)[0]
        correcting = correcting or (first in _CORRECTION and bool(items))
        kind = _kind(tokens)
        if tokens & _NOT_REAL or (tokens & _NO and first not in _CORRECTION and not re.search(r"\d", segment)):
            correcting = False
            continue
        if kind is None and not items:
            continue
        monthly = bool(_MONTHLY_RE.search(segment))
        rest, days = _take_dates(_MONTHLY_RE.sub(" ", segment), today)
        rest, amounts = _take_amounts(rest)
        amount = _only(amounts)
        if tokens & _UNSURE or _SYMBOL_RE.search(segment) or (tokens & _NO and not correcting):
            amount = None
        kind = kind or items[-1].kind
        name = _name(rest) if kind != "income" else None
        saving = kind == "goal" and monthly
        new = SetupItem(
            kind, name, None if saving else amount, _only(days), amount if saving else None,
            ("monthly" if monthly else "once" if _ONCE_RE.search(segment) else None) if kind == "bill" else None,
        )
        if _kind(tokens) is None and name and amount is None and not saving:
            continue  # other talk, with no amount and no known word
        if first in _CORRECTION and not amounts and not days:
            correcting = False  # "no rent"
            continue
        _add(items, new, correcting and (name is None or kind == "income"))
        correcting = False
    said = [i for i in items if i.name or i.amount_paise or i.day or i.monthly_paise]
    kept: list[SetupItem] = []
    for kind, most in (("income", 1), ("bill", MAX_ITEMS), ("goal", MAX_ITEMS)):
        kept += [i for i in said if i.kind == kind][:most]
    return kept


def agreed_setup(text: str, transcript: str, today: date) -> list[SetupItem]:
    """Keep an amount or a date only if it is also in the word-for-word transcript.

    `text` was tidied by a model, so a number that appears only there may be invented.
    """
    amounts: set[int] = set()
    days: set[date] = set()
    for segment in _segments(transcript):
        rest, found = _take_dates(_MONTHLY_RE.sub(" ", segment), today)
        days.update(d for d in found if d)
        amounts.update(a for a in _take_amounts(rest)[1] if a)
    return [
        replace(
            item,
            amount_paise=item.amount_paise if item.amount_paise in amounts else None,
            monthly_paise=item.monthly_paise if item.monthly_paise in amounts else None,
            day=item.day if item.day in days else None,
        )
        for item in parse_setup(text, today)
    ]
