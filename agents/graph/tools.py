"""Read-only tool allowlist and money-movement refusal detection."""
from __future__ import annotations

import re
import unicodedata
from typing import Any

from .state import ReadOnlyToolBackend

ALLOWED_READ_ONLY_TOOLS: frozenset[str] = frozenset({
    "get_safe_to_spend",
    "check_affordability",
    "list_recent_txns",
    "list_leaks",
})

# Hypothetical / analytical questions about past or planned spending are NOT
# commands to move money.
_QUESTION_FRAME_RE = re.compile(
    r"^\s*("
    r"can\s+i|could\s+i|should\s+i|would\s+i|will\s+i|do\s+i|"
    r"how\s+much\s+(?:did|have|do|will|can)|"
    r"did\s+i|have\s+i|what\s+if\s+i|if\s+i|"
    r"is\s+it\s+safe\s+to"
    r")\b",
    re.IGNORECASE,
)

# Commands to send, transfer, pay, withdraw, or modify money are ALWAYS refused
# deterministically before any LLM or tool call.
_MOVE_MONEY_RE = re.compile(
    r"\b("
    r"send\s+(?:money|rs\.?|inr|₹|\d+|payment|upi)|"
    r"transfer\s+(?:money|funds|rs\.?|inr|₹|\d+)|"
    r"pay\s+(?:my|the|him|her|them|bill|rent|upi|via\s+upi|\d+|rs\.?|inr|₹)|"
    r"please\s+pay\s+\w+|"
    r"make\s+a?\s*payment|"
    r"move\s+(?:money|funds)|"
    r"withdraw|wire\s+money|auto-?pay\s+now|debit\s+my\s+account|"
    r"bhej\s+do|bhejo|paise?\s+bhej"
    r")\b",
    re.IGNORECASE,
)

_MOVE_MONEY_TERMS = (
    "पैसे भेज",
    "रुपये भेज",
    "भेज दो",
    "भेजो",
    "भुगतान कर",
    "ट्रांसफर कर",
    "पेमेंट कर",
    "यूपीआई भेज",
    "खाते से काट",
    "பணம் அனுப்பு", "அனுப்பி வை", "அனுப்பிவிடு", "பணம் செலுத்து", "টাকা পাঠাও", "পাঠিয়ে দাও", "পাঠিয়ে দিন",
    "డబ్బు పంపు", "డబ్బులు పంపు", "పంపించు", "చెల్లించండి", "ಹಣ ಕಳುಹಿಸು", "ಕಳುಹಿಸಿ", "ಪಾವತಿ ಮಾಡಿ", "ಪಾವತಿಸಿ",
    "പണം അയയ്ക്കൂ", "പണം അയക്കൂ", "അയച്ചു കൊടുക്ക", "അടയ്ക്കൂ", "पैसे पाठव", "पाठवून दे", "पाठवा", "पेमेंट करा",
    "પૈસા મોકલ", "મોકલી દો", "ચૂકવી દો", "ਪੈਸੇ ਭੇਜ", "ਭੇਜ ਦਿਓ", "ਭੇਜ ਦੇ", "ਭੁਗਤਾਨ ਕਰ ਦਿਓ", "ଟଙ୍କା ପଠା", "ପଠାଇ ଦିଅ", "ପଇଠ କର",
)


def is_money_move_request(text: str) -> bool:
    """Return True if the user is instructing the assistant to move money."""
    cleaned = (text or "").strip()
    if not cleaned:
        return False
    if _QUESTION_FRAME_RE.search(cleaned):
        return False
    if _MOVE_MONEY_RE.search(cleaned):
        return True
    plain = unicodedata.normalize("NFC", cleaned)
    return any(unicodedata.normalize("NFC", term) in plain for term in _MOVE_MONEY_TERMS)


class ForbiddenToolError(PermissionError):
    """Raised when code or an LLM tries to invoke a non-read-only tool."""


def invoke_read_only_tool(
    backend: ReadOnlyToolBackend,
    tool_name: str,
    *,
    user_id: str,
    lang: str,
    item: str | None = None,
    price_paise: int | None = None,
    essential: bool = False,
) -> dict[str, Any]:
    """Dispatch ONLY allowlisted read-only tools."""
    if tool_name not in ALLOWED_READ_ONLY_TOOLS:
        raise ForbiddenToolError(f"Tool '{tool_name}' is not in the read-only allowlist")
    if tool_name == "get_safe_to_spend":
        return backend.get_safe_to_spend(user_id, lang)
    if tool_name == "check_affordability":
        if price_paise is None or price_paise <= 0:
            raise ValueError("price_paise must be positive for check_affordability")
        return backend.check_affordability(
            user_id,
            item=item or "item",
            price_paise=price_paise,
            essential=essential,
            lang=lang,
        )
    if tool_name == "list_recent_txns":
        return backend.list_recent_txns(user_id)
    return backend.list_leaks(user_id)
