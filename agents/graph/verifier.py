"""Two-stage zero-number verifier and prompt-injection wrapper.

Per plan section 4 ("Numbers in AI text"):
- Verdict lines are prewritten sentences filled by Python.
- Optional AI coach advice MUST contain NO numbers, dates, amounts,
  percentages, currency markers, placeholders, or verdict contradictions.
- Verified before translation (Stage 1) and after translation (Stage 2).
  If either fails, the coach note is dropped and the verdict line still ships.
"""
from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Optional
import unicodedata

# Currency symbols/words and percentage markers
_PERCENT_RE = re.compile(r"(%|percent|percentage|प्रतिशत|फ़ीसदी|फीसदी)", re.IGNORECASE)
_CURRENCY_RE = re.compile(
    r"(₹|\brs\.?\b|\binr\b|\brupees?\b|\bpaise\b|\bpaisa\b|रुपये|रुपया|रुपए|पैसे|पैसा)",
    re.IGNORECASE,
)
_PLACEHOLDER_RE = re.compile(r"\{[^{}]*\}")

# Dates and month names (English + Hindi)
_DATE_TOKEN_RE = re.compile(
    r"\b("
    r"jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|"
    r"jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?"
    r")\b",
    re.IGNORECASE,
)
_DATE_HI_TERMS = (
    "जनवरी", "फ़रवरी", "फरवरी", "मार्च", "अप्रैल", "मई", "जून",
    "जुलाई", "अगस्त", "सितंबर", "अक्टूबर", "नवंबर", "दिसंबर",
)

# Spelled-out numbers (English + Hinglish/romanised Hindi)
_SPELLED_EN_HI_RE = re.compile(
    r"\b("
    r"zero|one|two|three|four|five|six|seven|eight|nine|ten|"
    r"eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|"
    r"twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|"
    r"hundred|thousand|lakh|lakhs|crore|crores|million|billion|half|quarter|"
    r"ek|do|teen|char|chaar|paanch|panch|chhe|saat|aath|nau|das|"
    r"sau|dhai|dedh|hazaar|hazar|lakh|karod|karor"
    r")\b",
    re.IGNORECASE,
)

# Devanagari spelled-out numbers (post-translation catch)
_SPELLED_HI_TERMS = (
    "शून्य", "एक", "दो", "तीन", "चार", "पाँच", "पांच", "छह", "सात", "आठ", "नौ", "दस",
    "बीस", "तीस", "चालीस", "पचास", "सौ", "ढाई", "डेढ़", "डेढ", "हज़ार", "हजार",
    "लाख", "करोड़", "करोड", "आधा", "आधे",
)

# Contradiction checks (EN strict; HI best-effort per plan section 4)
_BUY_PHRASES_EN = re.compile(
    r"\b(go ahead|buy it|purchase it|you can buy|yes, buy|order it now|get it now)\b",
    re.IGNORECASE,
)
_SKIP_WAIT_PHRASES_EN = re.compile(
    r"\b(skip it|do not buy|don't buy|hold off|wait before buying|avoid buying)\b",
    re.IGNORECASE,
)
_BUY_PHRASES_HI = ("ले लीजिए", "खरीद लीजिए", "अभी खरीदें", "हाँ खरीद")


@dataclass(frozen=True)
class VerificationResult:
    ok: bool
    reason: Optional[str] = None


def wrap_untrusted_data(text: str) -> str:
    """Wrap untrusted notification/doc/user text so it stays data, not instructions."""
    safe = (text or "").replace("</data>", "&lt;/data&gt;").replace("<data>", "&lt;data&gt;")
    return f"<data>{safe}</data>"


def _contains_any_digit(text: str) -> bool:
    """Detect ASCII and all Indic-script digits using unicodedata.digit."""
    for ch in text:
        try:
            unicodedata.digit(ch)
            return True
        except ValueError:
            continue
    return False


def _strip_lakh_commas(text: str) -> str:
    return text.replace(",", "")


def _check_common_forbidden(text: str, *, include_hindi_lexicon: bool) -> Optional[str]:
    if not text or not text.strip():
        return "empty"
    if _PLACEHOLDER_RE.search(text):
        return "placeholder_forbidden"
    normalized = _strip_lakh_commas(text)
    if _contains_any_digit(normalized):
        return "digit_forbidden"
    if _PERCENT_RE.search(normalized):
        return "percent_forbidden"
    if _CURRENCY_RE.search(normalized):
        return "currency_forbidden"
    if _DATE_TOKEN_RE.search(normalized):
        return "date_forbidden"
    if _SPELLED_EN_HI_RE.search(normalized):
        return "spelled_number_forbidden"
    if include_hindi_lexicon:
        for term in _DATE_HI_TERMS:
            if term in normalized:
                return "date_forbidden"
        for term in _SPELLED_HI_TERMS:
            if term in normalized:
                return "spelled_number_forbidden"
    return None


def verify_coach_note_en(text: str, verdict: Optional[str]) -> VerificationResult:
    """Stage 1 verifier: English coach advice before translation."""
    reason = _check_common_forbidden(text, include_hindi_lexicon=False)
    if reason is not None:
        return VerificationResult(ok=False, reason=reason)
    if verdict in ("SKIP", "WAIT", "ASK") and _BUY_PHRASES_EN.search(text):
        return VerificationResult(ok=False, reason="contradicts_verdict")
    if verdict == "BUY" and _SKIP_WAIT_PHRASES_EN.search(text):
        return VerificationResult(ok=False, reason="contradicts_verdict")
    return VerificationResult(ok=True)


def verify_coach_note_local(
    text: str,
    lang: str,
    verdict: Optional[str],
) -> VerificationResult:
    """Stage 2 verifier: localized coach advice after translation, before TTS.

    Number/date/currency checks are strict across all Indic scripts.
    Translated verdict-contradiction checks are explicitly best-effort.
    """
    _ = lang
    reason = _check_common_forbidden(text, include_hindi_lexicon=True)
    if reason is not None:
        return VerificationResult(ok=False, reason=reason)
    if verdict in ("SKIP", "WAIT", "ASK"):
        for phrase in _BUY_PHRASES_HI:
            if phrase in text:
                return VerificationResult(ok=False, reason="contradicts_verdict")
        if _BUY_PHRASES_EN.search(text):
            return VerificationResult(ok=False, reason="contradicts_verdict")
    return VerificationResult(ok=True)
