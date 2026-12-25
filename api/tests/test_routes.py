"""Exercise the HTTP and database boundary independent of the solver branch."""

import json
import os
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from api.db import Settings, set_owner
from api.main import create_app
from api.store import Store
from contracts import models as m


def example(name):
    return json.loads(
        (
            Path(__file__).parents[2] / "contracts/examples/valid" / (name + ".json")
        ).read_text(encoding="utf8")
    )


@pytest.fixture
def client(monkeypatch):
    def call(self, method, *args, **kwargs):
        snapshot = self.load()
        assert snapshot["goal_paise"] == 200000
        assert snapshot["bills"][0]["amount_paise"] == 800000
        if method == "capture":
            result = m.CaptureResult.model_validate(example("CaptureResult.created"))
            result.capture_id = args[1]
            return result
        if method == "safe":
            return m.SafeToSpend.model_validate(example("SafeToSpend.normal"))
        if method == "affordability":
            response = m.AffordabilityResponse.model_validate(
                example("AffordabilityResponse.buy_spare_money")
            )
            response.verdict_id = uuid4()
            return response
        raise AssertionError(method)

    monkeypatch.setattr(Store, "call", call)
    with TestClient(
        create_app(Settings(os.environ["TEST_DATABASE_URL"], demo_limit=100000)),
        client=(uuid4().hex, 1),
    ) as c:
        yield c


def login(client):
    session = m.DemoSession.model_validate(client.post("/demo/session").json())
    return {"Authorization": "Bearer " + session.token, "Idempotency-Key": str(uuid4())}


def test_demo_and_replay(client):
    a, b = login(client), login(client)
    profile = m.Profile.model_validate(client.get("/profile", headers=a).json())
    assert 600 <= (datetime.now(UTC) - profile.balance_as_of).total_seconds() < 660
    assert profile.balance_paise == 3000000
    assert profile.buffer_paise == 100000
    assert profile.daily_essentials_paise == 40000
    assert profile.next_income_paise == 6000000
    body = example("CaptureNotification.payment")
    endpoint = "/captures/notification"
    first = client.post(endpoint, json=body, headers=a)
    assert first.status_code == 200
    assert client.post(endpoint, json=body, headers=a).json() == first.json()
    assert (
        client.post(endpoint, json={**body, "amount_paise": 27}, headers=a).status_code
        == 409
    )
    assert (
        client.post(
            endpoint, json={**body, "raw_text": "never accepted"}, headers=a
        ).status_code
        == 422
    )
    manual = {
        **example("CaptureManual.auto_ride"),
        "event_time": datetime.now(UTC).isoformat(),
    }
    url = "/captures/" + first.json()["capture_id"]
    assert client.get(url, headers=b).status_code == 404
    assert client.get(url, headers=a).json()["results"] == [first.json()]
    assert client.post("/captures/manual", json=manual, headers=a).status_code == 409
    assert client.post("/captures/manual", json=manual, headers=b).status_code == 200


def test_private_consent_and_revoke(client):
    headers = login(client)
    digest = sha256(headers["Authorization"].split()[1].encode()).hexdigest()
    with client.app.state.settings.connect() as db:
        db.execute("SELECT set_config('app.token_hash',%s,true)", (digest,))
        owner = db.execute("SELECT user_id FROM sessions").fetchone()[0]
        set_owner(db, owner)
        db.execute("UPDATE users SET is_demo=false")

    def post(path, body):
        return client.post(
            path, json=body, headers={**headers, "Idempotency-Key": str(uuid4())}
        )

    payment = example("CaptureNotification.payment")
    endpoint = "/captures/notification"
    denied = post(endpoint, payment)
    assert denied.status_code == 403
    assert (
        m.ErrorResponse.model_validate(denied.json()).error.code == "CONSENT_REQUIRED"
    )
    consent = {
        "purpose": "notification_capture",
        "policy_version": "1",
        "language": "en-IN",
        "granted": True,
    }
    assert post("/consents", consent).status_code == 204
    assert post(endpoint, payment).status_code == 200
    assert post("/consents", {**consent, "granted": False}).status_code == 204
    assert post(endpoint, payment).status_code == 403


