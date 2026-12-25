"""Run from the repo root: python -m pytest contracts"""
import json
import re
from pathlib import Path

import pytest
from pydantic import ValidationError

from contracts import models
from contracts.export import OUT, schema_text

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
