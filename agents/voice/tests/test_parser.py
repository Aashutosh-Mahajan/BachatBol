"""70+ English, Hindi, and Hinglish spoken-expense test cases for agents.voice."""
from __future__ import annotations

import pytest

from agents.voice import parse_spoken_expenses


CASES: list[tuple[str, str, list[int]]] = [
    # --- English basic & currency formats ---
    ("chai 30", "en-IN", [3000]),
    ("spent Rs 250 on auto", "en-IN", [25000]),
    ("paid ₹450 for lunch", "en-IN", [45000]),
    ("INR 120 coffee", "en-IN", [12000]),
    ("bought groceries for 1,250", "en-IN", [125000]),
    ("spent 1.5k on shoes", "en-IN", [150000]),
    ("2k for wifi bill", "en-IN", [200000]),
    ("paid 1,25,000 for rent", "en-IN", [12500000]),
    ("1.25 lakh hospital bill", "en-IN", [12500000]),
    ("paid 99.50 for snacks", "en-IN", [9950]),
    ("fifty paise", "en-IN", [50]),
    ("two hundred and fifty", "en-IN", [25000]),
    ("a hundred and twenty", "en-IN", [12000]),
    ("two hundred fifty for dinner", "en-IN", [25000]),
    ("three thousand for electricity", "en-IN", [300000]),
    ("uber ride 340", "en-IN", [34000]),
    ("swiggy order 499", "en-IN", [49900]),
    ("zomato 280", "en-IN", [28000]),
    ("cinema ticket 350", "en-IN", [35000]),
    ("medicines 180", "en-IN", [18000]),
    ("petrol 1000", "en-IN", [100000]),
    # --- Hinglish & compound amounts (incl. bare sawa/paune & 21-99) ---
    ("dhai sau ka lunch", "en-IN", [25000]),
    ("dedh sau auto", "en-IN", [15000]),
    ("sawa sau", "en-IN", [12500]),
    ("sawa lakh", "en-IN", [12500000]),
    ("paune sau", "en-IN", [7500]),
    ("dhai hazaar shopping", "en-IN", [250000]),
    ("dedh hazaar petrol", "en-IN", [150000]),
    ("saadhe teen sau groceries", "en-IN", [35000]),
    ("sawa do sau chai snacks", "en-IN", [22500]),
    ("paune do sau metro", "en-IN", [17500]),
    ("do sau pachaas swiggy", "en-IN", [25000]),
    ("do sau paintees", "en-IN", [23500]),
    ("paanch sau kirana", "en-IN", [50000]),
    ("pachaas rupaye chai", "en-IN", [5000]),
    ("chalees rupaye bus", "en-IN", [4000]),
    # --- Hindi Devanagari & Indic digits (incl. 21-99) ---
    ("चाय 20", "hi-IN", [2000]),
    ("₹२५० का खाना", "hi-IN", [25000]),
    ("ढाई सौ का राशन", "hi-IN", [25000]),
    ("डेढ़ सौ ऑटो", "hi-IN", [15000]),
    ("दो सौ पचास रुपये दवाई", "hi-IN", [25000]),
    ("दो सौ पैंतीस", "hi-IN", [23500]),
    ("पैंतालीस रुपये", "hi-IN", [4500]),
    ("तीन हज़ार बिजली बिल", "hi-IN", [300000]),
    ("साढ़े चार सौ सब्जी", "hi-IN", [45000]),
    ("सौ रुपये मेट्रो", "hi-IN", [10000]),
    # --- Multiple spends in one sentence ---
    ("chai 30 and auto 90", "en-IN", [3000, 9000]),
    ("chai 30, metro 60, lunch 180", "en-IN", [3000, 6000, 18000]),
    ("auto 80 aur breakfast 120", "en-IN", [8000, 12000]),
    ("चाय 20 और ऑटो 80", "hi-IN", [2000, 8000]),
    ("दूध 60, सब्जी 140 और ब्रेड 45", "hi-IN", [6000, 14000, 4500]),
    # --- Counts, times, dates, units, identifiers ---
    ("2 coffees for 300", "en-IN", [30000]),
    ("3 samosas 45 rupees", "en-IN", [4500]),
    ("9 baje chai 20", "en-IN", [2000]),
    ("2 pm", "en-IN", []),
    ("2 kg", "en-IN", []),
    ("24 december", "en-IN", []),
    ("bus number 335", "en-IN", []),
    # --- Self-corrections ---
    ("no, 300 not 200", "en-IN", [30000]),
    ("lunch 200, no 300", "en-IN", [30000]),
    ("spent 200 on lunch, sorry, 300", "en-IN", [30000]),
    ("200 nahi, 300 auto", "en-IN", [30000]),
    ("auto 150, sorry 180", "en-IN", [18000]),
    ("nahi 400 nahi 350", "en-IN", [35000]),
    ("ऑटो 200, नहीं 150", "hi-IN", [15000]),
    # --- Money received (NOT spend) -> [] ---
    ("received 5000 from papa", "en-IN", []),
    ("salary 50000 aayi", "en-IN", []),
    ("papa ne 500 diye", "en-IN", []),
    ("Rahul returned 200", "en-IN", []),
    # --- Hypothetical / future / negated / not bought -> [] ---
    ("", "en-IN", []),
    ("   ", "en-IN", []),
    ("hello there", "en-IN", []),
    ("if I buy headphones for 2000", "en-IN", []),
    ("what if I spend 500 today", "en-IN", []),
    ("can I buy a phone for 25000", "en-IN", []),
    ("I want a phone for 25000", "en-IN", []),
    ("I will buy shoes for 2000 tomorrow", "en-IN", []),
    ("should we buy shoes for 2000", "en-IN", []),
    ("kya mujhe 2000 ka phone lena chahiye", "en-IN", []),
    ("agar main 500 kharch karu", "en-IN", []),
    ("didn't buy the 500 shirt", "en-IN", []),
    ("अगर मैं 2000 का फोन लूँ", "hi-IN", []),
    ("मैं कल फोन खरीदूंगा 25000", "hi-IN", []),
]


@pytest.mark.parametrize("transcript,lang,expected_paise", CASES)
def test_spoken_expense_table(transcript: str, lang: str, expected_paise: list[int]) -> None:
    spends = parse_spoken_expenses(transcript, language=lang)
    assert [s.amount_paise for s in spends] == expected_paise
    for s in spends:
        assert isinstance(s.amount_paise, int)
        assert s.amount_paise > 0
        assert 0.0 <= s.confidence <= 1.0


def test_whole_word_matching_and_huge_amount_cap() -> None:
    cola = parse_spoken_expenses("cola 40")[0]
    assert cola.category == "food"
    assert cola.merchant != "Ola"

    assert parse_spoken_expenses("opened account") == []

    crore = parse_spoken_expenses("add 1 crore")[0]
    assert crore.amount_paise == 1_000_000_000
    assert crore.confidence <= 0.65

    chai = parse_spoken_expenses("chai 30")[0]
    assert chai.category == "food"

    bare = parse_spoken_expenses("300")[0]
    assert bare.merchant is None
    assert bare.confidence <= 0.65

    swiggy = parse_spoken_expenses("swiggy 499")[0]
    assert swiggy.merchant == "Swiggy"
    assert swiggy.category == "food"
    assert swiggy.confidence >= 0.8
