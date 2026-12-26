"""POST /goals/{id}/own-voice through the real client. Fake transport: nothing reaches Sarvam."""
import base64
import logging
import os
from hashlib import sha256
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient

from api.db import Settings, migrate, set_owner
from api.main import create_app
from api.own_voice import _allowed, reminder, sarvam_own_voice
from api.spend_cap import PostgresSpendCapStore
from api.tests.test_voice import _make_wav

pytestmark = pytest.mark.skipif(not os.getenv("TEST_DATABASE_URL"), reason="TEST_DATABASE_URL not set")
CLIP = _make_wav(12.0)
SOUND = base64.b64encode(b"RIFFsound").decode()


def spoken(request):
    return httpx.Response(200, json={"audio_b64": SOUND, "audio": SOUND, "request_id": "r1"})


class Api:
    def __init__(self, answer=spoken, consent=True):
        self.settings = Settings(os.environ["TEST_DATABASE_URL"], demo_limit=100000)
        self.calls = []

        def handle(request):
            self.calls.append(request)
            return answer(request)

        app = create_app(self.settings)
        app.state.own_voice = sarvam_own_voice(self.settings, transport=httpx.MockTransport(handle))
        self.http = TestClient(app, client=(str(uuid4()), 1))
        self.auth = {"Authorization": "Bearer " + self.http.post("/demo/session").json()["token"]}
        goal = {"name": "Secret Name", "target_paise": 5_000_000, "target_date": None,
                "set_aside_per_cycle_paise": 0, "saved_paise": 1_200_000}
        self.goal = self.http.post("/goals", headers=self.keyed(), json=goal).json()["id"]
        if consent:
            self.allow(True)

    def keyed(self, key=None):
        return {**self.auth, "Idempotency-Key": key or str(uuid4())}

    def allow(self, granted):
        body = {"purpose": "sarvam_own_voice", "granted": granted, "policy_version": "1", "language": "en-IN"}
        assert self.http.post("/consents", headers=self.keyed(), json=body).status_code == 204

    def say(self, key=None, clip=CLIP, kind="audio/wav", language="en-IN", goal=None, auth=None):
        headers = self.keyed(key) if auth is None else {**auth, "Idempotency-Key": str(uuid4())}
        return self.http.post(f"/goals/{goal or self.goal}/own-voice", headers=headers,
                              data={"language": language}, files={"file": ("v.wav", clip, kind)})

    def spent(self):
        return PostgresSpendCapStore(self.settings, 1).spent_today_paise()


@pytest.fixture(scope="module", autouse=True)
def tables():
    migrate(Settings(os.environ["TEST_DATABASE_URL"]))


@pytest.fixture(autouse=True)
def environment(monkeypatch):
    monkeypatch.setenv("SARVAM_API_KEY", "test-only")
    monkeypatch.setenv("SARVAM_DAILY_CAP_PAISE", "100000000")
    monkeypatch.setenv("OWN_VOICE_DAILY_CAP_PAISE", "100000000")
    monkeypatch.setenv("VOICE_PER_IP_PER_HOUR", "100000")


def test_the_reminder_comes_back_as_sound_and_text():
    api = Api()
    before = api.spent()
    body = api.say().json()
    assert body["text"] == "A reminder about your goal: you have saved ₹12,000 of ₹50,000. ₹38,000 to go."
    assert body["audio_url"] == "data:audio/wav;base64," + SOUND and body["audio_error"] is None
    sent = api.calls[0].read()
    assert api.calls[0].url.path == "/voices/clone"
    assert b'name="ref_audio"' in sent and CLIP in sent
    assert b"voice_id" not in sent, "no voice is saved at Sarvam"
    assert body["text"].encode() in sent and b"Secret Name" not in sent
    assert api.spent() - before == 16  # 78 characters at Rs 2 per 1,000, rounded up


def test_a_full_size_clip_from_the_app_gets_through():
    clip = _make_wav(14.9, 24_000)
    assert len(clip) > 700_000
    api = Api()
    assert api.say(clip=clip).json()["audio_error"] is None
    assert clip in api.calls[0].read()


def test_hindi_and_the_other_languages():
    api = Api()
    hindi = api.say(language="hi-IN").json()
    assert hindi["language"] == "hi-IN" and "₹38,000 बाकी" in hindi["text"]
    tamil = api.say(language="ta-IN").json()
    assert tamil["language"] == "en-IN" and tamil["text"].startswith("A reminder")


def test_a_finished_goal():
    api = Api()
    goal = {"name": "Done", "target_paise": 100_000, "target_date": None, "set_aside_per_cycle_paise": 0,
            "saved_paise": 100_000}
    done = api.http.post("/goals", headers=api.keyed(), json=goal).json()["id"]
    assert api.say(goal=done).json()["text"] == "Well done! You have saved all ₹1,000 for your goal."
    assert "₹1,000" in api.say(goal=done, language="hi-IN").json()["text"]


def test_a_goal_with_nothing_saved_yet():
    class Goal:
        status, saved_paise, target_paise = "no_date", 0, 2_400_000

    for language in ("en-IN", "hi-IN"):
        text = reminder(Goal, language)[0]
        assert "₹24,000" in text and "₹0" not in text


