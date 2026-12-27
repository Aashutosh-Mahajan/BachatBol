"""Read-only tool schemas for Sarvam 105B tool calling + strict dispatcher.

Security invariant: money amounts (`price_paise`) and `essential` are NEVER
trusted from the model's tool arguments. Code parses the price directly from
the user's question (integer paise) and defaults `essential` to False unless
the model sends a real boolean True AND the question mentions an essential item.
"""
from __future__ import annotations

from decimal import Decimal, InvalidOperation
import re
from typing import Any, Optional
import unicodedata

from contracts.models import Language

from .state import TeamBackend

ALLOWED_TEAM_TOOLS: frozenset[str] = frozenset({
    "get_safe_to_spend",
    "check_affordability",
    "get_forecast",
    "get_leaks",
})

READ_ONLY_TOOL_SCHEMAS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "get_safe_to_spend",
            "description": "Read the user's safe-to-spend amount today and breakdown.",
            "parameters": {"type": "object", "properties": {}, "additionalProperties": False},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "check_affordability",
            "description": "Run the Buy or Wait solver for a purchase mentioned in the question. Code parses the price from the user's text.",
            "parameters": {
                "type": "object",
                "properties": {
                    "item": {"type": "string", "minLength": 1, "maxLength": 120},
                    "essential": {"type": "boolean"},
                },
                "required": ["item"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_forecast",
            "description": "Get the 30-day cash forecast, optionally comparing a purchase mentioned in the question.",
            "parameters": {
                "type": "object",
                "properties": {
                    "item": {"type": "string", "minLength": 1, "maxLength": 120},
                    "purchase_date": {"type": "string"},
                },
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_leaks",
            "description": "Find recurring money leaks backed by real payment evidence.",
            "parameters": {"type": "object", "properties": {}, "additionalProperties": False},
        },
    },
]

# "₹2 லட்சம்" is two lakh, not two rupees. These words take endings, so only their start is listed.
_INDIC_MULTIPLIERS: dict[str, int] = {
    unicodedata.normalize("NFC", word): value
    for value, words in {
        100: "நூறு నూరు వంద ನೂರು നൂറ് સો ਸੌ ଶହ",
        1000: "ஆயிர হাজার వేల వెయ్యి ಸಾವಿರ ആയിര हजार હજાર ਹਜ਼ਾਰ ਹਜਾਰ ହଜାର",
        100_000: "லட்ச இலட்ச লাখ লক্ষ లక్ష ಲಕ್ಷ ലക്ഷ लाख લાખ ਲੱਖ ଲକ୍ଷ",
        10_000_000: "கோடி কোটি కోటి కోట్ల ಕೋಟಿ കോടി कोटी કરોડ ਕਰੋੜ କୋଟି",
    }.items()
    for word in words.split()
}

_PRICE_RE = re.compile(
    r"(?<![A-Za-z0-9\u0900-\u0963])"
    r"([₹]|(?<![A-Za-z])(?:rs\.?|inr)\s*)?"
    r"(\d{1,3}(?:,\d{2,3})+(?:\.\d{1,2})?|\d+(?:\.\d{1,2})?)"
    r"(?:\s*(k|hundred|thousand|hazaar|hazar|lakh|lakhs|crore|crores|sau|हज़ार|हजार|लाख|करोड़|करोड|सौ)(?![\w\u0900-\u0963])"
    rf"|\s*(?P<indic>{'|'.join(_INDIC_MULTIPLIERS)})[^\s\d.,?!]*)?"
    r"(?:\s*(rs\.?|inr|rupees?|rupaye|rupaya|रुपये|रुपया|रुपए)(?![\w\u0900-\u0963]))?"
    r"(?![A-Za-z0-9\u0900-\u0963])",
    re.IGNORECASE,
)

_MULT_MAP: dict[str, int] = {
    "k": 1000, "hundred": 100, "thousand": 1000, "hazaar": 1000, "hazar": 1000, "हज़ार": 1000, "हजार": 1000,
    "sau": 100, "सौ": 100,
    "lakh": 100_000, "lakhs": 100_000, "लाख": 100_000,
    "crore": 10_000_000, "crores": 10_000_000, "करोड़": 10_000_000, "करोड": 10_000_000,
}

