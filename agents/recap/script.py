"""Build a one-minute money recap for this month so far, from spending, leaks and forecast."""

from __future__ import annotations

from datetime import date

from .check import allowed_numbers, check_recap, money_text, spoken_date, template_problems
from .lines import LINES, MONTHS

# Bulbul v4 Flash is Rs 2.00 per 1,000 characters. This is an estimate only.
PAISE_PER_1K_CHARS = 200
VOICES = ("host", "ledger")


def _day(value: str) -> date:
    return date.fromisoformat(value)


def _say(language: str, key: str, **fields: str) -> str:
    return LINES[language][key].format(**fields)


def build_recap(spending: dict, leaks: dict, forecast: dict, language: str = "en-IN") -> dict:
    if language not in LINES:
        raise ValueError("recap language must be en-IN or hi-IN")
    problems = template_problems(LINES[language])
    if problems:
        raise ValueError("; ".join(problems))

    turns: list[dict[str, str]] = []

    def add(key: str, **fields: str) -> None:
        voice = VOICES[len(turns) % 2]
        turns.append({"voice": voice, "text": _say(language, key, **fields)})

    add("open")
    add(
        "spent",
        start=spoken_date(_day(spending["this_month_from"]), language, MONTHS),
        end=spoken_date(_day(spending["this_month_to"]), language, MONTHS),
        amount=money_text(spending["this_month_total_paise"]),
    )
    if spending["status"] == "ok":
        add("last", amount=money_text(spending["last_month_total_paise"]))
    add("finding", finding=spending["finding_text"])

    if leaks["status"] == "not_enough_data":
        add("leaks_wait")
    elif not leaks["items"]:
        add("no_leaks")
    else:
        add("leaks", amount=money_text(leaks["total_yearly_paise"]))
        add("leak", finding=leaks["items"][0]["finding_text"])

    if forecast["status"] == "ok":
        series = forecast["base"]
        lowest = series["lowest"]
        runs_out_on = series.get("runs_out_on")
        if lowest["balance_paise"] < 0 or runs_out_on:
            run_day = runs_out_on or lowest["date"]
            add("runs_out", date=spoken_date(_day(run_day), language, MONTHS))
        else:
            add(
                "low",
                amount=money_text(lowest["balance_paise"]),
                date=spoken_date(_day(lowest["date"]), language, MONTHS),
            )
    else:
        add("need_forecast", message=forecast["message_text"])
    add("close")

    text = " ".join(turn["text"] for turn in turns)
    allowed = allowed_numbers(spending, leaks, forecast)
    # Spoken dates are built from dates already in the results.
    failed = check_recap(text, allowed)
    if failed:
        raise ValueError("; ".join(failed))

    chars = len(text)
    words = len(text.split())
    return {
        "language": language,
        "turns": turns,
        "text": text,
        "words": words,
        "characters": chars,
        "estimated_seconds": round(words / 2.5),
        "estimated_cost_paise": (chars * PAISE_PER_1K_CHARS + 999) // 1000,
        "voices": list(VOICES),
    }
