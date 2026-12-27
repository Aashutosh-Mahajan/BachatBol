"""POST /agents/heard and spends spoken in Tamil. Fake transport: nothing reaches Sarvam."""
import json
import logging
import os
from datetime import UTC, datetime
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient

from api.db import Settings, set_owner
from api.main import create_app
from api.spoken_question import sarvam_question
from api.tests.test_agents import me_id
from api.tests.test_voice import _make_wav
from api.voice_provider import sarvam_voice

pytestmark = pytest.mark.skipif(not os.getenv("TEST_DATABASE_URL"), reason="TEST_DATABASE_URL not set")
CLIP = _make_wav(6.0)


class Api:
    def __init__(self, replies, consent=True):
        self.settings = Settings(os.environ["TEST_DATABASE_URL"], demo_limit=100000)
        self.calls = []

        def handle(request):
            self.calls.append(request)
            answer = replies[request.url.path]
            return answer if isinstance(answer, httpx.Response) else httpx.Response(200, json=answer)

        app = create_app(self.settings)
        transport = httpx.MockTransport(handle)
        app.state.question_reader = sarvam_question(self.settings, transport=transport)
        app.state.voice_processor = sarvam_voice(self.settings, transport=transport)
        self.http = TestClient(app, client=(str(uuid4()), 1))
        self.auth = {"Authorization": "Bearer " + self.http.post("/demo/session").json()["token"]}
        if consent:
            body = {"purpose": "sarvam_voice", "granted": True, "policy_version": "1", "language": "ta-IN"}
            assert self.http.post("/consents", headers=self.key(), json=body).status_code == 204

    def key(self, value=None):
        return {**self.auth, "Idempotency-Key": value or str(uuid4())}

    def ask(self, key=None):
        return self.http.post("/agents/heard", headers=self.key(key), files={"file": ("a.wav", CLIP, "audio/wav")})

    def spend(self):
        meta = {"duration_ms": 6000, "language_hint": "ta-IN", "intent_hint": "expense",
                "recorded_at": datetime.now(UTC).isoformat()}
        return self.http.post("/captures/voice", headers=self.key(), data={"meta": json.dumps(meta)},
                              files={"file": ("a.wav", CLIP, "audio/wav")})


def stt(text, language="ta-IN"):
    return {"/speech-to-text": {"request_id": "r", "transcript": text, "language_code": language}}


@pytest.fixture(autouse=True)
def environment(monkeypatch):
    monkeypatch.setenv("SARVAM_API_KEY", "test-only")
    monkeypatch.setenv("SARVAM_DAILY_CAP_PAISE", "100000000")
    monkeypatch.setenv("VOICE_DAILY_CAP_PAISE", "100000000")
    monkeypatch.setenv("VOICE_PER_IP_PER_HOUR", "100000")


def test_the_question_comes_back_once_and_is_kept_nowhere(caplog):
    caplog.set_level(logging.DEBUG)
    api, key = Api(stt("இன்று secretword எவ்வளவு?")), str(uuid4())
    reply = api.ask(key)
    assert reply.status_code == 200 and reply.json() == {"question": "இன்று secretword எவ்வளவு?"}
    assert reply.headers["cache-control"] == "no-store"
    assert api.ask(key).status_code == 409 and len(api.calls) == 1
    assert "secretword" not in caplog.text
    with api.settings.connect() as db:
        set_owner(db, me_id(api))
        for table in ("requests", "captures", "accounts", "agent_answers"):
            assert not db.execute(f"SELECT 1 FROM {table} x WHERE x::text LIKE '%secretword%'").fetchall()


def test_no_consent_silence_and_an_outage(monkeypatch):
    api = Api(stt("x"), consent=False)
    assert api.ask().status_code == 403 and api.calls == []
    assert Api(stt("  ")).ask().status_code == 422
    assert Api({"/speech-to-text": httpx.Response(503, json={})}).ask().status_code == 503
    monkeypatch.setenv("VOICE_DAILY_CAP_PAISE", "0")
    api = Api(stt("x"))
    assert api.ask().status_code == 503 and api.calls == []


def test_a_tamil_spend_becomes_a_draft_and_a_changed_number_stays_blank():
    said = stt("டீக்கு 30 ரூபாய்")
    api = Api(said | {"/translate": {"translated_text": "30 rupees for tea"}})
    drafts = [r["draft"]["proposed"] for r in api.spend().json()["results"]]
    assert [(d["amount_paise"], d["category"]) for d in drafts] == [(3000, "food")]
    api = Api(said | {"/translate": {"translated_text": "350 rupees for tea"}})
    assert [r["draft"]["proposed"]["amount_paise"] for r in api.spend().json()["results"]] == [None]
    api = Api(said | {"/translate": httpx.Response(503, json={})})
    assert api.spend().status_code == 503 and api.http.get("/drafts", headers=api.auth).json()["items"] == []
