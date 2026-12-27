"""GET /recap, POST /recap/speech and GET /export."""

import os
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from api.db import Settings
from api.main import create_app
from contracts import models as m


@pytest.fixture
def client():
    with TestClient(create_app(Settings(os.environ["TEST_DATABASE_URL"], demo_limit=100000))) as c:
        yield c


def demo(client):
    return {"Authorization": "Bearer " + client.post("/demo/session").json()["token"]}


def test_recap_reads_the_demo_payments(client):
    head = demo(client)
    got = m.Recap.model_validate(client.get("/recap?language=hi-IN", headers=head).json())
    assert got.total_paise > 0 and got.previous_paise and "₹" in got.lines[0]
    assert client.get("/recap").status_code == 401


def test_recap_speech_says_why_there_is_no_sound(client, monkeypatch):
    monkeypatch.setenv("SARVAM_DAILY_CAP_PAISE", "0")
    head = demo(client) | {"Idempotency-Key": str(uuid4())}
    got = client.post("/recap/speech?language=en-IN", headers=head)
    speech = m.SpeechResponse.model_validate(got.json())
    assert speech.audio_error == "SPEND_CAP_REACHED" and speech.text.startswith("You spent")
    assert client.post("/recap/speech?language=en-IN", headers=head).json() == got.json()

    account = client.post("/account").json()["token"]
    private = {"Authorization": "Bearer " + account, "Idempotency-Key": str(uuid4())}
    assert client.post("/recap/speech", headers=private).json()["audio_error"] == "CONSENT_REQUIRED"


def test_export_holds_only_this_accounts_data(client):
    a, b = demo(client), demo(client)
    got = client.get("/export", headers=a)
    assert got.headers["cache-control"] == "no-store"
    data = m.AccountExport.model_validate(got.json())
    listed = m.TransactionList.model_validate(client.get("/transactions", headers=a).json())
    assert data.transactions == listed.items and len(data.bills) == len(data.goals) == 1
    theirs = {t["id"] for t in client.get("/export", headers=b).json()["transactions"]}
    assert theirs.isdisjoint(str(t.id) for t in data.transactions)
    token = a["Authorization"].removeprefix("Bearer ")
    assert token not in got.text and "token" not in got.json()
    assert client.get("/export").status_code == 401
