import json
import os
import socket
import threading
import time
from datetime import UTC, date, datetime, timedelta
from uuid import uuid4

import httpx
import pytest
import uvicorn
from fastapi.testclient import TestClient

import api.agent_routes as routes
import api.speech as speech
from agents.sarvam import SpendCapExceededError
from agents.sarvam.client import SarvamConfig
from api.db import Settings, set_owner
from api.main import create_app
from contracts import models as m


class FakeSarvam:
    """Stands in for Sarvam. Nothing leaves this computer."""

    calls = []
    fail = None
    slow = 0
    tools = None

    def __init__(self, spend_cap=None):
        self.config = SarvamConfig()
        self.closed = False

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def close(self):
        FakeSarvam.calls.append("close")

    def _call(self, name, *args):
        FakeSarvam.calls.append((name, repr(args)))
        time.sleep(FakeSarvam.slow)
        if FakeSarvam.fail:
            raise FakeSarvam.fail

    def decide(self, text, routes, instructions=None):
        self._call("prism", text)
        intents = {"get_safe_to_spend": "safe_to_spend", "check_affordability": "affordability",
                   "get_forecast": "forecast", "get_leaks": "leaks"}
        selected = intents[FakeSarvam.tools[0][0]]
        assert selected in routes and set(routes) == set(intents.values()) | {"multi"}
        return {selected: 0.9}

    def chat_completion(self, messages, *, tools=None, max_tokens=None, deadline_monotonic=None):
        self._call("105b", messages)
        if tools:
            assert {t["function"]["name"] for t in tools} == {n for n, _ in FakeSarvam.tools}
            return {
                "choices": [
                    {
                        "message": {
                            "tool_calls": [
                                {"function": {"name": n, "arguments": json.dumps(a)}}
                                for n, a in FakeSarvam.tools or []
                            ]
                        }
                    }
                ]
            }
        return {"choices": [{"message": {"content": "Small steady habits help."}}]}

    def synthesize_speech_safe(self, text, language, *, speaker=None):
        FakeSarvam.calls.append(("speak", text))
        return None, "SARVAM_UNAVAILABLE"


@pytest.fixture(autouse=True)
def fake(monkeypatch):
    FakeSarvam.calls, FakeSarvam.fail = [], None
    FakeSarvam.slow, FakeSarvam.tools = 0, [("get_safe_to_spend", {})]
    monkeypatch.setattr(routes, "SarvamClient", FakeSarvam)
    monkeypatch.setattr(speech, "SarvamClient", FakeSarvam)
    monkeypatch.setenv("SARVAM_DAILY_CAP_PAISE", "100")
    return FakeSarvam


def settings(**kw):
    kw = {"demo_limit": 100000, "account_limit": 100000, "agent_ip_limit": 100000} | kw
    return Settings(os.environ["TEST_DATABASE_URL"], **kw)


@pytest.fixture(scope="module")
def client():
    with TestClient(create_app(settings()), client=(uuid4().hex, 1)) as c:
        yield c


class Person:
    def __init__(self, c, path="/demo/session", consent=False):
        self.c = c
        self.auth = {"Authorization": "Bearer " + c.post(path).json()["token"]}
        if consent:
            self.consent(True)

    def consent(self, granted):
        body = {
            "purpose": "sarvam_text",
            "policy_version": "1",
            "language": "en-IN",
            "granted": granted,
        }
        assert self.post("/consents", body).status_code == 204

    def get(self, url):
        return self.c.get(url, headers=self.auth)

    def post(self, url, body=None, key=None):
        headers = self.auth | {"Idempotency-Key": str(key or uuid4())}
        return self.c.post(url, headers=headers, json=body)

    def ask(self, question, language="en-IN", key=None):
        res = self.post(
            "/agents/ask", {"question": question, "language": language}, key
        )
        assert res.status_code == 200, res.text
        assert res.headers["content-type"].startswith("text/event-stream")
        return parse(res.text)


def parse(text):
    events = []
    for block in text.strip().split("\n\n"):
        if block.startswith(":"):
            continue
        name, data = block.split("\n")
        model = {"event: step": m.AgentStep, "event: answer": m.AgentAnswer}[name]
        events.append(model.model_validate_json(data.removeprefix("data: ")))
    steps, answer = events[:-1], events[-1]
    assert [s.seq for s in steps] == list(range(1, len(steps) + 1))
    assert isinstance(answer, m.AgentAnswer)
    return steps, answer


# ---------- forecast, spending, leaks ----------


