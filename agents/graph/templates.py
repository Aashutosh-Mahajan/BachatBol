"""Prewritten static sentence rendering from contracts/sentences.json.

Numeric verdict and safe-to-spend lines come directly from the API's own
`reply_text` (AffordabilityResponse) and `message_text` (SafeToSpend) so they
can never drift or drop caution/effect lines. This helper renders only static
fallback sentences (cannot_move_money, please_clarify, outage_ai).
"""
from __future__ import annotations

from functools import lru_cache
import json
from pathlib import Path
from typing import Any

_SENTENCES_PATH = Path(__file__).resolve().parents[2] / "contracts" / "sentences.json"


@lru_cache(maxsize=1)
def load_sentences() -> dict[str, Any]:
    with _SENTENCES_PATH.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def render_sentence(key: str, lang: str) -> str:
    """Render a zero-field prewritten sentence, in English when it has no translation."""
    entry = load_sentences()["sentences"][key]
    return entry.get(lang) or entry["en-IN"]
