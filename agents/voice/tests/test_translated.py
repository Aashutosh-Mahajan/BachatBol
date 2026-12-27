"""Spoken spends in a language the parser has no words for, read from their English translation."""
from agents.voice import parse_translated_expenses


def amounts(said, english):
    return [None if s.amount_unclear else s.amount_paise for s in parse_translated_expenses(said, english)]


def test_a_number_the_person_said_is_kept():
    assert amounts("டீக்கு 30 ரூபாய், ஆட்டோவுக்கு 90 ரூபாய்", "30 rupees for tea and 90 rupees for auto") == [3000, 9000]
    assert amounts("চাল ₹১,২৫০", "Rice 1,250 rupees") == [125000]
    assert amounts("అద్దె 5 వేలు", "Rent 5 thousand") == [500000]


def test_a_number_the_translation_changed_or_added_is_left_for_the_person():
    assert amounts("டீக்கு 30 ரூபாய்", "350 rupees for tea") == [None]
    assert amounts("ચા માટે ત્રીસ રૂપિયા", "30 rupees for tea") == [None]


def test_digits_with_a_number_word_are_one_amount():
    from agents.voice import parse_spoken_expenses

    for text in ("rent 5 thousand", "किराया 5 हज़ार", "kiraya 5 hazaar"):
        assert [(s.amount_paise, s.amount_unclear) for s in parse_spoken_expenses(text)] == [(500000, False)]
    assert parse_spoken_expenses("saadhe 3 hazaar kiraya")[0].amount_unclear


def test_a_plan_is_not_a_spend():
    assert amounts("நான் 500 ரூபாய்க்கு காலணி வாங்கலாமா?", "Can I buy shoes for 500 rupees?") == []