def test_profile_and_money_routes(client):
    a, b = login(client), login(client)
    profile = example("Profile.nothing_known")
    assert client.put("/profile", headers=a, json=profile).json() == profile
    assert client.get("/profile", headers=b).json() != profile
    # A demo starts with invented payments only, all of them before today.
    history = client.get("/transactions", headers=b).json()["items"]
    assert history and all(t["merchant"].startswith(("Sample", "Rent")) for t in history)
    assert client.get("/drafts", headers=b).json() == {"items": []}
    assert client.get("/transactions/" + str(uuid4()), headers=b).status_code == 404
    m.SafeToSpend.model_validate(client.get("/safe-to-spend", headers=b).json())
    request = example("AffordabilityRequest.headphones")
    response = client.post("/affordability", headers=b, json=request)
    m.AffordabilityResponse.model_validate(response.json())
    assert (
        client.post("/affordability", headers=b, json=request).json() == response.json()
    )


def test_speech_privacy(client, monkeypatch):
    from types import SimpleNamespace

    from api import speech
    from api.spend_cap import PostgresSpendCapStore

    headers = login(client)

    def post(path, body):
        return client.post(
            path, json=body, headers={**headers, "Idempotency-Key": str(uuid4())}
        )

    def fake(self, method, body, **kwargs):
        result = example("AffordabilityResponse.buy_spare_money")
        result.update(verdict_id=str(uuid4()), reply_text="Buy " + body.item)
        return m.AffordabilityResponse.model_validate(result)

    monkeypatch.setattr(Store, "call", fake)
    sent = []

    def synth(self, text, language, *, speaker=None):
        assert isinstance(self.spend_cap, PostgresSpendCapStore)
        sent.append(text)
        return SimpleNamespace(audio_bytes=b"RIFF", audio_base64="UklGRg=="), None

    monkeypatch.setattr(speech.SarvamClient, "synthesize_speech_safe", synth)
    monkeypatch.setenv("SARVAM_DAILY_CAP_PAISE", "100")
    body = example("AffordabilityRequest.headphones")
    body.update(item="zebra lamp", language="en-IN")
    result = post("/affordability", body).json()
    assert "zebra lamp" in result["reply_text"]
    req = {"verdict_id": result["verdict_id"], "language": "en-IN"}
    assert post("/speech", req).json()["audio_url"].startswith("data:audio/")
    assert sent == ["Buy This item"]
    digest = sha256(headers["Authorization"].split()[1].encode()).hexdigest()
    with client.app.state.settings.connect() as db:
        db.execute("SELECT set_config('app.token_hash',%s,true)", (digest,))
        owner = db.execute("SELECT user_id FROM sessions").fetchone()[0]
        set_owner(db, owner)
        db.execute("UPDATE users SET is_demo=false")
    assert post("/speech", req).json()["audio_error"] == "CONSENT_REQUIRED"
    assert len(sent) == 1