def test_demo_numbers_agree_everywhere(client):
    me = Person(client)
    safe = me.get("/safe-to-spend").json()
    flow = me.get("/forecast").json()
    assert safe["safe_today_paise"] == 190000
    assert flow["base"]["days"][0]["safe_paise"] == 190000
    assert flow["base"]["days"][0]["date"] == date_ist()
    # The rent bill falls on its own day, and income on payday.
    days = {d["date"]: d for d in flow["base"]["days"]}
    assert days[date_ist(3)]["bills"][0]["amount_paise"] == 800000
    assert days[date_ist(10)]["income_paise"] == 6000000
    assert safe["next_income_date"] == date_ist(10)

    ask = {
        "item": "phone",
        "price_paise": 2500000,
        "essential": False,
        "language": "en-IN",
    }
    verdict = me.post("/affordability", ask).json()
    assert (verdict["verdict"], verdict["wait_until"]) == ("WAIT", date_ist(10))
    body = {
        "language": "en-IN",
        "purchase": {
            "item": "phone",
            "price_paise": 2500000,
            "buy_on": verdict["wait_until"],
        },
    }
    later = me.post("/forecast", body).json()
    assert later["with_purchase"]["runs_out_on"] is None
    body["purchase"]["buy_on"] = date_ist()
    assert me.post("/forecast", body).json()["with_purchase"][
        "runs_out_on"
    ] == date_ist(3)


def date_ist(days=0):
    now = datetime.now(UTC) + timedelta(hours=5, minutes=30)
    return (now.date() + timedelta(days=days)).isoformat()


def test_demo_history_gives_leaks_with_real_evidence(client):
    me = Person(client)
    leaks = m.LeakList.model_validate(me.get("/leaks").json())
    assert leaks.items and leaks.total_yearly_paise == sum(
        i.yearly_paise for i in leaks.items
    )
    for proof in leaks.items[0].evidence:
        assert me.get(f"/transactions/{proof.transaction_id}").status_code == 200
    spending = m.Spending.model_validate(me.get("/spending").json())
    assert spending.items
    other = Person(client)
    assert other.get(f"/transactions/{proof.transaction_id}").status_code == 404


def test_private_account_starts_empty_and_asks(client):
    me = Person(client, "/account")
    assert me.get("/transactions").json() == {"items": []}
    assert me.get("/leaks").json()["items"] == []
    flow = me.get("/forecast").json()
    assert flow["status"] == "need_info" and flow["base"] is None


@pytest.mark.parametrize("buy_on", [-1, 30, 400])
def test_forecast_refuses_dates_outside_the_chart(client, buy_on):
    body = {
        "language": "en-IN",
        "purchase": {"item": "x", "price_paise": 100, "buy_on": date_ist(buy_on)},
    }
    res = Person(client).post("/forecast", body)
    assert (res.status_code, res.json()["error"]["code"]) == (422, "VALIDATION")


@pytest.mark.parametrize("url", ["/forecast", "/spending", "/leaks"])
def test_insights_need_a_session(client, url):
    assert client.get(url).status_code == 401


# ---------- the agent stream ----------


def test_agents_answer_with_the_same_number_as_home(client, fake):
    steps, answer = Person(client, consent=True).ask("How much can I spend today?")
    assert answer.safe_to_spend.safe_today_paise == 190000
    assert "₹1,900" in answer.reply_text and answer.reduced_reason is None
    assert {s.engine for s in steps} >= {"sarvam-prism", "sarvam-105b", "code"}
    assert fake.calls[-1] == "close"


@pytest.mark.parametrize("path", ["/demo/session", "/account"])
def test_nothing_is_sent_without_consent(client, fake, path):
    me = Person(client, path)
    steps, answer = me.ask("Can I buy a phone for 2000?")
    assert fake.calls == [] and answer.reduced_reason == "CONSENT_REQUIRED"
    assert {s.engine for s in steps} == {"code"}
    me.consent(True)
    me.consent(False)
    assert me.ask("How much today?")[1].reduced_reason == "CONSENT_REQUIRED"
    assert fake.calls == []


def test_repeat_gives_the_saved_answer_without_steps_or_models(client, fake):
    me, key = Person(client, consent=True), uuid4()
    first = me.ask("How much today?", key=key)[1]
    count = len(fake.calls)
    steps, again = me.ask("How much today?", key=key)
    assert (steps, again, len(fake.calls)) == ([], first, count)
    changed = me.post(
        "/agents/ask", {"question": "Another?", "language": "en-IN"}, key
    )
    assert changed.json()["error"]["code"] == "IDEMPOTENCY_CONFLICT"
    # The same key from somebody else is their own question.
    assert Person(client).ask("How much today?", key=key)[1].answer_id != first.answer_id


