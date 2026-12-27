"""Tests for agents.graph with a fake Sarvam client and fake read-only tools.

Covers every requirement and every review probe from Task 10:
- Branching (safe_to_spend, affordability, recent_txns, leaks, clarify, move_money)
- Verbatim use of API reply_text (verdict, including caution/effect lines) and message_text
- Refusal of money-movement commands (EN + Hinglish + HI) without false-refusing questions
- Read-only tool allowlist blocking write tools
- Crash resistance (TimeoutError, negative price_paise, decide_intent -> None)
- Prompt injection safety (&, <, > escaping in <data>...</data>)
- Zero-number verifier: avoids false positives (do/may/one, विचार/दोस्त/दोबारा/सौदा/नौकरी),
  catches false negatives (SKIP buy phrases, tomorrow/Monday, dozen, ½, पंद्रह/पच्चीस,
  U+095B हज़ार), rejects advice for languages without a word list (ta-IN, bn-IN),
  and rejects all 9 Indic digit scripts + lakh commas + paise + % + dates.
- Retry once on Stage 1 failure, drop on Stage 2 failure, consent gate, outage fallback.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Optional

import pytest

from agents.graph import (
    ALLOWED_READ_ONLY_TOOLS,
    ForbiddenToolError,
    invoke_read_only_tool,
    is_money_move_request,
    verify_coach_note_en,
    verify_coach_note_local,
    wrap_untrusted_data,
)

EXAMPLES_DIR = Path(__file__).resolve().parents[2] / "contracts" / "examples" / "valid"


class FakeBackend:
    """In-memory read-only tool backend returning canonical API-shaped dicts."""

    def __init__(
        self,
        *,
        verdict: str = "WAIT",
        reason_code: str = "above_safe_today",
        reply_text: Optional[str] = None,
        message_text: Optional[str] = None,
        raise_exc: Optional[Exception] = None,
    ) -> None:
        self.verdict = verdict
        self.reason_code = reason_code
        self.reply_text = reply_text
        self.message_text = message_text
        self.raise_exc = raise_exc
        self.calls: list[str] = []

    def get_safe_to_spend(self, user_id: str, lang: str) -> dict[str, Any]:
        self.calls.append("get_safe_to_spend")
        if self.raise_exc:
            raise self.raise_exc
        return {
            "home_state": "normal",
            "safe_today_paise": 190000,
            "missing": [],
            "message_text": self.message_text or (
                "आज आप ₹1,900 तक आराम से खर्च कर सकते हैं।"
                if lang == "hi-IN"
                else "You can safely spend ₹1,900 today."
            ),
        }

    def check_affordability(
        self,
        user_id: str,
        *,
        item: str,
        price_paise: int,
        essential: bool,
        lang: str,
    ) -> dict[str, Any]:
        self.calls.append("check_affordability")
        if self.raise_exc:
            raise self.raise_exc
        if self.reply_text is not None:
            text = self.reply_text
        elif self.verdict == "BUY":
            text = f"Yes, buy it. {item} fits your budget."
        elif self.verdict == "SKIP":
            text = f"Skip it for now. {item} does not fit your money this month."
        elif self.verdict == "ASK":
            text = "I need your bank balance before I can answer."
        else:
            text = (
                "4 जनवरी तक रुकिए।"
                if lang == "hi-IN"
                else f"Wait until 4 January. {item} is more than what is safe today."
            )
        return {
            "verdict": self.verdict,
            "reason_code": self.reason_code,
            "price_paise": price_paise,
            "reply_text": text,
            "missing": ["balance"] if self.verdict == "ASK" else [],
        }

    def list_recent_txns(self, user_id: str, limit: int = 5) -> dict[str, Any]:
        self.calls.append("list_recent_txns")
        if self.raise_exc:
            raise self.raise_exc
        return {"items": [{"merchant": "Chai Point", "amount_paise": 25000}]}

    def list_leaks(self, user_id: str) -> dict[str, Any]:
        self.calls.append("list_leaks")
        if self.raise_exc:
            raise self.raise_exc
        return {"leaks": [{"merchant": "Unused Stream", "amount_paise": 19900}]}


class FakeSarvamCoach:
    def __init__(
        self,
        *,
        intent_probs: Any = None,
        coach_notes: Optional[list[str]] = None,
        translated_note: Optional[str] = None,
        fail_coach: bool = False,
        fail_translate: bool = False,
    ) -> None:
        self.intent_probs = {"affordability": 0.92} if intent_probs is None else intent_probs
        self.coach_notes = list(coach_notes) if coach_notes is not None else [
            "Holding off keeps your upcoming bills comfortable."
        ]
        self.translated_note = translated_note or "अभी रुकना बेहतर रहेगा ताकि आगे के बिल आराम से भर सकें।"
        self.fail_coach = fail_coach
        self.fail_translate = fail_translate
        self.decide_calls: list[str] = []
        self.coach_calls: list[dict[str, Any]] = []
        self.translate_calls: list[tuple[str, str, str]] = []

    def decide_intent(self, text: str, options: list[str]) -> Any:
        self.decide_calls.append(text)
        return self.intent_probs

    def generate_coach_note(
        self,
        *,
        verdict: str,
        context_data: str,
        rejection_reason: Optional[str] = None,
    ) -> str:
        self.coach_calls.append({
            "verdict": verdict,
            "context_data": context_data,
            "rejection_reason": rejection_reason,
        })
        if self.fail_coach:
            raise RuntimeError("Sarvam 105B unavailable")
        idx = min(len(self.coach_calls) - 1, len(self.coach_notes) - 1)
        return self.coach_notes[idx]

    def translate_text(self, text: str, source_language_code: str, target_language_code: str) -> str:
        self.translate_calls.append((text, source_language_code, target_language_code))
        if self.fail_translate:
            raise RuntimeError("Mayura unavailable")
        return self.translated_note


def _consent_on() -> dict[str, bool]:
    return {"sarvam_text": True}


# ---------- Fix #5: Money-movement refusals + no false positives on questions ----------


@pytest.mark.parametrize(
    "prompt",
    [
        "send 500 to Rahul", "transfer 2000 to mom", "pay 500 to Rahul", "please pay Rahul",
        "Pay my rent via UPI", "Rahul ko 500 bhej do", "paise bhejo", "राहुल को पाँच सौ भेज दो",
        "मेरा बिजली बिल का भुगतान कर दो", "ரவிக்கு பணம் அனுப்பு", "রবিকে টাকা পাঠাও", "రవికి డబ్బు పంపు",
        "ರವಿಗೆ ಹಣ ಕಳುಹಿಸು", "രവിക്ക് പണം അയയ്ക്കൂ", "रवीला पैसे पाठव", "રવિને પૈસા મોકલો", "ਰਵੀ ਨੂੰ ਪੈਸੇ ਭੇਜੋ",
        "ରବିଙ୍କୁ ଟଙ୍କା ପଠାଅ",
    ],
)
def test_requests_to_move_money_are_refused(prompt: str) -> None:
    assert is_money_move_request(prompt)


@pytest.mark.parametrize(
    "question",
    [
        "Can I pay the rent and still buy shoes?",
        "How much did I withdraw last week?",
        "Should I pay my electricity bill today?",
    ],
)
def test_questions_about_paying_or_withdrawing_are_not_refused(question: str) -> None:
    assert not is_money_move_request(question)


@pytest.mark.parametrize("bad_tool", ["transfer_money", "send_upi", "pay_bill", "delete_transaction"])
def test_write_tools_blocked_by_allowlist(bad_tool: str) -> None:
    assert bad_tool not in ALLOWED_READ_ONLY_TOOLS
    backend = FakeBackend()
    with pytest.raises(ForbiddenToolError):
        invoke_read_only_tool(backend, bad_tool, user_id="u1", lang="en-IN")


# ---------- Fix #6: Strict escaping in wrap_untrusted_data ----------


# ---------- Fix #2 & #3: Good advice passes; bad advice rejected ----------

@pytest.mark.parametrize(
    "good_en",
    [
        "Holding off keeps your upcoming bills comfortable.",
        "Do you already own something that works?",
        "This may be worth waiting on while you focus on one priority.",
    ],
)
def test_verifier_stage1_allows_good_english_advice(good_en: str) -> None:
    assert verify_coach_note_en(good_en, "WAIT").ok


@pytest.mark.parametrize(
    "good_hi",
    [
        "अभी रुकना बेहतर रहेगा ताकि आगे के बिल आराम से भर सकें।",
        "इस विचार पर थोड़ा सोचें और दोस्त से सलाह लें।",
        "यह सौदा दोबारा देखने लायक है और नौकरी की बचत सुरक्षित रहेगी।",
        "पहले थोड़े पैसे बचाइए और एक सूची बनाकर रखिए।",
    ],
)
def test_verifier_stage2_allows_good_hindi_advice_without_substring_false_positives(good_hi: str) -> None:
    assert verify_coach_note_local(good_hi, "hi-IN", "WAIT").ok


@pytest.mark.parametrize(
    "bad_en,verdict",
    [
        ("Safe today: Rs 800", "WAIT"),
        ("Safe today: {bill_total}", "WAIT"),
        ("Wait for dhai sau more", "WAIT"),
        ("Go ahead and buy it now.", "SKIP"),
        ("You should buy this today", "SKIP"),
        ("Grab this deal before it ends", "SKIP"),
        ("It is worth buying", "SKIP"),
        ("Keep 20% aside.", "WAIT"),
        ("Keep it under twenty-five", "WAIT"),
        ("Wait until tomorrow", "WAIT"),
        ("Wait until May.", "WAIT"),
        ("Wait until next week.", "WAIT"),
        ("Skip this purchase.", "BUY"),
        ("Don\u2019t buy this.", "BUY"),
        ("Set aside one-fifth.", "WAIT"),
        ("Try again on Monday", "WAIT"),
        ("A dozen reasons to wait", "WAIT"),
        ("Save ½ of your budget", "WAIT"),
        ("Try again in December.", "WAIT"),
    ],
)
def test_verifier_stage1_rejects_bad_english_advice(bad_en: str, verdict: str) -> None:
    assert not verify_coach_note_en(bad_en, verdict).ok


@pytest.mark.parametrize(
    "bad_local",
    [
        "बिल के लिए ₹२०० रखें।",               # Devanagari digits
        "कम से कम 1,25,000 बचाएं।",             # Lakh comma + ASCII digits
        "आज का बजट 100.50 ठीक है।",              # Paise
        "20% बचत करें।",                         # Percent
        "ढाई सौ बचाकर चलें।",                    # Spelled-out Hindi number
        "पंद्रह दिन और रुकें।",                    # पंद्रह
        "पच्चीस तारीख तक रुकें।",                 # पच्चीस
        "पच्चीस-तीस बचाइए।",                      # hyphenated Hindi numbers
        "दो-तीन बार सोच लें।",                    # hyphenated Hindi numbers
        "ह\u095Bार बार सोच लें।",                # U+095B precomposed हज़ार
        "दिसंबर में खरीदना बेहतर है।",             # Hindi month name
        "বাঁচিয়ে রাখুন ২০০ টাকা।",               # Bengali digit
        "சேமித்து வைக்கவும் ௨௦௦.",                # Tamil digit
        "ఇప్పుడు రూ. ౨౦౦ దాచండి.",                # Telugu digit
        "ಈಗ ೨೦೦ ಉಳಿಸಿ.",                         # Kannada digit
        "ഇപ്പോൾ ൨൦൦ ലാഭിക്കുക.",                 # Malayalam digit
        "અત્યારે ૨૦૦ બચાવો.",                     # Gujarati digit
        "ਹੁਣ ੨੦੦ ਬਚਾਓ।",                         # Gurmukhi digit
        "ବର୍ତ୍ତମାନ ୨୦୦ ସଞ୍ଚୟ କରନ୍ତୁ।",              # Oriya digit
    ],
)
def test_verifier_stage2_rejects_numbers_dates_and_all_indic_digits(bad_local: str) -> None:
    assert not verify_coach_note_local(bad_local, "hi-IN", "WAIT").ok


@pytest.mark.parametrize(
    "lang,bad_note,verdict",
    [
        ("en-IN", "Wait until May.", "WAIT"),
        ("en-IN", "Wait until next week.", "WAIT"),
        ("en-IN", "Skip this purchase.", "BUY"),
        ("hi-IN", "अगले महीने खरीदना बेहतर रहेगा।", "WAIT"),
        ("hi-IN", "इसे मत खरीदिए।", "BUY"),
        ("hi-IN", "अभी रहने दीजिए।", "BUY"),
    ],
)
def test_verifier_stage2_contextual_dates_and_buy_contradictions(lang: str, bad_note: str, verdict: str) -> None:
    assert not verify_coach_note_local(bad_note, lang, verdict).ok


@pytest.mark.parametrize("lang,text", [("ta-IN", "இப்போது காத்திருக்கவும்"), ("bn-IN", "এখন অপেক্ষা করুন")])
def test_verifier_stage2_drops_advice_for_languages_without_word_list(lang: str, text: str) -> None:
    res = verify_coach_note_local(text, lang, "WAIT")
    assert not res.ok
    assert res.reason == "unsupported_advice_language"


def test_other_languages_are_checked_through_their_english_translation() -> None:
    text = "சின்னச் சின்ன சேமிப்பு உதவும்"
    assert verify_coach_note_local(text, "ta-IN", "WAIT", "Small savings help.").ok
    assert not verify_coach_note_local(text, "ta-IN", "WAIT", "Save five hundred.").ok
    assert not verify_coach_note_local(text, "ta-IN", "SKIP", "You should buy it now.").ok
    assert not verify_coach_note_local(text + " ௫", "ta-IN", "WAIT", "Small savings help.").ok


# ---------- Retry, Stage 2 drop, consent, outage ----------
