"""What kind of payment is this? The person's own choice for a shop always wins over a guess.

A guess needs a whole word or a known name. An unknown name stays None: it may be a person.
"""

import re

from .same_payment import words

# Names of shops and services, or words that say plainly what was bought.
_KNOWN = {
    "food": "swiggy zomato eatsure dominos pizza kfc mcdonalds starbucks chai tea coffee cafe"
    " restaurant bakery biryani dosa canteen dhaba burger sweets bistro haldiram faasos"
    " चाय कॉफी रेस्टोरेंट ढाबा कैंटीन",
    "groceries": "blinkit zepto instamart bigbasket dmart jiomart grocery groceries kirana"
    " supermarket milk dairy vegetables fruits किराना दूध सब्जी राशन",
    "travel": "uber ola rapido irctc redbus metro petrol fuel petroleum airlines indigo fastag"
    " makemytrip goibibo cab taxi parking hpcl bpcl मेट्रो पेट्रोल टैक्सी",
    "bills": "airtel jio vodafone bsnl electricity bescom broadband recharge msedcl tneb"
    " bses postpaid prepaid dth बिजली रिचार्ज",
    "rent": "rent landlord nobroker किराया",
    "health": "apollo pharmacy pharmeasy medplus netmeds 1mg hospital clinic chemist diagnostics"
    " medical medicals practo दवा अस्पताल मेडिकल",
    "education": "school college tuition university udemy coursera byjus unacademy स्कूल कॉलेज",
    "entertainment": "netflix hotstar jiohotstar spotify zee5 sonyliv gaana jiosaavn audible"
    " bookmyshow pvr inox cinema cinemas सिनेमा",
    "shopping": "amazon flipkart myntra ajio meesho nykaa croma decathlon lifestyle westside",
}
_BY_WORD = {word: kind for kind, text in _KNOWN.items() for word in text.split()}
# Two words together mean something other than each alone.
_PHRASES = (
    ("groceries", re.compile(r"\bswiggy\s*instamart\b|\bamazon\s*fresh\b", re.I)),
    ("entertainment", re.compile(
        r"\bprime\s*video\b|\bamazon\s*prime\b|\byoutube\s*premium\b|\bsony\s*liv\b"
        r"|\bapple\s*(music|tv)\b", re.I)),
    ("food", re.compile(r"\bmc\s*donald'?s?\b|\bdomino'?s\b|\bpizza\s*hut\b", re.I)),
)


def shop_key(merchant):
    """One key for the ways a bank or an app writes the same shop name."""
    return " ".join(sorted(words(merchant)))


def guess(merchant):
    if not merchant:
        return None
    for kind, pattern in _PHRASES:
        if pattern.search(merchant):
            return kind
    found = {
        _BY_WORD[w]
        for part in words(merchant)
        for w in (part, part.removesuffix("com"))
        if w in _BY_WORD
    }
    # Words that disagree are not an answer.
    return found.pop() if len(found) == 1 else None


def category_for(ledger, merchant, txn_type, direction):
    """The category for a captured payment, or None when it is not known."""
    if direction != "debit" or txn_type not in ("spend", "unknown"):
        return None
    return ledger.shop_categories.get(shop_key(merchant)) or guess(merchant)


def remember(ledger, merchant, category, txn_type):
    """Keep the person's choice for this shop, and use it for its unmarked payments."""
    key = shop_key(merchant)
    if not key or category is None or txn_type != "spend":
        return
    ledger.shop_categories[key] = category
    for t in ledger.transactions:
        if (
            t.category is None
            and t.direction == "debit"
            and t.txn_type in ("spend", "unknown")
            and shop_key(t.merchant) == key
        ):
            t.category = category
            t.version += 1
