"""Recap tests. Fixtures are contract examples. No Sarvam call."""

import json
from pathlib import Path

import pytest

from agents.recap.check import allowed_numbers, check_recap, template_problems
from agents.recap.lines import LINES
from agents.recap.script import build_recap

ROOT = Path(__file__).resolve().parents[3]
EXAMPLES = ROOT / "contracts" / "examples" / "valid"


def load(name: str) -> dict:
    return json.loads((EXAMPLES / name).read_text(encoding="utf-8"))


SPENDING = load("Spending.more_on_food.json")
LEAKS = load("LeakList.two_found.json")
FORECAST = load("Forecast.thirty_days.json")


@pytest.mark.parametrize("language", ["en-IN", "hi-IN"])
def test_templates_have_no_numbers(language):
    assert template_problems(LINES[language]) == []


@pytest.mark.parametrize("language", ["en-IN", "hi-IN"])
def test_recap_uses_only_numbers_from_the_results(language):
    recap = build_recap(SPENDING, LEAKS, FORECAST, language)
    assert recap["voices"] == ["host", "ledger"]
    assert {turn["voice"] for turn in recap["turns"]} == {"host", "ledger"}
    assert "₹13,100" in recap["text"]
    assert "₹12,599" in recap["text"]
    assert "₹6,960" in recap["text"]
    assert "₹18,000" in recap["text"]
    assert check_recap(recap["text"], allowed_numbers(SPENDING, LEAKS, FORECAST)) == []
    assert recap["estimated_seconds"] <= 60
    assert recap["estimated_cost_paise"] > 0


@pytest.mark.parametrize("language", ["en-IN", "hi-IN"])
def test_recap_is_this_month_so_far_not_a_week(language):
    recap = build_recap(SPENDING, LEAKS, FORECAST, language)
    text = recap["text"]
    assert "weekly" not in text.lower()
    assert "that is the week" not in text.lower()
    assert "साप्ताहिक" not in text
    assert "हफ़्ते" not in text
    if language == "en-IN":
        assert "this month so far" in text.lower()
    else:
        assert "इस महीने अब तक" in text
        assert "यह सिर्फ़ हिसाब है, इससे कोई पैसा नहीं कटता।" in text


def test_first_month_and_missing_forecast_do_not_invent_a_comparison():
    spending = load("Spending.first_month.json")
    leaks = load("LeakList.not_enough_data.json")
    forecast = load("Forecast.need_income_date.json")
    recap = build_recap(spending, leaks, forecast, "en-IN")
    assert "last month" not in recap["text"].lower()
    assert "₹4,200" in recap["text"]
    assert "When does your next income arrive?" in recap["text"]
    assert check_recap(recap["text"], allowed_numbers(spending, leaks, forecast)) == []


def test_invented_number_fails_the_checker():
    allowed = allowed_numbers(SPENDING, LEAKS, FORECAST)
    assert check_recap("You spent ₹99,999.", allowed) == [
        "number 99999 is not in the spending, leaks or forecast result"
    ]


def test_digit_group_from_a_transaction_id_is_refused():
    allowed = allowed_numbers(SPENDING, LEAKS, FORECAST)
    transaction_id = LEAKS["items"][0]["evidence"][0]["transaction_id"]
    assert transaction_id == "00000000-0000-4000-8000-000000000060"
    assert "4000" not in allowed
    assert check_recap("The payment id holds 4000.", allowed) == [
        "number 4000 is not in the spending, leaks or forecast result"
    ]


def test_negative_lowest_balance_says_the_run_out_date():
    forecast = load("Forecast.runs_out.json")
    recap = build_recap(SPENDING, LEAKS, forecast, "en-IN")
    assert "Your money may run out on 28 December 2026." in recap["text"]
    assert "minus" not in recap["text"].lower()
    assert "-₹" not in recap["text"]
    assert "₹300" not in recap["text"]
    hindi = build_recap(SPENDING, LEAKS, forecast, "hi-IN")
    assert "28 दिसंबर 2026 को आपके पैसे खत्म हो सकते हैं।" in hindi["text"]
    assert check_recap(recap["text"], allowed_numbers(SPENDING, LEAKS, forecast)) == []
    assert check_recap(hindi["text"], allowed_numbers(SPENDING, LEAKS, forecast)) == []


def test_no_leaks_says_so_without_a_yearly_total():
    leaks = load("LeakList.none_found.json")
    recap = build_recap(SPENDING, leaks, FORECAST, "en-IN")
    assert "No money leaks showed up" in recap["text"]
    assert check_recap(recap["text"], allowed_numbers(SPENDING, leaks, FORECAST)) == []
