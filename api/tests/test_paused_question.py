"""A purchase without a price pauses the graph in Postgres and carries on when the price comes."""

from datetime import timedelta
from uuid import uuid4

from api.cleanup import cleanup
from api.db import set_owner
from api.tests.test_agents import (  # noqa: F401  (fixtures)
    Person,
    client,
    fake,
    me_id,
    parse,
    settings,
)

TABLES = ("checkpoints", "checkpoint_blobs", "checkpoint_writes")


def rows(me, extra="true"):
    with settings().connect() as db:
        set_owner(db, me_id(me))
        return [
            row[0]
            for table in TABLES
            for row in db.execute(f"SELECT to_jsonb(x)::text FROM {table} x WHERE {extra}").fetchall()
        ]


def reply(me, answer, text, key=None):
    return me.post(f"/agents/answers/{answer.answer_id}/reply", {"reply": text}, key)


def test_the_price_is_asked_for_and_then_used(client, fake):
    fake.tools = [("check_affordability", {"item": "phone"})]
    me = Person(client, consent=True)
    steps, asked = me.ask("Can I buy a phone? secretword")
    assert (asked.kind, asked.waiting_for) == ("clarify", "price")
    assert not any(s.agent == "buy_advisor" for s in steps)
    saved = rows(me)
    assert saved and not any("secretword" in r for r in saved)
    # bytea is shown as hex in jsonb.
    assert not any("secretword".encode().hex() in r for r in saved)

    # Another account cannot answer it, and a reply that is not a price changes nothing.
    assert reply(Person(client), asked, "18000").status_code == 404
    assert reply(me, asked, "not sure").status_code == 422
    assert reply(me, asked, "-500").status_code == 422

    key = uuid4()
    first = reply(me, asked, "18,000", key)
    steps, answer = parse(first.text)
    assert answer.kind == "answer" and answer.waiting_for is None
    assert "₹18,000" in answer.reply_text and "phone" in answer.reply_text
    assert [s.agent for s in steps][:2] == ["planner", "planner"]
    assert rows(me) == []
    # The same key again gives the saved answer. A new one finds nothing waiting.
    assert parse(reply(me, asked, "18,000", key).text) == ([], answer)
    assert reply(me, asked, "18,000").status_code == 404


def test_it_also_works_without_the_models_and_for_small_prices(client):
    me = Person(client)
    asked = me.ask("Can I buy this?")[1]
    assert asked.waiting_for == "price" and asked.reduced_reason == "CONSENT_REQUIRED"
    answer = parse(reply(me, asked, "40").text)[1]
    assert answer.affordability.verdict == "BUY" and "₹40" in answer.reply_text


def test_nothing_waits_after_other_questions(client):
    me = Person(client)
    assert me.ask("How much can I spend today?")[1].waiting_for is None
    assert me.ask("Can I buy a phone for ₹18,000?")[1].kind == "answer"
    assert rows(me) == []


def test_a_question_nobody_answers_goes_after_a_day(client):
    old, new = Person(client), Person(client)
    for me in (old, new):
        assert me.ask("Can I buy this?")[1].waiting_for == "price"
    with settings().connect() as db:
        set_owner(db, me_id(old))
        for table in TABLES:
            db.execute(f"UPDATE {table} SET created_at = created_at - %s", (timedelta(hours=25),))
    cleanup(settings())
    assert rows(old) == [] and rows(new)


def test_deleting_the_account_deletes_what_waits(client):
    me = Person(client, "/account")
    assert me.ask("Can I buy this?")[1].waiting_for == "price"
    owner = me_id(me)
    assert client.delete("/account", headers=me.auth).status_code == 204
    with settings().connect() as db:
        set_owner(db, owner)
        for table in TABLES:
            assert db.execute(f"SELECT count(*) FROM {table}").fetchone()[0] == 0
