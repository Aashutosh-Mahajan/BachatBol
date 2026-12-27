import json
import re
from datetime import timedelta
from pathlib import Path

import pytest

from services import recap
from services.test_insights import TODAY, pay
from services.test_services import NOW, book

LANGUAGES = json.loads(
    (Path(__file__).parents[1] / "contracts/sentences.json").read_text(encoding="utf-8")
)["months"]


def test_nothing_recorded():
    got = recap(book(), NOW)
    assert (got.total_paise, got.previous_paise, got.top_category) == (0, None, None)
    assert got.lines[0] == "No spending was recorded in the last seven days."


def _ledger():
    ledger = book()
    day = timedelta(days=1)
    ledger.transactions = [
        pay_at(NOW, 500, "food"),
        pay_at(NOW - 6 * day, 300, "travel"),
        pay_at(NOW - 7 * day, 1000, "food"),  # the seven days before
        pay_at(NOW - 13 * day, 100, "food"),
        pay_at(NOW - 14 * day, 9999, "food"),  # older than both
    ]
    return ledger


def pay_at(when, rupees, category):
    return pay(TODAY, rupees, "Shop", category=category).model_copy(update={"event_time": when})


def test_seven_days_against_the_seven_before():
    got = recap(_ledger(), NOW)
    assert (got.total_paise, got.previous_paise, got.top_category) == (80000, 110000, "food")
    assert got.lines[:3] == [
        "You spent ₹800 in the last seven days.",
        "That is ₹300 less than in the seven days before.",
        "The largest part was Food: ₹500.",
    ]


@pytest.mark.parametrize("language", LANGUAGES)
def test_every_language_keeps_the_same_amounts(language):
    ledger = _ledger()
    ours, english = (recap(ledger, NOW, lang) for lang in (language, "en-IN"))
    amounts = [sorted(re.findall(r"₹[\d,.]*\d", " ".join(r.lines))) for r in (ours, english)]
    assert amounts[0] == amounts[1]
    # It has to fit in one spoken reply.
    assert len(" ".join(ours.lines)) <= 600
