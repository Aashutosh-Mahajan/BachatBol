import pytest

from agents.voice.parser import parse_spoken_expenses


@pytest.mark.parametrize("word", ["bharwaya", "rahenge", "hai", "keemat", "भरवाया", "रहेंगे", "है", "कीमत"])
def test_spoken_item_omits_verbs_without_changing_amount(word):
    item, = parse_spoken_expenses(f"Nimbus {word} 125")
    assert item.merchant == "Nimbus"
    assert item.amount_paise == 12500
