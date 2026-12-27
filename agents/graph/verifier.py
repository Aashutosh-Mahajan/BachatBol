"""Two-stage zero-number verifier and prompt-injection wrapper.

Per plan section 4 ("Numbers in AI text"):
- Verdict lines come from the API's prewritten `reply_text` / `message_text`.
- Optional AI coach advice MUST contain NO numbers (ASCII, Indic, fractions via
  unicodedata.numeric), dates/weekdays/months, amounts, percentages, currency
  markers, placeholders, or verdict contradictions.
- Whole-word matching avoids false positives inside English/Hindi words.
- Stage 2 drops advice for any language without its own reviewed word list
  (currently only `en-IN` and `hi-IN`).
"""
from __future__ import annotations

from dataclasses import dataclass
import html
import re
from typing import Optional
import unicodedata

# Languages with a maintained number/date word list for Stage 2 verification.
# Languages whose number, date and advice words are listed here. Advice in any other language is
# translated back to English and checked there.
WORD_LIST_LANGUAGES: frozenset[str] = frozenset({"en-IN", "hi-IN"})

_SPLIT_RE = re.compile(r"[\s।,.;:!?()\[\]{}\"'/\\–—\-|]+")
_PLACEHOLDER_RE = re.compile(r"\{[^{}]*\}")
_PERCENT_SYMBOL_RE = re.compile(r"%")
_CURRENCY_SYMBOL_RE = re.compile(r"₹")

# English whole-word forbidden sets (ambiguous do/may/one/char/mar omitted).
_EN_CURRENCY_WORDS: frozenset[str] = frozenset({
    "rs", "inr", "rupee", "rupees", "paise", "paisa", "percent", "percentage",
})
_EN_DATE_WORDS: frozenset[str] = frozenset({
    "jan", "january", "feb", "february", "march", "apr", "april",
    "jun", "june", "jul", "july", "aug", "august", "sep", "sept", "september",
    "oct", "october", "nov", "november", "dec", "december",
    "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday",
    "tomorrow", "yesterday",
})
_EN_NUMBER_WORDS: frozenset[str] = frozenset({
    "zero", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten",
    "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen",
    "eighteen", "nineteen", "twenty", "thirty", "forty", "fifty", "sixty", "seventy",
    "eighty", "ninety", "hundred", "thousand", "lakh", "lakhs", "crore", "crores",
    "million", "billion", "half", "quarter", "dozen",
    "third", "thirds", "fourth", "fourths", "fifth", "fifths", "tenth", "tenths",
    # Hinglish / romanised Hindi number words (ambiguous "do"/"char" omitted)
    "ek", "teen", "chaar", "paanch", "panch", "chhe", "saat", "aath", "nau", "das",
    "sau", "dhai", "dedh", "hazaar", "hazar", "karod", "karor",
})

# Hindi whole-word forbidden sets (NFC-normalized at module load and check time).
def _nfc_set(words: list[str]) -> frozenset[str]:
    return frozenset(unicodedata.normalize("NFC", w) for w in words)


_HI_CURRENCY_WORDS = _nfc_set([
    "रुपये", "रुपया", "रुपए", "प्रतिशत", "फ़ीसदी", "फीसदी",
])
_HI_DATE_WORDS = _nfc_set([
    "जनवरी", "फ़रवरी", "फरवरी", "मार्च", "अप्रैल", "मई", "जून",
    "जुलाई", "अगस्त", "सितंबर", "अक्टूबर", "नवंबर", "दिसंबर",
    "सोमवार", "मंगलवार", "बुधवार", "गुरुवार", "शुक्रवार", "शनिवार", "रविवार",
    "कल", "परसों", "परसो",
])
_HI_NUMBER_WORDS = _nfc_set([
    "शून्य", "दो", "तीन", "चार", "पाँच", "पांच", "छह", "सात", "आठ", "नौ", "दस",
    "ग्यारह", "बारह", "तेरह", "चौदह", "पंद्रह", "सोलह", "सत्रह", "अठारह", "उन्नीस",
    "बीस", "पच्चीस", "तीस", "पैंतीस", "चालीस", "पचास", "साठ", "सत्तर", "अस्सी", "नब्बे",
    "सौ", "ढाई", "डेढ़", "डेढ", "हज़ार", "हजार", "लाख", "करोड़", "करोड", "आधा", "आधे", "दर्जन",
])

# Contextual date phrases (keeps harmless modal "may" like "This may be worth waiting on").
_CONTEXTUAL_DATE_EN_RE = re.compile(
    r"\b("
    r"(?:[Ii]n|[Bb]y|[Uu]ntil|[Tt]ill|[Bb]efore|[Aa]fter|[Dd]uring|[Nn]ext|[Ll]ast|[Tt]his)\s+May|"
    r"(?:[Ii]n|[Bb]y|[Uu]ntil|[Tt]ill|[Bb]efore|[Aa]fter|[Dd]uring)\s+may|"
    r"(?:[Nn]ext|[Ll]ast|[Tt]his)\s+(?:[Ww]eek|[Mm]onth|[Yy]ear|[Ww]eekend)"
    r")\b"
)
_CONTEXTUAL_DATE_HI_TERMS = _nfc_set([
    "अगले हफ्ते", "अगले हफ़्ते", "अगले महीने", "अगले साल",
    "इस हफ्ते", "इस हफ़्ते", "इस महीने", "पिछले हफ्ते", "पिछले हफ़्ते", "पिछले महीने",
])