def test_a_key_used_by_another_route_is_refused(client):
    me, key = Person(client), uuid4()
    body = {"item": "a", "price_paise": 1, "essential": False, "language": "en-IN"}
    assert me.post("/affordability", body, key).status_code == 200
    res = me.post("/agents/ask", {"question": "hi", "language": "en-IN"}, key)
    assert res.status_code == 409


def test_cap_off_limits_and_failures_still_answer(client, fake, monkeypatch):
    me = Person(client, consent=True)
    monkeypatch.setenv("SARVAM_DAILY_CAP_PAISE", "0")
    answer = me.ask("How much today?")[1]
    assert answer.reduced_reason == "SPEND_CAP_REACHED" and "₹1,900" in answer.reply_text
    assert fake.calls == []
    monkeypatch.setenv("SARVAM_DAILY_CAP_PAISE", "100")
    fake.fail = RuntimeError("down")
    answer = me.ask("How much today?")[1]
    assert answer.reduced_reason == "SARVAM_UNAVAILABLE" and "₹1,900" in answer.reply_text
    fake.fail = SpendCapExceededError(
        "cap", requested_paise=1, spent_paise=100, cap_paise=100, day_ist=date.today()
    )
    assert me.ask("How much today?")[1].reduced_reason == "SPEND_CAP_REACHED"


def test_hourly_limit_turns_the_models_off_not_the_answer(fake):
    with TestClient(create_app(settings(agent_user_limit=1))) as c:
        me = Person(c, consent=True)
        assert me.ask("How much today?")[1].reduced_reason is None
        count = len(fake.calls)
        limited = me.ask("How much today?")[1]
        assert limited.reduced_reason == "RATE_LIMITED" and "₹1,900" in limited.reply_text
        assert len(fake.calls) == count
        assert Person(c, consent=True).ask("How much?")[1].reduced_reason is None


def test_money_moves_are_refused(client, fake):
    answer = Person(client, consent=True).ask("Send 500 rupees to Ravi")[1]
    assert answer.kind == "refused" and answer.reduced_reason is None
    assert [c for c in fake.calls if c != "close"] == []


def test_question_is_never_stored(client):
    me = Person(client)
    answer = me.ask("How much today? secretword")[1]
    with settings().connect() as db:
        set_owner(db, me_id(me))
        row = db.execute(
            "SELECT a::text FROM agent_answers a WHERE id=%s", (answer.answer_id,)
        ).fetchone()
    assert row and "secretword" not in row[0]


def me_id(me):
    from hashlib import sha256

    token = me.auth["Authorization"].split()[1]
    digest = sha256(token.encode()).digest()
    with settings().connect() as db:
        db.execute("SELECT set_config('app.token_hash',%s,true)", (digest.hex(),))
        return db.execute(
            "SELECT user_id FROM sessions WHERE token_hash=%s", (digest,)
        ).fetchone()[0]


# ---------- spoken answers ----------


def test_speech_hides_a_typed_item_and_belongs_to_one_person(client, fake):
    fake.tools = [("check_affordability", {"item": "ring for Meera"})]
    me = Person(client, consent=True)
    answer = me.ask("Can I buy a ring for Meera for 1500?")[1]
    assert answer.affordability.price_paise == 150000
    assert "Meera" in answer.reply_text
    url = f"/agents/answers/{answer.answer_id}/speech"
    reply = m.SpeechResponse.model_validate(me.post(url).json())
    assert reply.text == answer.reply_text
    said = [c[1] for c in fake.calls if c[0] == "speak"][0]
    assert "Meera" not in said and "₹1,500" in said and answer.coach_text in said
    assert Person(client).post(url).status_code == 404
    assert me.post(f"/agents/answers/{uuid4()}/speech").status_code == 404


def test_demo_leaks_need_consent_before_they_are_spoken(client, fake):
    me = Person(client)
    for question, error in [
        ("How much today?", "SARVAM_UNAVAILABLE"),
        ("Find my money leaks", "CONSENT_REQUIRED"),
    ]:
        answer = me.ask(question)[1]
        reply = me.post(f"/agents/answers/{answer.answer_id}/speech").json()
        assert reply["audio_error"] == error
    assert len([c for c in fake.calls if c[0] == "speak"]) == 1


# ---------- a real server: visitors who leave ----------


@pytest.fixture
def server():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    app = create_app(settings())
    srv = uvicorn.Server(
        uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
    )
    thread = threading.Thread(target=srv.run)
    thread.start()
    while not srv.started:
        time.sleep(0.05)
    with httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=20) as c:
        yield c
    srv.should_exit = True
    thread.join()


