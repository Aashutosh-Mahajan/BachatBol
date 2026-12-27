"""Which category fits a shop nobody has marked yet? Two Sarvam models suggest; the person decides.

1. EmbeddingGemma 2 compares the name with the shops this person already marked.
2. Prism chooses a category for the names that are like none of them, or says that it cannot tell.

Only shop names leave the server, never amounts, dates or accounts. A name is data: Prism can only
answer with one of our options, so text inside a name cannot make it do anything else.
"""
import re

from agents.sarvam import SarvamError

MAX_SHOPS = 8
MAX_KNOWN = 40
# Measured on 17 invented pairs, 27 December 2026: the same shop scored 0.874 to 0.935, different
# shops that share a word 0.799 to 0.856. A name below the limit goes to Prism.
SIMILAR = 0.87
CLEAR_LEAD = 0.02  # over the best shop of any other category
SURE = 0.70  # judgement

UNKNOWN = "cannot_tell"
OPTIONS = {
    "food": "Restaurant, cafe, tea stall, bakery or food delivery",
    "groceries": "Grocery, kirana, vegetable, milk or supermarket shop",
    "travel": "Cab, bus, train, flight, fuel, parking or toll",
    "bills": "Electricity, water, gas, phone, internet or other utility",
    "rent": "House rent or a landlord",
    "shopping": "Clothes, electronics, home goods or an online store",
    "health": "Pharmacy, doctor, hospital or laboratory",
    "education": "School, college, coaching, books or a course",
    "entertainment": "Cinema, streaming, games, music or events",
    UNKNOWN: "A person's name, or nothing in the name shows what is sold",
}


def may_send(name):
    """UPI ids, phone and account numbers stay here. They point to a person, not to a kind of shop."""
    return bool(name and name.strip()) and "@" not in name and not re.search(r"\d(?:[\s-]?\d){5,}", name)


def _similar(client, names, known):
    """{name: (category, known shop)} for names clearly like one marked shop."""
    marked = list(known.items())[-MAX_KNOWN:]
    # Both sides are the same kind of text, so both get the same prefix.
    vectors = client.embed([f"title: none | text: {n}" for n in [*names, *(shop for shop, _ in marked)]])
    found = {}
    for name, vector in zip(names, vectors):
        scores = sorted(
            ((sum(a * b for a, b in zip(vector, other)), category, shop)
             for other, (shop, category) in zip(vectors[len(names):], marked)),
            reverse=True,
        )
        score, category, shop = scores[0]
        rival = next((s for s, c, _ in scores if c != category), -1.0)
        if score >= SIMILAR and score - rival >= CLEAR_LEAD:
            found[name] = (category, shop)
    return found


def _decided(client, names):
    questions = {
        f"shop_{i}": {
            "type": "choice",
            "instructions": f"What kind of payment is the shop with number {i} in the list?",
            "criteria": OPTIONS,
        }
        for i in range(len(names))
    }
    state = "Shop names from an Indian person's payments:\n" + "\n".join(
        f"{i}: {' '.join(n.split())[:80]}" for i, n in enumerate(names)
    )
    answers = client.decide_systemone(state, questions).get("answers")
    found = {}
    for i, name in enumerate(names):
        answer = answers.get(f"shop_{i}") if isinstance(answers, dict) else None
        scores = answer.get("probabilities") if isinstance(answer, dict) else None
        if not isinstance(scores, dict):
            continue
        scores = {k: v for k, v in scores.items() if k in OPTIONS and isinstance(v, (int, float))}
        best = max(scores, key=scores.get, default=UNKNOWN)
        if best != UNKNOWN and scores[best] >= SURE:
            found[name] = best
    return found


def suggest_categories(client, names, known):
    """[(name, category, similar shop or None)]. Raises SarvamError only when neither model answered."""
    names = [n for n in names if may_send(n)][:MAX_SHOPS]
    known = {n: c for n, c in known.items() if may_send(n)}
    if not names:
        return []
    similar, decided, failure, answered = {}, {}, None, False
    if known:
        try:
            similar = _similar(client, names, known)
            answered = True
        except SarvamError as exc:
            failure = exc
    rest = [n for n in names if n not in similar]
    if rest:
        try:
            decided = _decided(client, rest)
            answered = True
        except SarvamError as exc:
            failure = exc
    if not answered:
        raise failure
    return [(n, *similar[n]) if n in similar else (n, decided[n], None) for n in names if n in similar or n in decided]
