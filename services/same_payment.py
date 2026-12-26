"""When could two records be the same payment? Shared by uploads and live capture."""

import re
import unicodedata

NEAR_DAYS = 3
OWN_MONEY = ("atm", "self_transfer", "card_bill", "wallet_topup")
# Words a bank adds around the name.
_BANK_WORDS = frozenset(
    "upi neft imps rtgs pos ecom txn payment to by dr cr ltd limited pvt private india".split()
)


def words(name):
    """The words of a shop name in any script, or an empty set when none are known."""
    text = unicodedata.normalize("NFKC", name or "").casefold()
    kept = "".join(
        c if c.isalnum() or unicodedata.category(c)[0] == "M" else " " for c in text
    )
    return frozenset(kept.split()) - _BANK_WORDS


def shops_fit(left, right):
    """True when one name holds every word of the other. A missing name fits nothing."""
    a, b = words(left), words(right)
    if not a or not b:
        return a == b
    return a <= b or b <= a


def refs_rule_out(left, right):
    """Two different references of one kind are two payments.

    A bank's own id and a 12 digit UPI reference can belong to the same payment.
    """
    a, b = (left or "").strip().lower(), (right or "").strip().lower()
    if not a or not b or a == b:
        return False
    upi = [bool(re.fullmatch(r"[0-9]{12}", r)) for r in (a, b)]
    return upi[0] == upi[1]


def types_rule_out(left, right):
    """Cash taken out and cash spent later are two events, even for the same amount."""
    return left != right and "atm" in (left, right)


def types_differ(left, right):
    return left != right and (left in OWN_MONEY or right in OWN_MONEY)