def test_leaving_stops_the_models_and_the_key_works_again(server, fake):
    fake.slow = 0.6
    me, key = Person(server, consent=True), uuid4()
    body = {"question": "How much today?", "language": "en-IN"}
    headers = me.auth | {"Idempotency-Key": str(key)}
    with server.stream("POST", "/agents/ask", json=body, headers=headers) as res:
        # Steps arrive while the work is still going on.
        assert "started" in next(res.iter_text())
    busy = me.post("/agents/ask", body, key)
    assert (busy.status_code, busy.headers["retry-after"]) == (429, "3")
    time.sleep(1.5)
    assert [c[0] for c in fake.calls if c != "close"] == ["prism"]
    assert fake.calls[-1] == "close"
    fake.slow = 0
    assert "₹1,900" in me.ask("How much today?", key=key)[1].reply_text


def test_waiting_keeps_the_connection_open(server, fake, monkeypatch):
    monkeypatch.setattr(routes, "KEEP_ALIVE_S", 0.1)
    fake.slow = 0.4
    me = Person(server, consent=True)
    res = me.post("/agents/ask", {"question": "How much?", "language": "en-IN"})
    assert ": working\n\n" in res.text and parse(res.text)[1].kind == "answer"


def test_an_abandoned_question_can_be_asked_again(client):
    me, key, owner = Person(client), uuid4(), None
    first = me.ask("How much today?", key=key)[1]
    owner = me_id(me)

    def set_age(seconds):
        with settings().connect() as db:
            set_owner(db, owner)
            db.execute(
                """UPDATE agent_answers SET answer=NULL,
                started_at=now()-make_interval(secs=>%s) WHERE key=%s""",
                (seconds, key),
            )

    set_age(5)
    body = {"question": "How much today?", "language": "en-IN"}
    assert me.post("/agents/ask", body, key).status_code == 429
    set_age(300)
    assert me.ask("How much today?", key=key)[1].answer_id != first.answer_id


def test_coach_has_its_own_daily_share(client, monkeypatch):
    """One busy network must not use up the money kept for spoken answers."""
    budgets = []

    def build(*, spend_cap):
        budgets.append(spend_cap)
        return FakeSarvam(spend_cap=spend_cap)

    monkeypatch.setattr(routes, "SarvamClient", build)
    person = Person(client, consent=True)
    person.ask("How much can I spend today?")
    assert (budgets[0].scope, budgets[0].sub_cap_paise) == ("coach:paise", 25)
    assert budgets[0].network_allowance == 5 and budgets[0].network_scope.startswith("coach:paise:daily:")

    monkeypatch.setenv("COACH_DAILY_CAP_PAISE", "0")
    answer = person.ask("How much can I spend today?")[-1]
    assert len(budgets) == 1
    assert answer.reduced_reason == "SPEND_CAP_REACHED" and "₹" in answer.reply_text


def test_withdrawn_consent_stops_later_model_calls_and_keeps_the_calculated_answer(server, fake):
    fake.slow = 0.4
    me = Person(server, consent=True)
    body = {"question": "How much today?", "language": "en-IN"}
    headers = me.auth | {"Idempotency-Key": str(uuid4())}
    chunks: list[str] = []
    withdrawn = False
    with server.stream("POST", "/agents/ask", json=body, headers=headers) as res:
        assert res.status_code == 200
        for chunk in res.iter_text():
            chunks.append(chunk)
            if not withdrawn and "sarvam-prism" in chunk and '"status":"started"' in chunk.replace(" ", ""):
                # "started" is sent just before the call. Withdraw only once the first call is running.
                deadline = time.monotonic() + 10
                while not any(c[0] == "prism" for c in list(fake.calls) if c != "close"):
                    assert time.monotonic() < deadline, "the first model call never came"
                    time.sleep(0.01)
                me.consent(False)
                withdrawn = True
    fake.slow = 0
    assert withdrawn
    steps, answer = parse("".join(chunks))
    model_calls = [c[0] for c in fake.calls if c != "close"]
    assert model_calls == ["prism"]
    assert "₹1,900" in answer.reply_text
    assert answer.coach_text is None
    assert answer.reduced_reason == "CONSENT_REQUIRED"


def test_failed_consent_read_counts_as_no_consent():
    class BrokenSettings:
        def connect(self):
            raise RuntimeError("consent store unavailable")

    assert routes._saved_text_consent(BrokenSettings(), uuid4())() is False
