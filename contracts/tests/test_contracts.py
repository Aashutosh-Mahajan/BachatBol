"""Run from the repo root: python -m pytest contracts"""
import json
import re
from pathlib import Path

import pytest
from pydantic import ValidationError

from contracts import models
from contracts.export import OUT, schema_text
from contracts.languages import SCRIPT, problems

ROOT = Path(__file__).parents[1]
VALID = sorted((ROOT / "examples/valid").glob("*.json"))
INVALID = sorted((ROOT / "examples/invalid").glob("*.json"))
WIRE = {m.__name__: m for m in models.WIRE_MODELS}
SENTENCES = json.loads((ROOT / "sentences.json").read_text(encoding="utf-8"))


def model_for(path: Path):
    return WIRE[path.name.split(".")[0]]


@pytest.mark.parametrize("path", VALID, ids=lambda p: p.stem)
def test_valid(path):
    raw = json.loads(path.read_text(encoding="utf-8"))
    parsed = model_for(path).model_validate_json(json.dumps(raw))
    # What the server sends back must pass its own contract.
    model_for(path).model_validate_json(parsed.model_dump_json())


@pytest.mark.parametrize("path", INVALID, ids=lambda p: p.stem)
def test_invalid(path):
    with pytest.raises(ValidationError):
        model_for(path).model_validate_json(path.read_text(encoding="utf-8"))


def test_every_model_has_both_kinds():
    for paths in (VALID, INVALID):
        assert {p.name.split(".")[0] for p in paths} == set(WIRE)


def test_schema_is_current():
    assert (OUT / "schema.json").read_text(encoding="utf-8") == schema_text()


def test_every_error_code_has_a_status():
    codes = models.ErrorBody.model_fields["code"].annotation.__args__
    assert set(codes) == set(models.HTTP_STATUS)


@pytest.mark.parametrize("key", SENTENCES["sentences"])
def test_sentence(key):
    entry = SENTENCES["sentences"][key]
    assert set(entry["fields"].values()) <= {"money", "date", "text"}
    for language in SENTENCES["languages"]:
        text = entry[language]
        assert set(re.findall(r"{(\w+)}", text)) == set(entry["fields"]), language
        assert not re.search(r"\d", text), "numbers come only from fields"


def load(name):
    return json.loads((ROOT / f"examples/valid/{name}.json").read_text(encoding="utf-8"))


def rejects(model, raw):
    with pytest.raises(ValidationError):
        model.model_validate_json(json.dumps(raw))


# JSON Schema cannot state these rules, so only the server enforces them.

def test_forecast_days_and_lowest_point():
    raw = load("Forecast.with_purchase")
    gap, low, short = (json.loads(json.dumps(raw)) for _ in range(3))
    del gap["base"]["days"][3]
    low["base"]["lowest"]["balance_paise"] += 1
    short["with_purchase"]["days"].pop()
    for case in (gap, low, short):
        rejects(models.Forecast, case)
    for wrong in (None, "2026-12-27"):
        out = load("Forecast.runs_out")
        out["base"]["runs_out_on"] = wrong
        rejects(models.Forecast, out)


def test_spending_totals_and_categories():
    raw = load("Spending.more_on_food")
    for field in ("this_month_total_paise", "last_month_total_paise"):
        rejects(models.Spending, {**raw, field: raw[field] + 1})
    twice = json.loads(json.dumps(raw))
    twice["items"][1]["category"] = "rent"
    rejects(models.Spending, twice)


def test_leak_total_and_evidence_used_once():
    raw = load("LeakList.two_found")
    rejects(models.LeakList, {**raw, "total_yearly_paise": raw["total_yearly_paise"] + 1})
    twice = json.loads(json.dumps(raw))
    twice["items"][1]["evidence"].append(twice["items"][0]["evidence"][0])
    rejects(models.LeakList, twice)


LINES = {k: v["hi-IN"] for k, v in SENTENCES["sentences"].items()}


@pytest.mark.parametrize("language", SENTENCES["languages"])
def test_language_passes_the_checks(language):
    lines = {k: v[language] for k, v in SENTENCES["sentences"].items() if language in v}
    assert problems(language, lines, SENTENCES["sentences"]) == []


@pytest.mark.parametrize("key,text", [
    ("home_safe_today", "आज आप आराम से खर्च कर सकते हैं।"),  # field lost
    ("home_safe_today", "आज आप {safe} या {safe} खर्च कर सकते हैं।"),  # field twice
    ("home_safe_today", "आज आप {सुरक्षित} खर्च कर सकते हैं।"),  # field name translated
    ("home_safe_today", "आज आप {safe} या 500 खर्च कर सकते हैं।"),
    ("home_safe_today", "आज आप {safe} या ५०० खर्च कर सकते हैं।"),
    ("home_safe_today", "आज आप ₹{safe} खर्च कर सकते हैं।"),
    ("home_safe_today", "आज आप {safe} safely खर्च कर सकते हैं।"),
    ("home_nothing_left", "আজ খরচ করার মতো টাকা নেই।"),  # Bengali in a Hindi file
    ("home_nothing_left", "Nothing is safe to spend today."),
    ("home_nothing_left", ""),
])
def test_bad_translation_is_caught(key, text):
    assert problems("hi-IN", {**LINES, key: text}, SENTENCES["sentences"])


def test_missing_line_and_copied_hindi_are_caught():
    short = dict(LINES)
    del short["skip"]
    assert problems("hi-IN", short, SENTENCES["sentences"]) == ["skip: missing"]
    assert len(problems("mr-IN", LINES, SENTENCES["sentences"])) == len(LINES)


def test_every_language_has_month_names():
    codes = set(models.Language.__args__)
    assert set(SENTENCES["months"]) == set(SCRIPT) == codes
    for names in SENTENCES["months"].values():
        assert len(names) == len(set(names)) == 12


def test_every_category_has_a_name():
    named = {k.removeprefix("category_") for k in SENTENCES["sentences"] if k.startswith("category_")}
    assert named == set(models.Category.__args__)
