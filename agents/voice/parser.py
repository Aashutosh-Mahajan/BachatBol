"""Plain-Python spoken-expense parser for BachatBol (zero LLM).

Turns a Saaras transcript (English, Hindi script, or Hinglish/code-mixed) into
zero or more `ParsedSpend` records using integer paise only.

Edge cases handled (E3):
- Silence, empty text, or utterances with no amount -> []
- Hypothetical / planning / question utterances ("if I buy...", "can I buy...",
  "agar main...", "अगर मैं...") -> []
- Self-corrections ("no, 300 not 200", "nahi 300", "नहीं 300") -> keeps 300
- Compound Hindi/Hinglish numbers ("dhai sau", "dedh sau", "saadhe teen sau",
  "sawa do sau", "paune do sau", "ढाई सौ", "डेढ़ सौ", "दो सौ पचास", "तीन हज़ार")
- Suffix multipliers ("1.5k", "2k", "1.25 lakh"), lakh commas ("1,25,000"),
  currency markers (Rs, INR, ₹, रुपये), and Indic digits across all 9 scripts
- Multiple expenses in one sentence ("chai 30 and auto 90", "चाय 20 और ऑटो 80")
- Unsure/missing merchant -> merchant=None and lower confidence (never guesses)
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
import re
from typing import Optional
import unicodedata

MAX_PAISE = 2**53 - 1

@dataclass(frozen=True)
class ParsedSpend:
    amount_paise: int
    merchant: Optional[str]
    category: str
    confidence: float
    raw_segment: str


# ---------- Hypothetical / non-spend guard ----------

_HYPOTHETICAL_RE = re.compile(
    r"\b("
    r"if\s+i|what\s+if|can\s+i\s+(?:buy|afford|spend)|should\s+i\s+(?:buy|spend)|"
    r"could\s+i\s+(?:buy|afford)|thinking\s+(?:of|about)\s+buying|suppose\s+i|"
    r"planning\s+to\s+buy|want\s+to\s+buy|maybe\s+buy|agar\s+main|kya\s+main|"
    r"maan\s+lo|soch\s+raha"
    r")\b",
    re.IGNORECASE,
)

_HYPOTHETICAL_HI_TERMS = (
    "अगर मैं",
    "अगर मैंने",
    "क्या मैं",
    "मान लो",
    "सोच रहा",
    "सोच रही",
    "ले सकता",
    "ले सकती",
    "खरीद सकता",
    "खरीद सकती",
)

# ---------- Category keyword mapping ----------

_CATEGORY_KEYWORDS: list[tuple[str, tuple[str, ...]]] = [
    ("food", (
        "chai", "tea", "coffee", "breakfast", "lunch", "dinner", "snack", "snacks",
        "swiggy", "zomato", "restaurant", "cafe", "pizza", "burger", "biryani", "dosa",
        "samosa", "food", "meal", "canteen", "maggi", "juice",
        "चाय", "कॉफी", "नाश्ता", "खाना", "लंच", "डिनर", "समोसा", "रेस्टोरेंट", "कैंटीन", "जूस",
    )),
    ("groceries", (
        "milk", "bread", "eggs", "vegetables", "veggies", "fruits", "grocery", "groceries",
        "sabzi", "sabji", "kirana", "blinkit", "zepto", "instamart", "dmart", "bigbasket",
        "paneer", "rice", "atta", "dal", "oil", "sugar", "doodh", "dudh",
        "दूध", "ब्रेड", "सब्जी", "सब्ज़ी", "फल", "किराना", "राशन", "आटा", "दाल", "चावल", "पनीर",
    )),
    ("travel", (
        "auto", "rickshaw", "cab", "taxi", "uber", "ola", "rapido", "metro", "bus",
        "train", "flight", "ticket", "petrol", "diesel", "fuel", "toll", "parking",
        "ऑटो", "रिक्शा", "कैब", "टैक्सी", "मेट्रो", "बस", "ट्रेन", "टिकट", "पेट्रोल", "डीज़ल", "पार्किंग",
    )),
    ("bills", (
        "electricity", "electric", "power", "water", "gas", "cylinder", "wifi", "broadband",
        "internet", "recharge", "mobile", "phone bill", "bill", "bijli",
        "बिजली", "पानी", "गैस", "सिलेंडर", "रिचार्ज", "बिल", "इंटरनेट", "वाईफाई",
    )),
    ("rent", (
        "rent", "kiraya", "landlord", "किराया", "रूम रेंट",
    )),
    ("health", (
        "medicine", "medicines", "pharmacy", "doctor", "hospital", "clinic", "chemist",
        "tablet", "dawai", "dawa", "apollo",
        "दवाई", "दवा", "डॉक्टर", "अस्पताल", "मेडिकल", "फार्मेसी",
    )),
    ("education", (
        "book", "books", "course", "fees", "fee", "tuition", "class", "college", "school",
        "stationery", "pen", "notebook",
        "किताब", "फीस", "ट्यूशन", "कोर्स", "कॉलेज", "स्कूल", "पेन",
    )),
    ("entertainment", (
        "movie", "cinema", "pvr", "inox", "concert", "game", "netflix", "spotify",
        "hotstar", "prime", "subscription",
        "मूवी", "सिनेमा", "फिल्म", "फ़िल्म", "टिकट", "सब्सक्रिप्शन",
    )),
    ("shopping", (
        "shirt", "shoes", "clothes", "jeans", "bag", "headphones", "earphones", "phone",
        "amazon", "flipkart", "myntra", "shopping", "watch", "gift",
        "जूते", "कपड़े", "शर्ट", "बैग", "हेडफोन", "फोन", "फ़ोन", "गिफ्ट", "शॉपिंग",
    )),
    ("transfer", (
        "transfer", "sent to", "upi to", "paid to", "transferred",
    )),
]

# ---------- Number word dictionaries (EN + Hinglish + HI) ----------

_UNIT_WORDS: dict[str, int] = {
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
    "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
    "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15,
    "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19,
    "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50,
    "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90,
    # Hinglish
    "ek": 1, "do": 2, "teen": 3, "char": 4, "chaar": 4, "paanch": 5, "panch": 5,
    "chhe": 6, "che": 6, "saat": 7, "aath": 8, "ath": 8, "nau": 9, "das": 10,
    "gyarah": 11, "barah": 12, "terah": 13, "chaudah": 14, "pandrah": 15,
    "solah": 16, "satrah": 17, "atharah": 18, "unnees": 19,
    "bees": 20, "pachchees": 25, "pachis": 25, "tees": 30, "chalees": 40, "chalis": 40,
    "pachaas": 50, "pachas": 50, "saath": 60, "sattar": 70, "assi": 80, "nabbe": 90,
    # Hindi Devanagari (NFC normalized)
    "एक": 1, "दो": 2, "तीन": 3, "चार": 4, "पाँच": 5, "पांच": 5, "छह": 6, "सात": 7, "आठ": 8, "नौ": 9, "दस": 10,
    "ग्यारह": 11, "बारह": 12, "तेरह": 13, "चौदह": 14, "पंद्रह": 15, "सोलह": 16, "सत्रह": 17, "अठारह": 18, "उन्नीस": 19,
    "बीस": 20, "पच्चीस": 25, "तीस": 30, "चालीस": 40, "पचास": 50, "साठ": 60, "सत्तर": 70, "अस्सी": 80, "नब्बे": 90,
}

_MULTIPLIERS: dict[str, int] = {
    "hundred": 100, "sau": 100, "सौ": 100,
    "thousand": 1000, "hazaar": 1000, "hazar": 1000, "हज़ार": 1000, "हजार": 1000,
    "lakh": 100_000, "lakhs": 100_000, "लाख": 100_000,
    "crore": 10_000_000, "crores": 10_000_000, "करोड़": 10_000_000, "करोड": 10_000_000,
}

_HALF_WORDS: dict[str, Decimal] = {
    "dedh": Decimal("1.5"), "डेढ़": Decimal("1.5"), "डेढ": Decimal("1.5"),
    "dhai": Decimal("2.5"), "ढाई": Decimal("2.5"),
}

_FRACTION_MODIFIERS: dict[str, Decimal] = {
    "saadhe": Decimal("0.5"), "sadhe": Decimal("0.5"), "साढ़े": Decimal("0.5"), "साढे": Decimal("0.5"),
    "sawa": Decimal("0.25"), "सवा": Decimal("0.25"),
    "paune": Decimal("-0.25"), "पौने": Decimal("-0.25"),
}

# Known merchants to preserve cleanly when present in text.
_KNOWN_MERCHANTS: dict[str, str] = {
    "chai point": "Chai Point",
    "swiggy": "Swiggy",
    "zomato": "Zomato",
    "uber": "Uber",
    "ola": "Ola",
    "rapido": "Rapido",
    "blinkit": "Blinkit",
    "zepto": "Zepto",
    "instamart": "Instamart",
    "dmart": "DMart",
    "d-mart": "DMart",
    "bigbasket": "BigBasket",
    "amazon": "Amazon",
    "flipkart": "Flipkart",
    "myntra": "Myntra",
    "apollo": "Apollo",
    "pvr": "PVR",
    "inox": "INOX",
    "netflix": "Netflix",
    "spotify": "Spotify",
    "metro": "Metro",
}

# Stopwords trimmed when inferring a merchant label.
_NOISE_WORDS: frozenset[str] = frozenset({
    "rs", "inr", "rupee", "rupees", "paise", "paisa", "for", "on", "at", "to",
    "spent", "spend", "paid", "pay", "bought", "buy", "got", "gave", "give",
    "cost", "total", "today", "yesterday", "morning", "evening", "night",
    "i", "me", "my", "a", "an", "the", "of", "in", "by", "from", "with",
    "no", "not", "sorry", "actually", "wait", "make", "it", "that", "was",
    "ka", "ke", "ki", "ko", "se", "me", "mein", "par", "pe", "ne", "diye",
    "diya", "kharch", "kharcha", "kiye", "kiya", "liya", "liye", "nahi", "nahin",
    "rupaye", "rupaya", "rupye",
    "का", "के", "की", "को", "से", "में", "पर", "ने", "दिए", "दिया", "खर्च", "किए", "किया",
    "लिया", "लिए", "नहीं", "रुपये", "रुपया", "रुपए", "पैसे", "पैसा", "आज", "कल",
})

# Numeric token regex (supports lakh commas and k/lakh/crore/sau/hazaar suffixes)
_NUMERIC_TOKEN_RE = re.compile(
    r"(?:₹|\brs\.?\s*|\binr\s*)?"
    r"(\d{1,3}(?:,\d{2,3})+(?:\.\d{1,2})?|\d+(?:\.\d{1,2})?)"
    r"\s*(k|thousand|hazaar|hazar|lakh|lakhs|crore|crores|hundred|sau|सौ|हज़ार|हजार|लाख|करोड़|करोड)?\b",
    re.IGNORECASE,
)

# Segment splitter: splits on conjunctions and punctuation, NOT commas inside numbers (e.g. 1,25,000).
_SEGMENT_SPLIT_RE = re.compile(
    r"(?:,(?!\d)|;|\||।|\band\b|\bthen\b|\balso\b|\baur\b|\bphir\b|\bऔर\b|\bफिर\b|&)",
    re.IGNORECASE,
)

# Correction markers ("no, 300 not 200", "actually 300", "sorry 150", "नहीं 300")
_NEGATED_TRAILING_RE = re.compile(r"(?:\bnot\b|\binstead\s+of\b)", re.IGNORECASE)
_CORRECTION_AGAIN_RE = re.compile(r"(?:\bnahi\b|\bnahin\b|नहीं|नही)", re.IGNORECASE)
_CORRECTION_LEAD_RE = re.compile(
    r"^\s*(?:no|nope|sorry|actually|oops|nahi|nahin|नहीं|नही|माफ)(?:[,.\s]+|$)",
    re.IGNORECASE,
)


def _normalize_digits(text: str) -> str:
    """Convert any Indic-script digit to ASCII 0-9 and NFC-normalize."""
    nfc = unicodedata.normalize("NFC", text)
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


def _is_hypothetical(text: str) -> bool:
    if _HYPOTHETICAL_RE.search(text):
        return True
    return any(term in text for term in _HYPOTHETICAL_HI_TERMS)


def _rupees_to_paise(rupees: Decimal) -> Optional[int]:
    if rupees <= 0:
        return None
    paise = int((rupees * 100).quantize(Decimal("1")))
    if paise <= 0 or paise > MAX_PAISE:
        return None
    return paise


def _extract_word_amounts(segment: str) -> list[tuple[int, float]]:
    """Extract spoken word-based amounts (Hindi/Hinglish/English) from a segment."""
    tokens = [t.lower().strip(".,!?;:\"'()") for t in re.split(r"\s+", segment) if t.strip()]
    results: list[tuple[int, float]] = []
    i = 0
    n = len(tokens)

    while i < n:
        tok = tokens[i]

        # dedh / dhai + optional multiplier (sau/hazaar/lakh)
        if tok in _HALF_WORDS:
            base = _HALF_WORDS[tok]
            mult = 1
            if i + 1 < n and tokens[i + 1] in _MULTIPLIERS:
                mult = _MULTIPLIERS[tokens[i + 1]]
                i += 1
            elif tok in ("dedh", "dhai", "डेढ़", "डेढ", "ढाई"):
                # Bare "dedh" / "dhai" without unit is ambiguous -> low confidence skip
                i += 1
                continue
            paise = _rupees_to_paise(base * mult)
            if paise:
                results.append((paise, 0.88))
            i += 1
            continue

        # saadhe / sawa / paune + number + optional multiplier
        if tok in _FRACTION_MODIFIERS and i + 1 < n:
            frac = _FRACTION_MODIFIERS[tok]
            nxt = tokens[i + 1]
            num_val: Optional[Decimal] = None
            if nxt in _UNIT_WORDS:
                num_val = Decimal(_UNIT_WORDS[nxt])
            else:
                try:
                    num_val = Decimal(nxt.replace(",", ""))
                except InvalidOperation:
                    num_val = None
            if num_val is not None:
                base = num_val + frac
                j = i + 2
                mult = 1
                if j < n and tokens[j] in _MULTIPLIERS:
                    mult = _MULTIPLIERS[tokens[j]]
                    j += 1
                if mult > 1:
                    paise = _rupees_to_paise(base * mult)
                    if paise:
                        results.append((paise, 0.85))
                    i = j
                    continue

        # Standard unit / compound words: e.g. "do sau pachaas", "three hundred fifty"
        if tok in _UNIT_WORDS or tok in _MULTIPLIERS:
            total = 0
            current = 0
            consumed = 0
            j = i
            while j < n:
                w = tokens[j]
                if w in _UNIT_WORDS:
                    current += _UNIT_WORDS[w]
                    consumed += 1
                    j += 1
                elif w in _MULTIPLIERS:
                    m = _MULTIPLIERS[w]
                    if current == 0:
                        current = 1
                    if m >= 1000:
                        total += current * m
                        current = 0
                    else:
                        current *= m
                    consumed += 1
                    j += 1
                else:
                    break
            val = total + current
            # Avoid turning bare "one"/"ek" into Rs 1 unless followed by currency
            if consumed == 1 and tok in ("ek", "one", "एक"):
                i = j
                continue
            # Avoid bare "do" (English verb!) unless paired with a multiplier/currency
            if consumed == 1 and tok == "do":
                has_currency = (j < n and tokens[j] in ("rs", "rupees", "rupaye", "inr"))
                if not has_currency:
                    i = j
                    continue
            if val > 0:
                paise = _rupees_to_paise(Decimal(val))
                if paise:
                    conf = 0.86 if consumed >= 2 else 0.72
                    results.append((paise, conf))
            i = j
            continue

        i += 1
    return results


def _extract_numeric_amounts(segment: str) -> list[tuple[int, float]]:
    """Extract digit-based amounts including lakh commas and k/lakh/sau suffixes."""
    results: list[tuple[int, float]] = []
    for match in _NUMERIC_TOKEN_RE.finditer(segment):
        raw_num = match.group(1).replace(",", "")
        suffix = (match.group(2) or "").lower()
        try:
            value = Decimal(raw_num)
        except InvalidOperation:
            continue
        mult = 1
        if suffix == "k":
            mult = 1000
        elif suffix in _MULTIPLIERS:
            mult = _MULTIPLIERS[suffix]
        paise = _rupees_to_paise(value * mult)
        if paise:
            conf = 0.92 if (suffix or "₹" in match.group(0) or "rs" in match.group(0).lower()) else 0.84
            results.append((paise, conf))
    return results


def _extract_amounts(segment: str) -> list[tuple[int, float]]:
    """Extract amounts from a single segment, preferring digit matches when overlapping."""
    nums = _extract_numeric_amounts(segment)
    if nums:
        return nums
    return _extract_word_amounts(segment)


def _infer_category(segment: str) -> str:
    lower = segment.lower()
    for category, keywords in _CATEGORY_KEYWORDS:
        for kw in keywords:
            if kw in lower:
                return category
    return "other"


def _infer_merchant(segment: str) -> Optional[str]:
    lower = segment.lower()
    for key, label in _KNOWN_MERCHANTS.items():
        if key in lower:
            return label

    # Strip numbers, currency markers, and common stopwords; keep only clean short merchant hints.
    cleaned = _NUMERIC_TOKEN_RE.sub(" ", segment)
    cleaned = re.sub(r"[₹,.;:!?()\[\]{}\"']", " ", cleaned)
    words: list[str] = []
    for w in cleaned.split():
        wl = w.lower()
        if wl in _NOISE_WORDS or wl in _UNIT_WORDS or wl in _MULTIPLIERS or wl in _HALF_WORDS or wl in _FRACTION_MODIFIERS:
            continue
        if len(w) <= 1:
            continue
        words.append(w)

    if not words or len(words) > 3:
        return None
    candidate = " ".join(words)
    return candidate[:60]


def _resolve_self_correction(text: str) -> tuple[str, bool]:
    """Handle corrections like 'no, 300 not 200' -> ('300', True) and 'nahi 400 nahi 350' -> ('350', True)."""
    if _NEGATED_TRAILING_RE.search(text):
        kept = _NEGATED_TRAILING_RE.split(text)[0].strip()
        kept = _CORRECTION_LEAD_RE.sub("", kept).strip()
        return kept, True
    if _CORRECTION_AGAIN_RE.search(text):
        parts = [p.strip() for p in _CORRECTION_AGAIN_RE.split(text) if p.strip()]
        if parts:
            return parts[-1], True
    return text, False


def parse_spoken_expenses(transcript: str, language: str = "en-IN") -> list[ParsedSpend]:
    """Parse a spoken transcript into zero or more spends (integer paise).

    Plain Python only — no LLM touches money math.
    """
    _ = language
    if not transcript or not transcript.strip():
        return []

    normalized = _normalize_digits(transcript).strip()
    if _is_hypothetical(normalized):
        return []

    segments = [seg.strip() for seg in _SEGMENT_SPLIT_RE.split(normalized) if seg.strip()]
    spends: list[ParsedSpend] = []

    for seg in segments:
        # Handle "200, no 300" where a later segment starts with "no/sorry/nahi/नहीं"
        if _CORRECTION_LEAD_RE.match(seg) and spends:
            cleaned_seg = _CORRECTION_LEAD_RE.sub("", seg).strip()
            cleaned_seg, _ = _resolve_self_correction(cleaned_seg)
            corr_amounts = _extract_amounts(cleaned_seg)
            if corr_amounts:
                prev = spends.pop()
                new_amt, new_conf = corr_amounts[0]
                spends.append(ParsedSpend(
                    amount_paise=new_amt,
                    merchant=prev.merchant or _infer_merchant(cleaned_seg),
                    category=prev.category if prev.category != "other" else _infer_category(cleaned_seg),
                    confidence=round(min(new_conf, 0.85), 2),
                    raw_segment=seg,
                ))
                continue

        # Handle inline "no, 300 not 200" or "300 not 200"
        cleaned_seg, was_corrected = _resolve_self_correction(seg)
        amounts = _extract_amounts(cleaned_seg)
        if not amounts:
            continue

        # Pick the last amount when corrected inline, else emit one spend per amount.
        chosen = [amounts[-1]] if was_corrected else amounts
        category = _infer_category(cleaned_seg)
        merchant = _infer_merchant(cleaned_seg)

        for amount_paise, base_conf in chosen:
            conf = base_conf
            if merchant is None:
                conf = min(conf, 0.65)
            if was_corrected:
                conf = min(conf, 0.82)
            spends.append(ParsedSpend(
                amount_paise=amount_paise,
                merchant=merchant,
                category=category,
                confidence=round(conf, 2),
                raw_segment=seg,
            ))

    return spends