def test_nothing_is_sent_without_consent_or_after_it_is_withdrawn():
    api = Api(consent=False)  # A demo is asked too.
    first = api.say().json()
    assert first["audio_error"] == "CONSENT_REQUIRED" and first["audio_url"] is None
    api.allow(True)
    assert api.say().json()["audio_error"] is None
    api.allow(False)
    assert api.say().json()["audio_error"] == "CONSENT_REQUIRED"
    assert len(api.calls) == 1


def test_consent_withdrawn_while_the_request_waits(monkeypatch):
    api = Api()
    answers = iter([True, False])
    monkeypatch.setattr("api.own_voice._allowed", lambda settings, user: next(answers))
    assert api.say().json()["audio_error"] == "CONSENT_REQUIRED"
    assert api.calls == []


def test_a_failed_consent_read_counts_as_no():
    class Broken:
        def connect(self):
            raise RuntimeError("no database")

    assert _allowed(Broken(), uuid4()) is False


def test_other_voice_consents_do_not_count():
    api = Api(consent=False)
    for purpose in ("sarvam_voice", "sarvam_text"):
        body = {"purpose": purpose, "granted": True, "policy_version": "1", "language": "en-IN"}
        api.http.post("/consents", headers=api.keyed(), json=body)
    assert api.say().json()["audio_error"] == "CONSENT_REQUIRED" and api.calls == []


@pytest.mark.parametrize("clip,kind,status", [
    (_make_wav(4.0), "audio/wav", 422), (_make_wav(16.0), "audio/wav", 422), (b"", "audio/wav", 422),
    (b"https://example.com/a.wav", "audio/wav", 422), (CLIP, "audio/webm", 415), (CLIP, "text/plain", 415),
    (b"RIFF" + b"0" * 1_000_001, "audio/wav", 413), (b"RIFF" + b"0" * 2_000_000, "audio/wav", 413),
])
def test_bad_clips_are_refused_before_any_call(clip, kind, status):
    api = Api()
    assert api.say(clip=clip, kind=kind).status_code == status
    assert api.calls == []


def test_another_persons_goal_is_not_found():
    mine, other = Api(), Api()
    assert other.say(goal=mine.goal).status_code == 404
    assert other.calls == []


def test_a_double_tap_costs_once():
    api, key = Api(), str(uuid4())
    before = api.spent()
    assert api.say(key=key).status_code == 200
    assert api.say(key=key).status_code == 409
    assert len(api.calls) == 1 and api.spent() - before == 16


@pytest.mark.parametrize("name", ["OWN_VOICE_DAILY_CAP_PAISE", "SARVAM_DAILY_CAP_PAISE", "SARVAM_API_KEY"])
def test_off_until_it_is_set_up(monkeypatch, name):
    api = Api()
    monkeypatch.delenv(name)
    body = api.say().json()
    assert body["audio_error"] == "SARVAM_UNAVAILABLE" and body["text"] and api.calls == []


def test_its_own_cap_stops_it(monkeypatch):
    api = Api()
    monkeypatch.setenv("OWN_VOICE_DAILY_CAP_PAISE", "15")
    assert api.say().json()["audio_error"] == "SPEND_CAP_REACHED"
    assert api.calls == []


def test_the_hourly_limit(monkeypatch):
    monkeypatch.setenv("VOICE_PER_USER_PER_HOUR", "1")
    api = Api()
    assert api.say().json()["audio_error"] is None
    assert api.say().json()["audio_error"] == "RATE_LIMITED"
    assert len(api.calls) == 1


@pytest.mark.parametrize("answer", [
    lambda r: httpx.Response(402, json={"error": {"message": "x"}}),
    lambda r: httpx.Response(503, json={}), lambda r: httpx.Response(200, json={}),
    lambda r: httpx.Response(200, json={"audio_b64": "%%%"}), lambda r: httpx.Response(200, text="no"),
])
def test_a_failure_still_gives_the_text(answer):
    api = Api(answer)
    reply = api.say()
    assert reply.status_code == 200
    assert reply.json()["audio_url"] is None and reply.json()["audio_error"] and "₹12,000" in reply.json()["text"]
    assert len(api.calls) == 1, "no second paid try"


def test_the_clip_is_never_stored_or_logged(caplog):
    caplog.set_level(logging.DEBUG)

    def broken(request):
        raise RuntimeError("clip " + base64.b64encode(CLIP[:60]).decode())

    for api in (Api(), Api(broken)):
        api.say()
        with api.settings.connect() as db:
            tables = [r[0] for r in db.execute(
                "SELECT table_name FROM information_schema.tables WHERE table_schema='public'").fetchall()]
            token = api.auth["Authorization"].split()[1]
            digest = sha256(token.encode()).digest()
            db.execute("SELECT set_config('app.token_hash',%s,true)", (digest.hex(),))
            owner = db.execute("SELECT user_id FROM sessions WHERE token_hash=%s", (digest,)).fetchone()[0]
            set_owner(db, owner)
            assert db.execute("SELECT count(*) FROM requests").fetchone()[0] >= 3, "the rows must be visible here"
            for table in tables:
                for row in db.execute(f'SELECT t::text FROM "{table}" t').fetchall():
                    assert SOUND not in row[0] and base64.b64encode(CLIP[:60]).decode() not in row[0], table
    assert base64.b64encode(CLIP[:60]).decode() not in caplog.text
    assert "RIFF" not in caplog.text


def test_reminder_never_shows_less_than_zero():
    class Goal:
        status, saved_paise, target_paise = "no_date", 900, 500

    assert "₹0 to go" in reminder(Goal, "en-IN")[0]
