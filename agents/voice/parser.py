"""Plain-Python spoken-expense parser for BachatBol (zero LLM).

Turns a Saaras transcript (English, Hindi script, or Hinglish/code-mixed) into
zero or more `ParsedSpend` records using integer paise only.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from decimal import Decimal, InvalidOperation
import re
from typing import Optional
import unicodedata

MAX_PAISE = 2**53 - 1
HUGE_AMOUNT_PAISE = 10_000_000  # Rs 1,00,000 -> cap confidence for Review
MAX_TRANSCRIPT_CHARS = 1000  # DoS / runaway-repetition guard


@dataclass(frozen=True)
class ParsedSpend:
    amount_paise: int
    merchant: Optional[str]
    category: str
    confidence: float
    raw_segment: str
    amount_unclear: bool = False  # several amounts in one phrase, or an unsure word like "maybe"


# Outgoing payments that contain words like "salary" or "returned"
_OUTGOING_OVERRIDE_RE = re.compile(
    r"\b("
    r"paid\s+salary\s+to|"
    r"salary\s+paid\s+to|"
    r"returned\s+(?:₹|rs\.?|inr|\d).*?\s+to\b|"
    r"paid\s+back\s+to\b"
    r")\b",
    re.IGNORECASE,
)

# ---------- Non-spend guards (hypothetical, future, negated, received) ----------

_NON_SPEND_RE = re.compile(
    r"\b("
    r"if\s+i|what\s+if|can\s+(?:i|we)\s+(?:buy|afford|spend)|"
    r"should\s+(?:i|we)\s+(?:buy|spend)|could\s+(?:i|we)\s+(?:buy|afford)|"
    r"thinking\s+(?:of|about)\s+buying|suppose\s+i|planning\s+to\s+buy|"
    r"want\s+(?:a|an|the|to\s+buy)|wanna\s+buy|will\s+buy|going\s+to\s+(?:buy|spend)|"
    r"was\s+going\s+to\s+(?:buy|spend)|need\s+to\s+pay|have\s+to\s+pay|"
    r"won't\s+buy|didn't\s+buy|did\s+not\s+buy|haven't\s+bought|not\s+bought|"
    r"maybe\s+(?:i\s+will\s+)?(?:buy|pay|spend)|agar\s+main|kya\s+(?:main|mujhe)|maan\s+lo|soch\s+raha|"
    r"lena\s+chahiye|khareedna\s+chahiye|kharidna\s+chahiye|chahiye\b|nahi\s+kharida|"
    r"dene\s+hain|dena\s+hai|wapas\s+mile|owes\s+me|my\s+balance\s+is|balance\s+is\b|"
    r"budget\s+is\b|what\s+is\b.*?\bpercent\b|remind\s+me\s+to\s+pay|cancel\s+the\b|"
    r"otp\s+is\b|call\s+me\s+on\b|"
    r"received|credited|deposited|returned|refunded|refund|cashback|salary|"
    r"got\s+(?:₹|rs\.?|inr|\d).*?\s+from\b|"
    r"papa\s+ne.*?(?:diye|bheje)|mummy\s+ne.*?(?:diye|bheje)|bhai\s+ne.*?(?:diye|bheje)|"
    r"friend\s+returned|paise\s+aaye|salary.*?aayi|refund.*?aaya|aaye\s+hain|mila\s+hai|mile\s+hain"
    r")\b",
    re.IGNORECASE,
)

_NON_SPEND_HI_TERMS = (
    "अगर मैं", "अगर मैंने", "क्या मैं", "क्या मुझे", "मान लो",
    "सोच रहा", "सोच रही", "ले सकता", "ले सकती", "खरीद सकता", "खरीद सकती",
    "लेना चाहिए", "खरीदना चाहिए", "खरीदूंगा", "खरीदूँगा", "खरीदूंगी", "खरीदूँगी",
    "चाहिए", "देने हैं", "देना है",
    "नहीं खरीदा", "सैलरी आई", "पैसे आए", "मिले", "मिला", "वापस किए", "वापस किया",
    "भेजे", "क्रेडिट", "पापा ने", "मम्मी ने", "भाई ने", "रिफंड आया",
)

# ---------- Complete 1-99 Hindi Devanagari & Hinglish number words ----------

_UNIT_WORDS: dict[str, int] = {
    # English
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
    "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
    "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15,
    "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19,
    "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50,
    "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90,
    # Hinglish 1-99
    "ek": 1, "do": 2, "teen": 3, "char": 4, "chaar": 4, "paanch": 5, "panch": 5,
    "chhe": 6, "che": 6, "chhah": 6, "saat": 7, "aath": 8, "ath": 8, "nau": 9, "das": 10,
    "gyarah": 11, "barah": 12, "terah": 13, "chaudah": 14, "pandrah": 15,
    "solah": 16, "satrah": 17, "atharah": 18, "unnees": 19, "unnis": 19,
    "bees": 20, "ikkis": 21, "ikkees": 21, "bais": 22, "baees": 22, "teis": 23, "teyis": 23,
    "chaubis": 24, "chaubees": 24, "pachis": 25, "pachees": 25, "pachchis": 25, "pachchees": 25, "chhabbis": 26, "chhabees": 26,
    "sattais": 27, "sattaees": 27, "atthais": 28, "atthaees": 28, "untis": 29, "untees": 29,
    "tees": 30, "ikatis": 31, "iktees": 31, "iktis": 31, "battis": 32, "battees": 32, "taintis": 33, "taintees": 33,
    "chauntis": 34, "chauntees": 34, "paintis": 35, "paintees": 35, "chhattis": 36, "chhattees": 36,
    "saintis": 37, "saintees": 37, "adtis": 38, "adtees": 38, "untalis": 39, "untalees": 39,
    "chalis": 40, "chalees": 40, "iktalis": 41, "iktalees": 41, "bayalis": 42, "bayalees": 42,
    "taintalis": 43, "taintalees": 43, "chauwalis": 44, "chawalis": 44, "chauvalis": 44, "paintalis": 45, "paintalees": 45,
    "chhiyalis": 46, "chhiyalees": 46, "saintalis": 47, "saintalees": 47, "adtalis": 48, "adtalees": 48,
    "unchas": 49, "unchaas": 49, "pachas": 50, "pachaas": 50, "ikyavan": 51, "ikavan": 51,
    "bavan": 52, "baavan": 52, "tirpan": 53, "trepan": 53, "chauvan": 54, "chawan": 54,
    "pachpan": 55, "chhappan": 56, "sattavan": 57, "atthavan": 58, "unsath": 59,
    "saath": 60, "sath": 60, "iksath": 61, "basath": 62, "baasath": 62, "tirsath": 63,
    "chausath": 64, "chaunsath": 64, "painsath": 65, "chhiyasath": 66, "sadsath": 67, "adsath": 68, "unhattar": 69,
    "sattar": 70, "ikhattar": 71, "bahattar": 72, "tihattar": 73, "chauhattar": 74,
    "pachhattar": 75, "chhihattar": 76, "sathattar": 77, "satahattar": 77, "athattar": 78, "athhattar": 78, "unasi": 79, "unnasi": 79, "unaasi": 79,
    "assi": 80, "assee": 80, "ikyasi": 81, "bayasi": 82, "tirasi": 83, "chaurasi": 84,
    "pachasi": 85, "chhiyasi": 86, "satasi": 87, "sattasi": 87, "sattasee": 87, "athasi": 88, "atthasi": 88, "navasi": 89,
    "nabbe": 90, "ikyanve": 91, "banve": 92, "tiranve": 93, "chauranve": 94,
    "panchanve": 95, "pachanve": 95, "chhiyanve": 96, "sattanve": 97, "atthanve": 98, "ninyanve": 99,
    # Hindi Devanagari 1-99 (NFC normalized)
    "शून्य": 0, "एक": 1, "दो": 2, "तीन": 3, "चार": 4, "पाँच": 5, "पांच": 5, "छह": 6, "छः": 6,
    "सात": 7, "आठ": 8, "नौ": 9, "दस": 10, "ग्यारह": 11, "बारह": 12, "तेरह": 13, "चौदह": 14,
    "पंद्रह": 15, "सोलह": 16, "सत्रह": 17, "अठारह": 18, "उन्नीस": 19, "बीस": 20,
    "इक्कीस": 21, "बाईस": 22, "तेईस": 23, "चौबीस": 24, "पच्चीस": 25, "छब्बीस": 26,
    "सत्ताईस": 27, "अट्ठाईस": 28, "उनतीस": 29, "तीस": 30, "इकतीस": 31, "बत्तीस": 32,
    "तैंतीस": 33, "चौंतीस": 34, "पैंतीस": 35, "छत्तीस": 36, "सैंतीस": 37, "अड़तीस": 38,
    "उनतालीस": 39, "चालीस": 40, "इकतालीस": 41, "बयालीस": 42, "तैंतालीस": 43, "चवालीस": 44, "चौवालीस": 44,
    "पैंतालीस": 45, "छियालीस": 46, "सैंतालीस": 47, "अड़तालीस": 48, "उनचास": 49, "पचास": 50,
    "इक्यावन": 51, "बावन": 52, "तिरेपन": 53, "तिरपन": 53, "चौवन": 54, "पचपन": 55,
    "छप्पन": 56, "सत्तावन": 57, "अट्ठावन": 58, "उनसठ": 59, "साठ": 60, "इकसठ": 61,
    "बासठ": 62, "तिरसठ": 63, "चौंसठ": 64, "पैंसठ": 65, "छियासठ": 66, "सड़सठ": 67,
    "अड़सठ": 68, "उनहत्तर": 69, "सत्तर": 70, "इकहत्तर": 71, "बहत्तर": 72, "तिहत्तर": 73,
    "चौहत्तर": 74, "पचहत्तर": 75, "छिहत्तर": 76, "सतहत्तर": 77, "अठहत्तर": 78, "उनासी": 79,
    "अस्सी": 80, "इक्यासी": 81, "बयासी": 82, "तिरासी": 83, "चौरासी": 84, "पचासी": 85,
    "छियासी": 86, "सत्तासी": 87, "अट्ठासी": 88, "नवासी": 89, "नब्बे": 90, "इक्यानवे": 91,
    "बानवे": 92, "तिरानवे": 93, "चौरानवे": 94, "पचानवे": 95, "छियानवे": 96, "सत्तानवे": 97,
    "अट्ठानवे": 98, "निन्यानवे": 99,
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
    "sawa": Decimal("0.25"), "sava": Decimal("0.25"), "सवा": Decimal("0.25"),
    "paune": Decimal("-0.25"), "पौने": Decimal("-0.25"),
}

_PAISE_WORDS: frozenset[str] = frozenset({"paise", "paisa", "पैसे", "पैसा"})
_CURRENCY_WORDS: frozenset[str] = frozenset({"rs", "inr", "rupee", "rupees", "rupaye", "rupaya", "rupye", "रुपये", "रुपया", "रुपए"})

# Whole-word category matching (prevents "cola"->"ola" and "opened"->"pen").
_CATEGORY_KEYWORDS: list[tuple[str, tuple[str, ...]]] = [
    ("food", (
        "chai", "tea", "coffee", "coffees", "breakfast", "lunch", "dinner", "snack", "snacks",
        "swiggy", "zomato", "restaurant", "cafe", "pizza", "burger", "biryani", "dosa",
        "samosa", "samosas", "food", "meal", "canteen", "maggi", "juice", "cola",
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
        "internet", "recharge", "mobile", "bill", "bijli",
        "बिजली", "पानी", "गैस", "सिलेंडर", "रिचार्ज", "बिल", "इंटरनेट", "वाईफाई",
    )),
    ("rent", ("rent", "kiraya", "landlord", "किराया")),
    ("health", (
        "medicine", "medicines", "pharmacy", "doctor", "hospital", "clinic", "chemist",
        "tablet", "dawai", "dawa", "apollo", "दवाई", "दवा", "डॉक्टर", "अस्पताल", "मेडिकल", "फार्मेसी",
    )),
    ("education", (
        "book", "books", "course", "fees", "fee", "tuition", "class", "college", "school",
        "stationery", "pen", "notebook", "किताब", "फीस", "ट्यूशन", "कोर्स", "कॉलेज", "स्कूल", "पेन",
    )),
    ("entertainment", (
        "movie", "cinema", "pvr", "inox", "concert", "game", "netflix", "spotify",
        "hotstar", "prime", "subscription", "मूवी", "सिनेमा", "फिल्म", "फ़िल्म", "सब्सक्रिप्शन",
    )),
    ("shopping", (
        "shirt", "shoes", "clothes", "jeans", "bag", "headphones", "earphones", "phone",
        "amazon", "flipkart", "myntra", "shopping", "watch", "gift",
        "जूते", "कपड़े", "शर्ट", "बैग", "हेडफोन", "फोन", "फ़ोन", "गिफ्ट", "शॉपिंग",
    )),
    ("transfer", ("transfer", "transferred")),
]

_KNOWN_MERCHANTS: dict[str, str] = {
    "chai point": "Chai Point",
    "swiggy": "Swiggy", "zomato": "Zomato", "uber": "Uber", "ola": "Ola",
    "rapido": "Rapido", "blinkit": "Blinkit", "zepto": "Zepto", "instamart": "Instamart",
    "dmart": "DMart", "d-mart": "DMart", "bigbasket": "BigBasket",
    "amazon": "Amazon", "flipkart": "Flipkart", "myntra": "Myntra",
    "apollo": "Apollo", "pvr": "PVR", "inox": "INOX",
    "netflix": "Netflix", "spotify": "Spotify", "metro": "Metro",
}

_NOISE_WORDS: frozenset[str] = frozenset({
    "rs", "inr", "rupee", "rupees", "paise", "paisa", "for", "on", "at", "to",
    "spent", "spend", "paid", "pay", "bought", "buy", "got", "gave", "give",
    "cost", "total", "today", "yesterday", "tomorrow", "morning", "evening", "night",
    "i", "me", "my", "we", "a", "an", "the", "of", "in", "by", "from", "with", "add",
    "no", "not", "sorry", "actually", "wait", "make", "it", "that", "was", "will",
    "didn't", "did", "order", "ride", "room", "opened", "account",
    "ka", "ke", "ki", "ko", "se", "me", "mein", "par", "pe", "ne", "diye",
    "diya", "kharch", "kharcha", "kiye", "kiya", "liya", "liye", "nahi", "nahin",
    "rupaye", "rupaya", "rupye", "baje",
    "का", "के", "की", "को", "से", "में", "पर", "ने", "दिए", "दिया", "खर्च", "किए", "किया",
    "लिया", "लिए", "नहीं", "रुपये", "रुपया", "रुपए", "पैसे", "पैसा", "आज", "कल", "बजे",
})

_NON_MONEY_AFTER_RE = re.compile(
    r"^\s*(?:am|pm|a\.m\.|p\.m\.|baje|बजे|kg|kgs|g|gm|gms|gram|grams|ml|l|litre|litres|liter|liters|"
    r"km|m|cm|hr|hrs|hour|hours|min|mins|minute|minutes|sec|secs|day|days|week|weeks|month|months|"
    r"jan|january|feb|february|mar|march|apr|april|may|jun|june|jul|july|aug|august|"
    r"sep|sept|september|oct|october|nov|november|dec|december|"
    r"जनवरी|फ़रवरी|फरवरी|मार्च|अप्रैल|मई|जून|जुलाई|अगस्त|सितंबर|अक्टूबर|नवंबर|दिसंबर)\b",
    re.IGNORECASE,
)
_NON_MONEY_BEFORE_RE = re.compile(
    r"(?:\b(?:bus|room|train|flight|platform|sector|flat|house|gate|lane|plot|pin|otp|ref|size|iphone|model|version)\s*(?:number|no\.?|num|#)?\s*|"
    r"\b(?:order|ticket)\s*(?:number|no\.?|num|#)\s*|"
    r"#\s*)$",
    re.IGNORECASE,
)
_CLOCK_TIME_RE = re.compile(r"\b\d{1,2}[:\s]\d{2}\s*(?:am|pm|a\.m\.|p\.m\.)?\b|\b\d{1,2}:\d{2}\b", re.IGNORECASE)
_PERCENT_OFF_RE = re.compile(r"\b\d+(?:\.\d+)?\s*(?:%|percent|pct)\s*(?:off|discount)?\b", re.IGNORECASE)
_OUT_OF_RE = re.compile(r"\bout\s+of\s+(?:₹|rs\.?|inr)?\s*\d+(?:,\d{2,3})*(?:\.\d{1,2})?", re.IGNORECASE)
_HALF_A_MULT_RE = re.compile(r"\bhalf\s+(?:a\s+)?(thousand|lakh|crore|hundred)\b", re.IGNORECASE)
_UNSURE_WORDS_RE = re.compile(r"\b(around|about|approx|approximately|maybe|or|minus|plus|shayad|lagbhag|kareeb|karib|ya|शायद|लगभग|करीब)\b", re.IGNORECASE)
_RUPEE_PAISE_PAIR_RE = re.compile(
    r"(?:₹|\brs\.?\s*|\binr\s*)?(\d+)\s*(?:rs\.?|rupees?|rupaye|rupaya|रुपये|रुपया|रुपए)\s+(\d{1,2})\s*(?:paise|paisa|पैसे|पैसा)\b",
    re.IGNORECASE,
)

# Normalize hyphens between letters ("twenty-one" -> "twenty one"),
# "a hundred", and "hundred and fifty" BEFORE segment splitting.
_HYPHEN_WORD_RE = re.compile(r"(?<=[A-Za-z])-(?=[A-Za-z])")
_A_MULT_RE = re.compile(r"(?<!\bhalf\s)\ba\s+(hundred|thousand|lakh|crore)\b", re.IGNORECASE)
_AND_INSIDE_NUM_RE = re.compile(
    r"\b(hundred|thousand|lakh|crore)\s+and\s+"
    r"(?=(?:one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|"
    r"fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|twenty|thirty|forty|fifty|"
    r"sixty|seventy|eighty|ninety|\d+)\b)",
    re.IGNORECASE,
)

_NUMERIC_TOKEN_RE = re.compile(
    r"(₹|\brs\.?\s*|\binr\s*)?"
    r"(\d{1,3}(?:,\d{2,3})+(?:\.\d{1,2})?|\d+(?:\.\d{1,2})?)"
    r"\s*(k|thousand|hazaar|hazar|lakh|lakhs|crore|crores|hundred|sau|सौ|हज़ार|हजार|लाख|करोड़|करोड|paise|paisa|पैसे|पैसा|rupees?|rupaye|rupaya|रुपये|रुपया|रुपए)?\b",
    re.IGNORECASE,
)

_SEGMENT_SPLIT_RE = re.compile(
    r"(?:,(?!\d)|;|\||।|\band\b|\bthen\b|\balso\b|\baur\b|\bphir\b|\bऔर\b|\bफिर\b|&)",
    re.IGNORECASE,
)

_NEGATED_TRAILING_RE = re.compile(r"(?:\bnot\b|\binstead\s+of\b)", re.IGNORECASE)
_TRAILING_CORRECTION_RE = re.compile(r"(?:\bnahi\b|\bnahin\b|नहीं|नही)\s*$", re.IGNORECASE)
_CORRECTION_AGAIN_RE = re.compile(r"(?:\bnahi\b|\bnahin\b|\bactually\b|नहीं|नही)", re.IGNORECASE)
_CORRECTION_LEAD_RE = re.compile(
    r"^\s*(?:no|nope|sorry|actually|oops|nahi|nahin|नहीं|नही|माफ)(?:[,.\s]+|$)",
    re.IGNORECASE,
)
_FILLER_ONLY_RE = re.compile(
    r"^\s*(?:no|nope|sorry|actually|oops|nahi|nahin|नहीं|नही|माफ)\s*$",
    re.IGNORECASE,
)


def _normalize_text(text: str) -> str:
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
    cleaned = "".join(out)
    cleaned = _HYPHEN_WORD_RE.sub(" ", cleaned)
    cleaned = _A_MULT_RE.sub(r"one \1", cleaned)
    cleaned = _AND_INSIDE_NUM_RE.sub(r"\1 ", cleaned)
    return cleaned


def _tokenize_words(text: str) -> list[str]:
    return [t.lower().strip(".,!?;:\"'()") for t in re.split(r"[\s,.;:!?()\[\]{}\"']+", text) if t.strip()]


def _is_non_spend(text: str) -> bool:
    if _OUTGOING_OVERRIDE_RE.search(text):
        return False
    if _NON_SPEND_RE.search(text):
        return True
    return any(term in text for term in _NON_SPEND_HI_TERMS)


_ALL_KNOWN_CATEGORY_WORDS: frozenset[str] = frozenset(
    kw for _, kws in _CATEGORY_KEYWORDS for kw in kws
)
_ALL_KNOWN_MERCHANT_WORDS: frozenset[str] = frozenset(
    w for k in _KNOWN_MERCHANTS for w in k.split()
)


def _has_unknown_words(segment: str) -> bool:
    """True if the segment contains any non-number word outside our known lexicons."""
    cleaned = _NUMERIC_TOKEN_RE.sub(" ", segment)
    cleaned = re.sub(r"[₹,.;:!?()\[\]{}\"']", " ", cleaned)
    for w in cleaned.split():
        wl = w.lower()
        if (
            wl in _NOISE_WORDS
            or wl in _UNIT_WORDS
            or wl in _MULTIPLIERS
            or wl in _HALF_WORDS
            or wl in _FRACTION_MODIFIERS
            or wl in _PAISE_WORDS
            or wl in _CURRENCY_WORDS
            or wl in _ALL_KNOWN_CATEGORY_WORDS
            or wl in _ALL_KNOWN_MERCHANT_WORDS
        ):
            continue
        return True
    return False


def _rupees_to_paise(rupees: Decimal) -> Optional[int]:
    try:
        if rupees <= 0:
            return None
        paise = int((rupees * 100).quantize(Decimal("1")))
    except (InvalidOperation, OverflowError, ValueError):
        return None
    if paise <= 0 or paise > MAX_PAISE:
        return None
    return paise


def _extract_word_amounts(segment: str) -> list[tuple[int, float, bool]]:
    """Return list of `(amount_paise, confidence, has_currency)`."""
    tokens = _tokenize_words(segment)
    results: list[tuple[int, float, bool]] = []
    i = 0
    n = len(tokens)

    while i < n:
        tok = tokens[i]

        # dedh / dhai + multiplier (sau/hazaar/lakh)
        if tok in _HALF_WORDS:
            base = _HALF_WORDS[tok]
            if i + 1 < n and tokens[i + 1] in _MULTIPLIERS:
                mult = _MULTIPLIERS[tokens[i + 1]]
                paise = _rupees_to_paise(base * mult)
                if paise:
                    has_curr = (i + 2 < n and tokens[i + 2] in _CURRENCY_WORDS)
                    results.append((paise, 0.88, has_curr))
                i += 2
                continue
            i += 1
            continue

        # saadhe / sawa / paune + (optional number) + multiplier
        if tok in _FRACTION_MODIFIERS and i + 1 < n:
            frac = _FRACTION_MODIFIERS[tok]
            nxt = tokens[i + 1]
            # Bare "sawa sau" (125), "sava sau" (125), "sawa lakh" (1,25,000), "paune sau" (75)
            if nxt in _MULTIPLIERS and tok in ("sawa", "sava", "सवा", "paune", "पौने"):
                mult = _MULTIPLIERS[nxt]
                base = Decimal(1) + frac
                paise = _rupees_to_paise(base * mult)
                if paise:
                    has_curr = (i + 2 < n and tokens[i + 2] in _CURRENCY_WORDS)
                    results.append((paise, 0.88, has_curr))
                i += 2
                continue

            num_val: Optional[Decimal] = None
            if nxt in _UNIT_WORDS:
                num_val = Decimal(_UNIT_WORDS[nxt])
            else:
                try:
                    num_val = Decimal(nxt.replace(",", ""))
                except InvalidOperation:
                    num_val = None
            if num_val is not None:
                j = i + 2
                if j < n and tokens[j] in _MULTIPLIERS:
                    mult = _MULTIPLIERS[tokens[j]]
                    paise = _rupees_to_paise((num_val + frac) * mult)
                    if paise:
                        has_curr = (j + 1 < n and tokens[j + 1] in _CURRENCY_WORDS)
                        results.append((paise, 0.86, has_curr))
                    i = j + 1
                    continue

        # "half a lakh" -> 50000, "half a thousand" -> 500
        if tok == "half" and i + 1 < n:
            nxt_idx = i + 2 if (tokens[i + 1] == "a" and i + 2 < n) else i + 1
            if tokens[nxt_idx] in _MULTIPLIERS:
                mult = _MULTIPLIERS[tokens[nxt_idx]]
                paise = _rupees_to_paise(Decimal("0.5") * mult)
                if paise:
                    has_curr = (nxt_idx + 1 < n and tokens[nxt_idx + 1] in _CURRENCY_WORDS)
                    results.append((paise, 0.88, has_curr))
                i = nxt_idx + 1
                continue

        # Short spoken English: "two fifty" -> 250, "three ninety nine" -> 399, "nineteen ninety nine" -> 1999
        if tok in _UNIT_WORDS and 1 <= _UNIT_WORDS[tok] <= 99 and i + 1 < n:
            first = _UNIT_WORDS[tok]
            nxt = tokens[i + 1]
            if nxt in _UNIT_WORDS and 10 <= _UNIT_WORDS[nxt] <= 99:
                second = _UNIT_WORDS[nxt]
                # Skip normal tens+unit (e.g. "ninety nine", "twenty five")
                is_normal_tens_unit = (first in (20, 30, 40, 50, 60, 70, 80, 90) and 1 <= second <= 9)
                if not is_normal_tens_unit:
                    j = i + 2
                    if second in (20, 30, 40, 50, 60, 70, 80, 90) and j < n and tokens[j] in _UNIT_WORDS and 1 <= _UNIT_WORDS[tokens[j]] <= 9:
                        second += _UNIT_WORDS[tokens[j]]
                        j += 1
                    has_mult_after = (j < n and tokens[j] in _MULTIPLIERS)
                    if not has_mult_after:
                        if 1 <= first <= 19 or (first in (20, 30, 40, 50, 60, 70, 80, 90) and second >= 10):
                            val = first * 100 + second
                            paise = _rupees_to_paise(Decimal(val))
                            if paise:
                                has_curr = (j < n and tokens[j] in _CURRENCY_WORDS)
                                # Shorthand hundreds always capped at 0.60 (never high-confidence guess)
                                results.append((paise, 0.60, has_curr))
                            i = j
                            continue

        # Standard compound word numbers (strict grammar: only tens+unit may add without multiplier)
        if tok in _UNIT_WORDS or tok in _MULTIPLIERS:
            total = 0
            current = 0
            consumed = 0
            last_unit: Optional[int] = None
            j = i
            while j < n:
                w = tokens[j]
                if w in _UNIT_WORDS:
                    wval = _UNIT_WORDS[w]
                    if last_unit is not None:
                        # Only valid unit+unit addition is tens (20..90) followed by 1..9 (e.g. "twenty five")
                        if last_unit in (20, 30, 40, 50, 60, 70, 80, 90) and 1 <= wval <= 9:
                            current += wval
                            last_unit = wval
                            consumed += 1
                            j += 1
                        else:
                            break
                    else:
                        current += wval
                        last_unit = wval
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
                    last_unit = None
                    consumed += 1
                    j += 1
                else:
                    break

            val = total + current
            is_paise = (j < n and tokens[j] in _PAISE_WORDS)
            has_curr = is_paise or (j < n and tokens[j] in _CURRENCY_WORDS) or (i > 0 and tokens[i - 1] in _CURRENCY_WORDS)

            # Skip bare "ek"/"one"/"एक" and English verb "do" unless followed by currency/unit
            if consumed == 1 and tok in ("ek", "one", "एक") and not has_curr:
                i = j
                continue
            if consumed == 1 and tok == "do" and not has_curr:
                i = j
                continue
            if val > 0:
                paise = val if is_paise else _rupees_to_paise(Decimal(val))
                if paise:
                    conf = 0.88 if (consumed >= 2 or has_curr) else 0.72
                    results.append((paise, conf, has_curr))
            i = j
            continue

        i += 1
    return results


def _extract_numeric_amounts(segment: str) -> tuple[list[tuple[int, float, bool]], bool]:
    """Return `([(amount_paise, confidence, has_currency)], had_multiple)`."""
    # Combine "5 rupaye 50 paise" into a single amount before scanning.
    pair_match = _RUPEE_PAISE_PAIR_RE.search(segment)
    if pair_match:
        rupees_part = int(pair_match.group(1))
        paise_part = int(pair_match.group(2))
        total_paise = rupees_part * 100 + paise_part
        if 0 < total_paise <= MAX_PAISE:
            return [(total_paise, 0.92, True)], False

    scrubbed = _PERCENT_OFF_RE.sub(" ", segment)
    scrubbed = _OUT_OF_RE.sub(" ", scrubbed)
    scrubbed = _CLOCK_TIME_RE.sub(" ", scrubbed)
    candidates: list[tuple[int, float, bool, bool]] = []  # (paise, conf, has_curr, has_for_ka)
    for match in _NUMERIC_TOKEN_RE.finditer(scrubbed):
        prefix = match.group(1) or ""
        raw_num = match.group(2).replace(",", "")
        suffix = (match.group(3) or "").lower()
        before = scrubbed[: match.start()]
        after = scrubbed[match.end() :]

        # Skip times, dates, units, and identifiers (bus number 335, 2 pm, 2 kg, 24 december, size 42)
        if not prefix and suffix not in _CURRENCY_WORDS and suffix not in _PAISE_WORDS:
            if _NON_MONEY_AFTER_RE.match(after):
                continue
            if _NON_MONEY_BEFORE_RE.search(before):
                continue

        try:
            value = Decimal(raw_num)
        except InvalidOperation:
            continue

        is_paise = suffix in _PAISE_WORDS
        has_curr = bool(prefix) or suffix in _CURRENCY_WORDS or is_paise or suffix == "k" or suffix in _MULTIPLIERS
        has_for_ka = bool(re.search(r"(?:\bfor\b|\bka\b|\bke\b|\bki\b|का|के|की)\s*$", before, re.IGNORECASE))

        if is_paise:
            paise = int(value.quantize(Decimal("1")))
            if paise <= 0 or paise > MAX_PAISE:
                continue
        else:
            mult = 1000 if suffix == "k" else _MULTIPLIERS.get(suffix, 1)
            paise_opt = _rupees_to_paise(value * mult)
            if paise_opt is None:
                continue
            paise = paise_opt

        conf = 0.92 if has_curr else 0.84
        candidates.append((paise, conf, has_curr, has_for_ka))

    had_multiple = len(candidates) > 1
    if had_multiple:
        # Rule B: prefer currency-marked, else after for/ka/ki/ke, else last; always cap at 0.60.
        curr = [c for c in candidates if c[2]]
        if curr:
            chosen = curr[-1]
        else:
            fk = [c for c in candidates if c[3]]
            chosen = fk[-1] if fk else candidates[-1]
        return [(chosen[0], min(chosen[1], 0.60), chosen[2])], True

    return [(p, conf, curr) for p, conf, curr, _ in candidates], False


def _extract_amounts(segment: str) -> tuple[list[tuple[int, float]], bool]:
    nums, num_multi = _extract_numeric_amounts(segment)

    def drop(match: re.Match[str]) -> str:
        # "5 thousand" was read above. "saadhe 3 hazaar" needs its first word, so it stays.
        before = _tokenize_words(segment[: match.start()])
        return match.group(0) if before and before[-1] in _FRACTION_MODIFIERS else " "

    words = _extract_word_amounts(_NUMERIC_TOKEN_RE.sub(drop, segment))
    if nums and words:
        num_curr = [n for n in nums if n[2]]
        word_curr = [w for w in words if w[2]]
        # Rule B: prefer currency-marked number, else last; cap confidence at 0.60.
        if num_curr:
            return [(num_curr[-1][0], 0.60)], True
        if word_curr:
            return [(word_curr[-1][0], 0.60)], True
        return [(nums[-1][0], 0.60)], True
    if nums:
        return [(p, c) for p, c, _ in nums], num_multi
    if len(words) > 1:
        curr = [w for w in words if w[2]]
        chosen = curr[-1] if curr else words[-1]
        return [(chosen[0], 0.60)], True
    return [(p, c) for p, c, _ in words], False


def _infer_category(segment: str) -> str:
    tokens = set(_tokenize_words(segment))
    for category, keywords in _CATEGORY_KEYWORDS:
        for kw in keywords:
            if kw in tokens:
                return category
    return "other"


def _infer_merchant(segment: str) -> Optional[str]:
    lower = segment.lower()
    tokens = set(_tokenize_words(segment))
    for key, label in _KNOWN_MERCHANTS.items():
        if " " in key:
            if key in lower:
                return label
        elif key in tokens:
            return label

    cleaned = _NUMERIC_TOKEN_RE.sub(" ", segment)
    cleaned = re.sub(r"[₹,.;:!?()\[\]{}\"']", " ", cleaned)
    words: list[str] = []
    for w in cleaned.split():
        wl = w.lower()
        if wl in {"bharwaya", "bharvaya", "rahenge", "hai", "keemat", "kimat",
                  "भरवाया", "रहेंगे", "है", "कीमत", "क़ीमत", "क़ीमत"}:
            continue
        if (
            wl in _NOISE_WORDS
            or wl in _UNIT_WORDS
            or wl in _MULTIPLIERS
            or wl in _HALF_WORDS
            or wl in _FRACTION_MODIFIERS
            or wl in _PAISE_WORDS
            or wl in _CURRENCY_WORDS
        ):
            continue
        if len(w) <= 1:
            continue
        words.append(w)

    if not words or len(words) > 3:
        return None
    return " ".join(words)[:60]


def _resolve_self_correction(text: str) -> tuple[str, bool]:
    if _NEGATED_TRAILING_RE.search(text):
        kept = _NEGATED_TRAILING_RE.split(text)[0].strip()
        kept = _CORRECTION_LEAD_RE.sub("", kept).strip()
        return kept, True
    if _CORRECTION_AGAIN_RE.search(text):
        parts = [p.strip() for p in _CORRECTION_AGAIN_RE.split(text) if p.strip()]
        if parts:
            return parts[-1], True
    return text, False


def parse_translated_expenses(transcript: str, english: str) -> list[ParsedSpend]:
    """Read spends from the English translation of a clip in a language this parser has no words for.

    A translation can change a number. An amount is kept only if its number was also in the
    speaker's own words, as it is or times hundred, thousand, lakh or crore. Any other amount is
    marked unclear, so the person types it.
    """
    said = {
        Decimal(n.replace(",", ""))
        for n in re.findall(r"\d[\d,]*(?:\.\d+)?", _normalize_text(transcript or ""))
    }
    heard = {n * scale for n in said for scale in (1, 100, 1000, 100_000, 10_000_000)}
    return [
        spend
        if Decimal(spend.amount_paise) / 100 in heard or Decimal(spend.amount_paise) in said
        else replace(spend, amount_unclear=True, confidence=min(spend.confidence, 0.6))
        for spend in parse_spoken_expenses(english)
    ]


def parse_spoken_expenses(transcript: str, language: str = "en-IN") -> list[ParsedSpend]:
    """Parse a spoken transcript into zero or more spends (integer paise).

    Plain Python only — no LLM touches money math.
    """
    _ = language
    if not transcript or not transcript.strip():
        return []
    if len(transcript) > MAX_TRANSCRIPT_CHARS:
        return []

    normalized = _normalize_text(transcript).strip()
    if _is_non_spend(normalized):
        return []
    if _CLOCK_TIME_RE.search(normalized) and re.search(r"\b(?:flight|train|bus|meeting|class)\s+at\b", normalized, re.IGNORECASE):
        return []

    segments = [seg.strip() for seg in _SEGMENT_SPLIT_RE.split(normalized) if seg.strip()]
    spends: list[ParsedSpend] = []
    pending_correction = False

    for seg in segments:
        # Standalone filler correction segment (e.g. "spent 200 on lunch, sorry, 300")
        if _FILLER_ONLY_RE.match(seg):
            pending_correction = True
            continue

        # Trailing correction cancelling the previous segment (e.g. "200 nahi, 300 auto")
        if _TRAILING_CORRECTION_RE.search(seg):
            pending_correction = True
            continue

        # Segment starting with correction word OR following a pending correction marker
        if pending_correction or (_CORRECTION_LEAD_RE.match(seg) and spends):
            pending_correction = False
            cleaned_seg = _CORRECTION_LEAD_RE.sub("", seg).strip()
            cleaned_seg, _ = _resolve_self_correction(cleaned_seg)
            corr_amounts, corr_multi = _extract_amounts(cleaned_seg)
            if corr_amounts:
                new_amt, new_conf = corr_amounts[-1]
                prev = spends.pop() if spends else None
                merchant = (prev.merchant if prev and prev.merchant else None) or _infer_merchant(cleaned_seg)
                category = (prev.category if prev and prev.category != "other" else _infer_category(cleaned_seg))
                conf = min(new_conf, 0.78)
                if corr_multi or _has_unknown_words(cleaned_seg) or new_amt > HUGE_AMOUNT_PAISE:
                    conf = min(conf, 0.60)
                spends.append(ParsedSpend(
                    amount_paise=new_amt,
                    merchant=merchant,
                    category=category,
                    confidence=round(conf, 2),
                    raw_segment=seg,
                    amount_unclear=corr_multi or bool(_UNSURE_WORDS_RE.search(cleaned_seg)),
                ))
                continue

        cleaned_seg, was_corrected = _resolve_self_correction(seg)
        amounts, had_multiple = _extract_amounts(cleaned_seg)
        if not amounts:
            continue

        # Rule B: one segment gives at most ONE spend.
        amount_paise, base_conf = amounts[-1]
        category = _infer_category(cleaned_seg)
        merchant = _infer_merchant(cleaned_seg)
        has_unknown = _has_unknown_words(cleaned_seg)

        # Skip bare repeated confirmation of the immediately preceding amount ("chai ke 15 rupaye, pandrah")
        if spends and spends[-1].amount_paise == amount_paise and category == "other" and merchant is None and not had_multiple:
            continue

        conf = base_conf
        # Rule A: 0.8+ only when every word is understood, single amount, <= Rs 1 lakh, no unsure words.
        has_unsure = bool(_UNSURE_WORDS_RE.search(cleaned_seg))
        if had_multiple or has_unknown or has_unsure or amount_paise > HUGE_AMOUNT_PAISE:
            conf = min(conf, 0.60)
        elif merchant is None:
            conf = min(conf, 0.65)
        if was_corrected:
            conf = min(conf, 0.78)
        spends.append(ParsedSpend(
            amount_paise=amount_paise,
            merchant=merchant,
            category=category,
            confidence=round(conf, 2),
            raw_segment=seg,
            amount_unclear=had_multiple or has_unsure,
        ))

    return spends