def test_stalled_speech_does_not_block_other_requests(monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event

    from api import speech

    pytest.importorskip("services", exc_type=ModuleNotFoundError)
    settings = Settings(os.environ["TEST_DATABASE_URL"], demo_limit=100000)
    budget = speech.PostgresSpendCapStore(settings, 100000)
    entered, release = Event(), Event()
    monkeypatch.setenv("SARVAM_DAILY_CAP_PAISE", "100000")

    def stalled(self, text, language, *, speaker=None):
        if not entered.is_set():
            self.spend_cap.reserve(5, "simulated-timeout")
            entered.set()
            assert release.wait(15)
            raise RuntimeError("simulate request rollback after dispatch")
        return None, "SARVAM_UNAVAILABLE"

    monkeypatch.setattr(speech.SarvamClient, "synthesize_speech_safe", stalled)
    with TestClient(create_app(settings), client=(uuid4().hex, 1), raise_server_exceptions=False) as c:
        headers = login(c)

        def post(path, data):
            return c.post(
                path, json=data, headers={**headers, "Idempotency-Key": str(uuid4())}
            )

        body = example("AffordabilityRequest.headphones")
        verdict = post("/affordability", body).json()
        req = {"verdict_id": verdict["verdict_id"], "language": body["language"]}
        before = budget.spent_today_paise()
        with ThreadPoolExecutor(3) as workers:
            first = workers.submit(post, "/speech", req)
            try:
                assert entered.wait(5)
                assert budget.spent_today_paise() == before + 5
                assert (
                    workers.submit(post, "/affordability", body)
                    .result(timeout=4)
                    .status_code
                    == 200
                )
                second = workers.submit(post, "/speech", req)
                assert (
                    second.result(timeout=4).json()["audio_error"]
                    == "SARVAM_UNAVAILABLE"
                )
            finally:
                release.set()
            assert first.result().status_code == 500
        assert speech.PostgresSpendCapStore(settings).spent_today_paise() == before + 5


@pytest.mark.parametrize("seconds", [5, 240, 300, 360])
def test_fast_clock(seconds):
    from datetime import UTC, datetime, timedelta

    pytest.importorskip("services", exc_type=ModuleNotFoundError)
    settings = Settings(os.environ["TEST_DATABASE_URL"], demo_limit=100000)
    with TestClient(create_app(settings)) as c:
        h = login(c)
        before = datetime.now(UTC)
        stamp = (before + timedelta(seconds=seconds)).isoformat()
        profile = c.get("/profile", headers=h).json()
        updated = c.put("/profile", headers=h, json={**profile, "balance_as_of": stamp})
        body = {**example("CaptureManual.auto_ride"), "event_time": stamp}
        start = len(c.get("/transactions", headers=h).json()["items"])
        first = c.post("/captures/manual", headers=h, json=body)
        assert (
            first.status_code == updated.status_code == (200 if seconds <= 300 else 422)
        )
        if seconds <= 300:
            assert (
                before
                <= datetime.fromisoformat(updated.json()["balance_as_of"])
                <= datetime.now(UTC)
            )
            assert (
                before
                <= datetime.fromisoformat(first.json()["transaction"]["event_time"])
                <= datetime.now(UTC)
            )
            assert (
                c.post("/captures/manual", headers=h, json=body).json() == first.json()
            )
            changed = {**body, "event_time": before.isoformat()}
            assert (
                c.post("/captures/manual", headers=h, json=changed).status_code == 409
            )
        assert len(
            c.get("/transactions", headers=h).json()["items"]
        ) == start + int(seconds <= 300)
        alert = {
            **example("CaptureNotification.payment"),
            "event_time": stamp,
            "posted_at": stamp,
            "confidence": 0.5,
            "balance_paise": None,
            "balance_as_of": None,
        }
        h["Idempotency-Key"] = str(uuid4())
        draft = c.post("/captures/notification", headers=h, json=alert).json()["draft"]
        h.update({"Idempotency-Key": str(uuid4()), "If-Match": str(draft["version"])})
        url = f"/drafts/{draft['id']}/confirm"
        confirm = {"final": body, "merge_into": None}
        saved = c.post(url, headers=h, json=confirm)
        assert saved.status_code == 200
        assert (
            before
            <= datetime.fromisoformat(saved.json()["transaction"]["event_time"])
            <= datetime.now(UTC)
        )
        assert c.post(url, headers=h, json=confirm).json() == saved.json()


def test_long_hindi_caution(monkeypatch):
    from api import speech

    pytest.importorskip("services", exc_type=ModuleNotFoundError)
    sent = []

    def synth(self, text, language, *, speaker=None):
        sent.append((text, language))
        return None, "SARVAM_UNAVAILABLE"

    monkeypatch.setattr(speech.SarvamClient, "synthesize_speech_safe", synth)
    monkeypatch.setenv("SARVAM_DAILY_CAP_PAISE", "1000")
    with TestClient(
        create_app(Settings(os.environ["TEST_DATABASE_URL"], demo_limit=100000)),
        client=(uuid4().hex, 1),
    ) as c:
        h = login(c)
        body = {
            "item": "headphones",
            "price_paise": 1250050,
            "essential": False,
            "language": "hi-IN",
        }
        result = c.post("/affordability", headers=h, json=body).json()
        assert result["verdict"] == "BUY" and result["caution"]
        assert 280 < len(result["reply_text"]) <= 600
        h["Idempotency-Key"] = str(uuid4())
        response = c.post(
            "/speech",
            headers=h,
            json={"verdict_id": result["verdict_id"], "language": "hi-IN"},
        )
        assert response.status_code == 200
        assert sent == [(result["reply_text"], "hi-IN")]
