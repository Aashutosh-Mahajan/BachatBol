"""PUT and DELETE /transactions/{id}, over HTTP and a real database."""

import os
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from fastapi.testclient import TestClient

from api.db import Settings
from api.main import create_app
from contracts import models as m


def test_edit_and_delete():
    app = create_app(Settings(os.environ["TEST_DATABASE_URL"], demo_limit=100000))
    with TestClient(app) as client:
        a, b = (
            {"Authorization": "Bearer " + client.post("/demo/session").json()["token"]}
            for _ in range(2)
        )
        body = {
            "txn_type": "spend", "direction": "debit", "amount_paise": 50000,
            "merchant": "Uber", "category": None, "account_last4": None, "essential": False,
            "event_time": (datetime.now(UTC) - timedelta(minutes=1)).isoformat(),
        }
        made = client.post("/captures/manual", json=body, headers=a | {"Idempotency-Key": str(uuid4())})
        tx = m.CaptureResult.model_validate(made.json()).transaction
        assert tx.category == "travel"
        url, safe = f"/transactions/{tx.id}", "/safe-to-spend"
        before = client.get(safe, headers=a).json()["pool_paise"]
        change = body | {"amount_paise": 20000, "category": "health"}

        assert client.put(url, json=change, headers=a).status_code == 422  # no If-Match
        assert client.put(url, json=change, headers=b | {"If-Match": "1"}).status_code == 404
        got = client.put(url, json=change, headers=a | {"If-Match": "1"})
        assert got.status_code == 200
        saved = m.TransactionDetail.model_validate(got.json()).transaction
        assert (saved.amount_paise, saved.category, saved.version) == (20000, "health", 2)
        assert client.put(url, json=change, headers=a | {"If-Match": "1"}).status_code == 409
        assert client.get(safe, headers=a).json()["pool_paise"] == before + 30000

        assert client.delete(url, headers=b | {"If-Match": "2"}).status_code == 404
        assert client.delete(url, headers=a | {"If-Match": "1"}).status_code == 409
        assert client.delete(url, headers=a | {"If-Match": "2"}).status_code == 204
        assert client.get(safe, headers=a).json()["pool_paise"] == before + 50000
        assert tx.id not in {t["id"] for t in client.get("/transactions", headers=a).json()["items"]}