# Contradiction checks (EN strict; HI best-effort per plan section 4)
_BUY_PHRASES_EN = re.compile(
    r"\b("
    r"go ahead|buy it|buy this|purchase it|purchase this|you can buy|"
    r"you should buy|should get it|worth buying|grab this deal|grab it|"
    r"yes,?\s*buy|order it now|get it now|go buy"
    r")\b",
    re.IGNORECASE,
)
_SKIP_WAIT_PHRASES_EN = re.compile(
    r"\b("
    r"skip it|skip this(?:\s+purchase)?|do not buy|don't buy|"
    r"hold off|wait before buying|wait until|avoid buying"
    r")\b",
    re.IGNORECASE,
)
_BUY_PHRASES_HI = ("ले लीजिए", "खरीद लीजिए", "अभी खरीदें", "हाँ खरीद", "खरीदना चाहिए")
_SKIP_WAIT_PHRASES_HI = (
    "मत खरीद", "न खरीदें", "न खरीदिए", "अभी रुकिए", "अभी रहने दीजिए",
    "खरीदने से बचें", "रुककर लें",
)


@dataclass(frozen=True)
class VerificationResult:
    ok: bool
    reason: Optional[str] = None


def wrap_untrusted_data(text: str) -> str:
    """Wrap untrusted text in <data>...</data>, escaping every &, <, and >."""
    return f"<data>{html.escape(text or '', quote=False)}</data>"


def _contains_any_numeric(text: str) -> bool:
    """Detect ASCII digits, Indic digits, and Unicode numeric chars (½, ¼, ②, etc.)."""
    for ch in text:
        try:
            unicodedata.numeric(ch)
            return True
        except ValueError:
            continue
    return False


def _tokenize(text: str) -> list[str]:
    return [tok for tok in _SPLIT_RE.split(text) if tok]


def _check_common_forbidden(text: str, *, include_hindi_lexicon: bool) -> Optional[str]:
    if not text or not text.strip():
        return "empty"
    normalized = unicodedata.normalize("NFC", text)
    if _PLACEHOLDER_RE.search(normalized):
        return "placeholder_forbidden"
    if _contains_any_numeric(normalized):
        return "digit_forbidden"
    if _PERCENT_SYMBOL_RE.search(normalized):
        return "percent_forbidden"
    if _CURRENCY_SYMBOL_RE.search(normalized):
        return "currency_forbidden"
    if _CONTEXTUAL_DATE_EN_RE.search(normalized):
        return "date_forbidden"
    if include_hindi_lexicon and any(phrase in normalized for phrase in _CONTEXTUAL_DATE_HI_TERMS):
        return "date_forbidden"

    for raw_tok in _tokenize(normalized):
        tok_lower = raw_tok.lower().rstrip(".")
        if tok_lower in _EN_CURRENCY_WORDS:
            return "currency_forbidden"
        if tok_lower in _EN_DATE_WORDS:
            return "date_forbidden"
        if tok_lower in _EN_NUMBER_WORDS:
            return "spelled_number_forbidden"
        if include_hindi_lexicon:
            if raw_tok in _HI_CURRENCY_WORDS:
                return "currency_forbidden"
            if raw_tok in _HI_DATE_WORDS:
                return "date_forbidden"
            if raw_tok in _HI_NUMBER_WORDS:
                return "spelled_number_forbidden"
    return None


def _normalize_text(text: str) -> str:
    return unicodedata.normalize("NFC", text).replace("\u2019", "'").replace("\u2018", "'")


def verify_coach_note_en(text: str, verdict: Optional[str]) -> VerificationResult:
    """Stage 1 verifier: English coach advice before translation."""
    normalized = _normalize_text(text or "")
    reason = _check_common_forbidden(normalized, include_hindi_lexicon=False)
    if reason is not None:
        return VerificationResult(ok=False, reason=reason)
    # Without an explicit verdict, block BOTH buy and skip/wait recommendation phrases.
    if verdict in ("SKIP", "WAIT", "ASK", None) and _BUY_PHRASES_EN.search(normalized):
        return VerificationResult(ok=False, reason="contradicts_verdict")
    if verdict in ("BUY", None) and _SKIP_WAIT_PHRASES_EN.search(normalized):
        return VerificationResult(ok=False, reason="contradicts_verdict")
    return VerificationResult(ok=True)


def verify_coach_note_local(
    text: str,
    lang: str,
    verdict: Optional[str],
    back_translation: Optional[str] = None,
) -> VerificationResult:
    """Stage 2 verifier: localized coach advice after translation, before TTS.

    A language without its own word list (all but `en-IN` and `hi-IN`) also needs the advice
    translated back to English. Without that, the advice is dropped.
    """
    normalized = _normalize_text(text or "")
    if lang not in WORD_LIST_LANGUAGES:
        if back_translation is None:
            return VerificationResult(ok=False, reason="unsupported_advice_language")
        reason = _check_common_forbidden(normalized, include_hindi_lexicon=False)
        if reason is not None:
            return VerificationResult(ok=False, reason=reason)
        return verify_coach_note_en(back_translation, verdict)
    reason = _check_common_forbidden(normalized, include_hindi_lexicon=(lang == "hi-IN"))
    if reason is not None:
        return VerificationResult(ok=False, reason=reason)
    if verdict in ("SKIP", "WAIT", "ASK", None):
        if any(phrase in normalized for phrase in _BUY_PHRASES_HI):
            return VerificationResult(ok=False, reason="contradicts_verdict")
        if _BUY_PHRASES_EN.search(normalized):
            return VerificationResult(ok=False, reason="contradicts_verdict")
    if verdict in ("BUY", None):
        if any(phrase in normalized for phrase in _SKIP_WAIT_PHRASES_HI):
            return VerificationResult(ok=False, reason="contradicts_verdict")
        if _SKIP_WAIT_PHRASES_EN.search(normalized):
            return VerificationResult(ok=False, reason="contradicts_verdict")
    return VerificationResult(ok=True)
