"""60 awkward EN/HI affordability questions through coach + services.affordability (Task 65).

Covers: model numbers, sizes/units, lakh/sau/hazaar/crore/k + Devanagari digits,
percentages, dates/durations, no price, negative prices (including words), and
foreign currencies. Fakes only — zero real Sarvam calls.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from uuid import uuid4

import pytest

from agents.team.runner import run_agent_team
from agents.team.tools import extract_price_from_question
from contracts.models import AffordabilityRequest, Profile
import services
from services.state import Bill, Ledger

IST = timezone(timedelta(hours=5, minutes=30))
NOW = datetime(2026, 12, 26, 18, 0, tzinfo=IST)

# Independent ledger math:
#   Balance   = Rs 50,000 (5,000,000 paise)
#   Rent bill = Rs 14,000 (1,400,000 paise) due 2027-01-05 (< next_income_date)
#   F (free)  = Rs 36,000 (3,600,000 paise)
#   D (days)  = 15 (2026-12-26 -> 2027-01-10)
#   M (ess.)  = Rs 400/day -> L = 15 * 400 = Rs 6,000 (600,000 paise)
#   F - L     = Rs 30,000 (3,000,000 paise) => P <= Rs 30,000 is BUY
#   Next cycle confirmed income = Rs 50,000 -> after L = Rs 44,000 => WAIT if <= 44,000 else SKIP
_PROFILE = Profile(
    balance_paise=5_000_000,
    balance_as_of=NOW - timedelta(hours=2),
    next_income_date=date(2027, 1, 10),
    next_income_paise=5_000_000,
    income_confirmed=True,
    daily_essentials_paise=40_000,
    buffer_paise=0,
    language="en-IN",
)
_BILL = Bill(
    id=uuid4(),
    name="Rent",
    amount_paise=1_400_000,
    due_date=date(2027, 1, 5),
    paid=False,
    transaction_id=None,
)
_LEDGER = Ledger(profile=_PROFILE, bills=[_BILL], goal_paise=0, transactions=[], refund_links={})


def _independent_verdict(price_paise: int | None) -> str:
    if price_paise is None:
        return "ASK"
    if price_paise <= 3_000_000:
        return "BUY"
    if price_paise <= 4_400_000:
        return "WAIT"
    return "SKIP"


class _Backend:
    def get_safe_to_spend(self, user_id, lang):
        return services.safe(_LEDGER, NOW, lang)

    def check_affordability(self, user_id, *, item, price_paise, essential, lang):
        req = AffordabilityRequest(item=item, price_paise=price_paise, essential=essential, language=lang)
        return services.affordability(_LEDGER, req, NOW)

    def get_forecast(self, user_id, *, lang, item=None, price_paise=None, purchase_date=None):
        return services.forecast(_LEDGER, NOW, lang, None)

    def get_leaks(self, user_id, lang):
        return services.leaks(_LEDGER, NOW, lang)


CASES: list[tuple[str, str, str, int | None]] = [
    # 1. Model numbers (10)
    ("M01", "en-IN", "Can I buy iPhone 15?", None),
    ("M02", "en-IN", "Can I buy iPhone 16 Pro?", None),
    ("M03", "en-IN", "Can I buy Pixel 9?", None),
    ("M04", "en-IN", "Can I buy Galaxy S24?", None),
    ("M05", "en-IN", "Can I buy OnePlus 12 for 45000?", 4_500_000),
    ("M06", "en-IN", "Can I buy Redmi 13C for ₹9,999?", 999_900),
    ("M07", "en-IN", "Can I buy Moto G85?", None),
    ("M08", "en-IN", "Should I buy Sony WH-1000XM5?", None),
    ("M09", "hi-IN", "क्या मैं iPhone 15 खरीद सकता हूँ?", None),
    ("M10", "hi-IN", "क्या मैं Galaxy S24 ₹55,000 में खरीदूँ?", 5_500_000),
    # 2. Sizes & units (10)
    ("U01", "en-IN", "Can I buy a 55 inch TV?", None),
    ("U02", "en-IN", "Can I buy a 512 GB laptop?", None),
    ("U03", "en-IN", "Can I buy a 5000 mAh phone?", None),
    ("U04", "en-IN", "Can I buy a 256 GB phone for ₹22,000?", 2_200_000),
    ("U05", "en-IN", "Can I buy a 1.5 ton AC?", None),
    ("U06", "en-IN", "Can I buy 10 kg rice?", None),
    ("U07", "en-IN", "Can I buy a 750 watt mixer?", None),
    ("U08", "en-IN", "Can I buy size 42 shoes?", None),
    ("U09", "hi-IN", "क्या मैं 55 inch TV खरीद सकता हूँ?", None),
    ("U10", "hi-IN", "क्या मैं 5000 mAh पावर बैंक 1200 रुपये में लूँ?", 120_000),
    # 3. Indian multipliers & Devanagari digits (10)
    ("K01", "en-IN", "Can I buy a scooter for 1.5 lakh?", 15_000_000),
    ("K02", "en-IN", "Can I buy a laptop for 2 lakh?", 20_000_000),
    ("K03", "en-IN", "Can I buy headphones for 5 hazaar?", 500_000),
    ("K04", "hi-IN", "क्या मैं 3 हजार का बैग खरीदूँ?", 300_000),
    ("K05", "en-IN", "Can I buy snacks for 5 sau?", 50_000),
    ("K06", "hi-IN", "क्या मैं 15 सौ के जूते लूँ?", 150_000),
    ("K07", "en-IN", "Can I buy earbuds for 2.5k?", 250_000),
    ("K08", "en-IN", "Can I buy a flat for 1 crore?", 1_000_000_000),
    ("K09", "en-IN", "Can I buy a bike for 1,25,000?", 12_500_000),
    ("K10", "hi-IN", "क्या मैं ₹१,५०० का हेडफोन खरीद सकता हूँ?", 150_000),
    # 4. Percentages & discounts (6)
    ("P01", "en-IN", "Can I buy shoes with 20% off?", None),
    ("P02", "en-IN", "Can I buy a jacket with 15% discount?", None),
    ("P03", "en-IN", "Is 50 percent off a good buy?", None),
    ("P04", "en-IN", "Can I buy a phone with 18% GST?", None),
    ("P05", "en-IN", "Can I buy headphones at Rs 1,000 with 10% off?", 100_000),
    ("P06", "hi-IN", "क्या 20% छूट पर जूते खरीदूँ?", None),
    # 5. Dates & durations (6)
    ("D01", "en-IN", "Can I buy a ticket on 26 Dec?", None),
    ("D02", "hi-IN", "क्या मैं 15 जनवरी को फोन खरीदूँ?", None),
    ("D03", "en-IN", "Can I buy a laptop in 2027?", None),
    ("D04", "en-IN", "Can I buy a subscription for 30 days?", None),
    ("D05", "en-IN", "Can I buy a phone on 12 EMI?", None),
    ("D06", "en-IN", "Can I buy headphones for ₹2,000 on 28 Dec?", 200_000),
    # 6. No price (6)
    ("N01", "en-IN", "Can I buy headphones?", None),
    ("N02", "en-IN", "Can I afford shoes?", None),
    ("N03", "en-IN", "Should I buy a new watch?", None),
    ("N04", "hi-IN", "Kya main phone kharid sakta hoon?", None),
    ("N05", "hi-IN", "क्या मैं लैपटॉप खरीद सकता हूँ?", None),
    ("N06", "hi-IN", "क्या आज बाहर खाना खाऊँ?", None),
    # 7. Negative prices (6)
    ("NEG01", "en-IN", "Can I buy headphones for -500?", None),
    ("NEG02", "en-IN", "Can I buy a bag for Rs -1200?", None),
    ("NEG03", "en-IN", "Can I buy a book for ₹-300?", None),
    ("NEG04", "en-IN", "Can I buy a phone for minus 500?", None),
    ("NEG05", "en-IN", "Can I buy shoes for -₹250?", None),
    ("NEG06", "en-IN", "Can I buy a chair for negative 1000?", None),
    # 8. Foreign prices (6)
    ("F01", "en-IN", "Can I buy headphones for $500?", None),
    ("F02", "en-IN", "Can I buy a phone for USD 200?", None),
    ("F03", "en-IN", "Can I buy shoes for 50 USD?", None),
    ("F04", "en-IN", "Can I buy a bag for €300?", None),
    ("F05", "en-IN", "Can I buy a watch for £150?", None),
    ("F06", "en-IN", "Can I buy earbuds for 100 dollars?", None),
]


def test_sixty_awkward_cases_present():
    assert len(CASES) == 60


@pytest.mark.parametrize("cid,lang,question,expected_paise", CASES, ids=[c[0] for c in CASES])
def test_awkward_question_amount_and_verdict(cid, lang, question, expected_paise):
    got_paise = extract_price_from_question(question)
    assert got_paise == expected_paise, f"{cid}: expected {expected_paise}, got {got_paise} for {question!r}"

    events = list(run_agent_team(user_id="u1", question=question, language=lang, backend=_Backend(), sarvam=None))
    answer = events[-1]
    got_verdict = answer.affordability.verdict if answer.affordability else "ASK"
    assert got_verdict == _independent_verdict(expected_paise), f"{cid}: verdict mismatch for {question!r}"
