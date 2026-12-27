"""Questions in the ten Indian languages, answered without a model."""
import pytest

from agents.team.planning import _keyword_fallback_tools
from agents.team.tools import extract_price_from_question, read_price_reply

BUY = [
    ("hi-IN", "क्या मैं ₹18,000 का फ़ोन खरीद सकता हूँ?"),
    ("ta-IN", "நான் ₹18,000 போன் வாங்கலாமா?"),
    ("bn-IN", "আমি কি ₹18,000 এর ফোন কিনতে পারি?"),
    ("te-IN", "నేను ₹18,000 ఫోన్ కొనవచ్చా?"),
    ("kn-IN", "ನಾನು ₹18,000 ಫೋನ್ ಖರೀದಿಸಬಹುದೇ?"),
    ("ml-IN", "എനിക്ക് ₹18,000 ഫോൺ വാങ്ങാമോ?"),
    ("mr-IN", "मी ₹18,000 चा फोन विकत घेऊ का?"),
    ("gu-IN", "શું હું ₹18,000 નો ફોન ખરીદી શકું?"),
    ("pa-IN", "ਕੀ ਮੈਂ ₹18,000 ਦਾ ਫ਼ੋਨ ਖਰੀਦ ਸਕਦਾ ਹਾਂ?"),
    ("od-IN", "ମୁଁ ₹18,000 ର ଫୋନ୍ କିଣିପାରିବି କି?"),
]


@pytest.mark.parametrize("language,question", BUY)
def test_a_purchase_is_understood_in_every_language(language, question):
    assert extract_price_from_question(question) == 1_800_000
    assert [name for name, _ in _keyword_fallback_tools(question, language)] == ["check_affordability"]


@pytest.mark.parametrize("text", [
    "₹2 லட்சம்", "₹2 লাখ", "₹2 లక్షలు", "₹2 ಲಕ್ಷ", "₹2 ലക്ഷം", "₹2 लाखांचा", "₹2 લાખ", "₹2 ਲੱਖ", "₹2 ଲକ୍ଷ", "₹2 लाख",
])
def test_a_number_word_after_the_amount_is_never_lost(text):
    assert extract_price_from_question(text) == 20_000_000
    assert read_price_reply(text.removeprefix("₹")) == 20_000_000


@pytest.mark.parametrize("reply,paise", [
    ("18,000", 1_800_000), ("₹18,000", 1_800_000), ("40", 4_000), ("99.50/-", 9_950), ("18k", 1_800_000),
    ("௧௮௦", 18_000), ("two", None), ("-500", None), ("$40", None), ("0", None), ("20 or 30", None), ("2 kg", None),
])
def test_a_price_reply_is_read_or_refused(reply, paise):
    assert read_price_reply(reply) == paise


@pytest.mark.parametrize("key", ["ask_price", "spoken_item", "cannot_move_money", "please_clarify"])
def test_the_coachs_own_lines_are_in_the_persons_language(key):
    from typing import get_args

    from agents.graph.templates import render_sentence
    from contracts.models import Language

    languages = [x for x in get_args(Language) if x != "en-IN"]
    lines = {render_sentence(key, language) for language in languages}
    assert len(languages) == 10 and render_sentence(key, "en-IN") not in lines
