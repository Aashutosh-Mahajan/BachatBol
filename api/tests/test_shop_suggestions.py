"""POST /shops/suggestions. Fake transport: nothing reaches Sarvam."""
import json
import os
from datetime import UTC, datetime
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient

import api.agent_routes as routes
from agents.sarvam import SarvamClient
from api.db import Settings
from api.main import create_app

pytestmark = pytest.mark.skipif(not os.getenv("TEST_DATABASE_URL"), reason="TEST_DATABASE_URL not set")


@pytest.fixture
def app(monkeypatch):
    calls = []

    def handle(request):
        body = json.loads(request.content)
        calls.append((request.url.path, body))
        if calls_down:
            return httpx.Response(400, json={})
        if request.url.path == "/v2/embeddings":
            rows = [{"index": i, "embedding": [1.0, 0.0] if "Raju" in t else [0.0, 1.0]} for i, t in enumerate(body["input"])]
            return httpx.Response(200, json={"data": rows})
        return httpx.Response(200, json={"answers": {q: {"probabilities": {"health": 0.9}} for q in body["questions"]}})

    calls_down = []
    monkeypatch.setenv("SARVAM_API_KEY", "test-only")
    monkeypatch.setenv("SARVAM_DAILY_CAP_PAISE", "100000000")
    monkeypatch.setenv("AGENTS_PER_IP_PER_HOUR", "100000")
    monkeypatch.setattr(routes, "SarvamClient", lambda spend_cap: SarvamClient(
        spend_cap=spend_cap, transport=httpx.MockTransport(handle)))
    http = TestClient(create_app(Settings(os.environ["TEST_DATABASE_URL"], demo_limit=100000)), client=(str(uuid4()), 1))
    http.calls, http.down = calls, calls_down
    return http


def key(auth):
    return {**auth, "Idempotency-Key": str(uuid4())}


def spend(app, auth, merchant, category=None):
    body = {"txn_type": "spend", "direction": "debit", "amount_paise": 12345, "merchant": merchant, "category": category,
            "essential": False, "account_last4": None, "event_time": datetime.now(UTC).isoformat()}
    reply = app.post("/captures/manual", headers=key(auth), json=body)
    assert reply.status_code == 200, reply.text


def account(app, consent=True):
    reply = app.post("/account")
    assert reply.status_code in (200, 201), reply.text
    auth = {"Authorization": "Bearer " + reply.json()["token"]}
    if consent:
        body = {"purpose": "sarvam_text", "granted": True, "policy_version": "1", "language": "en-IN"}
        assert app.post("/consents", headers=key(auth), json=body).status_code == 204
    return auth


def test_suggestions_change_nothing_until_the_person_accepts(app):
    auth = account(app)
    spend(app, auth, "Raju Corner", "food")
    for name in ("Raju Stall", "Raju Stall", "Sri Balaji", "friend@okaxis"):
        spend(app, auth, name)
    reply = app.post("/shops/suggestions", headers=key(auth))
    assert reply.status_code == 200, reply.text
    items = {i["transaction"]["merchant"]: i for i in reply.json()["items"]}
    assert {n: (i["category"], i["similar_to"], i["payments"]) for n, i in items.items()} == {
        "Raju Stall": ("food", "Raju Corner", 2), "Sri Balaji": ("health", None, 1)}
    sent = json.dumps(app.calls)
    assert "123" not in sent and "okaxis" not in sent
    saved = app.get("/transactions", headers=auth).json()["items"]
    assert sum(t["category"] is None for t in saved) == 4

    tx = items["Raju Stall"]["transaction"]
    body = {k: tx[k] for k in ("txn_type", "direction", "amount_paise", "merchant", "essential", "account_last4", "event_time")}
    done = app.put(f"/transactions/{tx['id']}", headers={**key(auth), "If-Match": str(tx["version"])}, json={**body, "category": "food"})
    assert done.status_code == 200, done.text
    saved = app.get("/transactions", headers=auth).json()["items"]
    assert [t["category"] for t in saved if t["merchant"] == "Raju Stall"] == ["food", "food"]


def test_no_consent_nothing_to_ask_and_an_outage(app):
    auth = account(app, consent=False)
    spend(app, auth, "Sri Balaji")
    assert app.post("/shops/suggestions", headers=key(auth)).json()["error"]["code"] == "CONSENT_REQUIRED"
    demo = {"Authorization": "Bearer " + app.post("/demo/session").json()["token"]}
    spend(app, demo, "Sri Balaji")
    assert app.post("/shops/suggestions", headers=key(demo)).status_code == 403
    assert app.post("/shops/suggestions", headers=key(account(app))).json() == {"items": []}
    assert app.calls == []
    auth = account(app)
    spend(app, auth, "Sri Balaji")
    app.down.append(True)
    assert app.post("/shops/suggestions", headers=key(auth)).status_code == 503
