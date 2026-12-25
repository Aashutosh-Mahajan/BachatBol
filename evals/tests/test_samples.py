"""The demo samples match the shared formats, and their expected totals follow plan section 3."""
import json
from datetime import datetime

import pytest

from contracts.models import AffordabilityRequest, CaptureNotification
from evals.e2e.run_e2e import IST, SAMPLES, payload

SPEC = json.loads(SAMPLES.read_text(encoding="utf-8"))
SEED = SPEC["seed"]
UPLOADS = [(s["id"], u) for s in SPEC["samples"] for u in s["uploads"]]
DEVICE = "00000000-0000-4000-8000-000000000001"


def test_the_seven_samples_from_the_plan():
    assert [s["id"] for s in SPEC["samples"]] == [
        "payment", "repost", "bank_copy", "identical_pair", "refund", "otp", "scam"]


@pytest.mark.parametrize("name, upload", UPLOADS)
def test_upload_matches_the_contract(name, upload):
    CaptureNotification.model_validate_json(json.dumps(payload(upload, datetime.now(IST), datetime.now(IST), DEVICE)))


@pytest.mark.parametrize("sample", SPEC["samples"], ids=lambda s: s["id"])
def test_each_upload_has_an_outcome_and_blocked_samples_upload_nothing(sample):
    assert len(sample["uploads"]) == len(sample["expected"]["outcomes"])
    assert bool(sample["uploads"]) != ("blocked_on_phone" in sample)


@pytest.mark.parametrize("buy", SPEC["purchases"], ids=lambda b: b["item"])
def test_purchase_matches_the_contract(buy):
    AffordabilityRequest(item=buy["item"], price_paise=buy["price_paise"], essential=buy["essential"], language="hi-IN")


def test_expected_totals_follow_the_plan_formula():
    reserved = sum(b["amount_paise"] for b in SEED["bills"]) + SEED["goal_set_aside_paise"] + SEED["buffer_paise"]
    days, balance, spent, seen = SEED["next_income_in_days"], SEED["balance_paise"], 0, set()
    essentials = SEED["daily_essentials_paise"] * days
    for sample in SPEC["samples"]:
        for upload in sample["uploads"]:
            if upload["ref_id"] in seen:
                continue
            seen.add(upload["ref_id"])
            if upload["direction"] == "debit":
                balance, spent = balance - upload["amount_paise"], spent + upload["amount_paise"]
            else:
                balance += upload["amount_paise"]
        free = balance - reserved
        safe = max(0, min(free, (free + spent) // days - spent, free - essentials))
        want = sample["expected"]
        assert (want["spent_today_paise"], want["safe_today_paise"]) == (spent, safe), sample["id"]


def test_expected_verdicts_follow_the_plan_rules():
    """Verdicts after all samples. The next cycle repeats the same set-asides, with 30 days of essentials."""
    reserved = sum(b["amount_paise"] for b in SEED["bills"]) + SEED["goal_set_aside_paise"] + SEED["buffer_paise"]
    kept = sum(t["amount_paise"] * (-1 if t["direction"] == "debit" else 1) for t in SPEC["final_transactions"])
    daily = SEED["daily_essentials_paise"]
    spare = SEED["balance_paise"] + kept - reserved - daily * SEED["next_income_in_days"]
    spare_next = SEED["next_income_paise"] - reserved - daily * 30
    assert spare_next == 3700000
    for buy in SPEC["purchases"]:
        price = buy["price_paise"]
        fits_now = price <= spare or (buy["essential"] and price <= daily)
        want = "BUY" if fits_now else "WAIT" if price <= spare_next else "SKIP"
        assert buy["exact"]["verdict"] == want, buy["item"]
    assert {b["exact"]["verdict"] for b in SPEC["purchases"]} == {"BUY", "WAIT", "SKIP"}