_FOREIGN_OR_SIGN_BEFORE_RE = re.compile(
    r"(?:[\$€£\-]|\b(?:usd|eur|gbp|dollars?|euros?|pounds?|minus|negative)\s*|(?:माइनस|ऋणात्मक)\s*)$",
    re.IGNORECASE,
)
_NON_PRICE_BEFORE_RE = re.compile(
    r"\b(?:iphone|ipad|pixel|galaxy|oneplus|redmi|mi|note|series|model|version|size|room|bus|sector|platform)"
    r"(?:\s+[A-Za-z]{1,8}){0,2}\s*$",
    re.IGNORECASE,
)
_YEAR_BEFORE_RE = re.compile(r"\b(?:in|by|from|since|until|before|after)\s*$", re.IGNORECASE)
_PRICE_CUE_BEFORE_RE = re.compile(
    r"(?:\b(?:for|at|costs?|priced?\s+at|worth)\s*|@\s*)$",
    re.IGNORECASE,
)
_NON_PRICE_AFTER_RE = re.compile(
    r"^\s*(?:%|percent|pct|off|"
    r"inch|inches|in|cm|mm|m|km|kg|kgs|g|gm|gms|gram|grams|ml|l|litre|litres|liter|liters|gb|tb|mb|hz|mah|"
    r"w|watt|watts|kw|cc|hp|ton|tons|volt|volts|amp|amps|rpm|btu|px|fps|"
    r"day|days|week|weeks|month|months|year|years|hr|hrs|hour|hours|min|mins|am|pm|"
    r"installment|installments|emi|emis|people|persons|tickets?|दिन|महीने|साल|"
    r"usd|eur|gbp|dollars?|euros?|pounds?|"
    r"jan|january|feb|february|mar|march|apr|april|may|jun|june|jul|july|aug|august|"
    r"sep|sept|september|oct|october|nov|november|dec|december|"
    r"जनवरी|फ़रवरी|फरवरी|मार्च|अप्रैल|मई|जून|जुलाई|अगस्त|सितंबर|अक्टूबर|नवंबर|दिसंबर)\b",
    re.IGNORECASE,
)

_ESSENTIAL_WORDS: frozenset[str] = frozenset({
    "essential", "essentials", "grocery", "groceries", "milk", "bread", "rice", "atta",
    "dal", "vegetables", "veggies", "sabzi", "sabji", "medicine", "medicines", "pharmacy",
    "doctor", "hospital", "bill", "electricity", "water", "rent", "school",
    "ज़रूरी", "किराना", "राशन", "दूध", "सब्जी", "सब्ज़ी", "दवाई", "दवा", "डॉक्टर", "अस्पताल", "किराया", "बिल",
})


def _normalize_digits(text: str) -> str:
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


def extract_price_from_question(question: str) -> Optional[int]:
    """Extract a single purchase price in integer paise from user text (never from model).

    Rule:
    - A number is *marked* if it has a rupee mark (₹, Rs, INR, rupees, रुपये) or
      a multiplier (k, hundred, sau, hazaar, lakh, crore). If any marked number
      exists, unmarked numbers are ignored.
    - An *unmarked* number counts only if it is the sole number in the question,
      is at least Rs 100 (10,000 paise), does not touch a letter, and is not
      preceded by a foreign currency/minus sign or followed by a unit, month,
      percent, or foreign currency.
    - Otherwise returns None so the system asks instead of guessing.
    """
    normalized = _normalize_digits(question)
    if len(normalized) > 1000:
        return None
    # Reject explicit negative/foreign-currency marked numbers early in per-match check.
    marked: list[int] = []
    unmarked: list[int] = []
    total_numbers = 0

    for m in _PRICE_RE.finditer(normalized):
        prefix = m.group(1) or ""
        raw_num = m.group(2).replace(",", "")
        mult_word = (m.group(3) or m.group("indic") or "").lower()
        curr_word = (m.group(5) or "").lower()
        before = normalized[: m.start()]
        after = normalized[m.end() :]
        total_numbers += 1

        # Foreign currency or negative sign right before number -> never INR price
        if _FOREIGN_OR_SIGN_BEFORE_RE.search(before):
            continue

        try:
            val = Decimal(raw_num)
            mult = _MULT_MAP.get(mult_word) or _INDIC_MULTIPLIERS.get(mult_word, 1)
            paise = int((val * mult * 100).quantize(Decimal("1")))
        except (InvalidOperation, OverflowError, ValueError):
            continue
        if paise <= 0 or paise > 2**53 - 1:
            continue

        is_marked = bool(prefix or mult_word or curr_word)
        if is_marked:
            marked.append(paise)
            continue

        # Unmarked guardrails
        if paise < 10_000:  # < Rs 100
            continue
        if _NON_PRICE_BEFORE_RE.search(before):
            continue
        if _NON_PRICE_AFTER_RE.match(after):
            continue
        if _YEAR_BEFORE_RE.search(before) and 1900 <= val <= 2100 and val == int(val):
            continue
        if _PRICE_CUE_BEFORE_RE.search(before):
            marked.append(paise)
            continue
        unmarked.append(paise)

    if marked:
        unique_marked = set(marked)
        return marked[0] if len(unique_marked) == 1 else None
    if total_numbers == 1 and len(unmarked) == 1:
        return unmarked[0]
    return None


def read_price_reply(reply: str) -> Optional[int]:
    """The price in a short reply such as "18,000". Anything unclear is None, never a guess."""
    text = _normalize_digits(reply).strip()
    bare = re.fullmatch(r"\d[\d,]*(?:\.\d{1,2})?\s*(?:/-)?", text)
    return extract_price_from_question(f"₹{text.removesuffix('/-')}" if bare else text)


def question_mentions_essential(question: str) -> bool:
    lower = (question or "").lower()
    if "not essential" in lower or "non-essential" in lower or "non essential" in lower:
        return False
    tokens = {t.lower().strip(".,!?;:\"'()") for t in re.split(r"[\s,.;:!?()\[\]{}\"']+", question or "") if t.strip()}
    return bool(tokens & _ESSENTIAL_WORDS)


def invoke_team_tool(
    backend: TeamBackend,
    tool_name: str,
    args: dict[str, Any],
    *,
    user_id: str,
    lang: Language,
    question: str,
    price_paise: Optional[int] = None,
    asked_essential: bool = False,
) -> tuple[str, Any]:
    """Dispatch ONLY allowlisted read-only tools using code-verified arguments.

    price_paise and asked_essential come from code that read the person's own words earlier.
    """
    if tool_name not in ALLOWED_TEAM_TOOLS:
        raise PermissionError(f"Tool '{tool_name}' is not allowed")

    if tool_name == "get_safe_to_spend":
        return "safe_to_spend", backend.get_safe_to_spend(user_id, lang)

    if tool_name == "check_affordability":
        item = str(args.get("item") or "item").strip()[:120] or "item"
        # ALWAYS derive price from user question, NEVER from model args.
        code_price = price_paise or extract_price_from_question(question)
        if code_price is None:
            raise ValueError("missing_price_in_question")
        # Accept only real boolean True AND question mentioning an essential item.
        essential = (args.get("essential") is True) and (
            asked_essential or question_mentions_essential(question)
        )
        return "affordability", backend.check_affordability(
            user_id,
            item=item,
            price_paise=code_price,
            essential=essential,
            lang=lang,
        )

    if tool_name == "get_forecast":
        item_opt: Optional[str] = (
            str(args["item"]).strip()[:120]
            if isinstance(args.get("item"), str) and args["item"].strip()
            else None
        )
        # Only pass a purchase comparison when code verified the price in the question.
        # Drop unchecked purchase_date from the model.
        code_price = extract_price_from_question(question) if item_opt else None
        if item_opt and code_price is not None:
            return "forecast", backend.get_forecast(
                user_id,
                lang=lang,
                item=item_opt,
                price_paise=code_price,
                purchase_date=None,
            )
        return "forecast", backend.get_forecast(user_id, lang=lang)

    return "leaks", backend.get_leaks(user_id, lang)
