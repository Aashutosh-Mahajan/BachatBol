"""Integration test enabled when the task 2 package is present."""

import os
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from api.db import Settings
from api.main import create_app
from contracts import models as m


def test_live_ledger():
    pytest.importorskip("services", exc_type=ModuleNotFoundError)
    with TestClient(
        create_app(Settings(os.environ["TEST_DATABASE_URL"], demo_limit=100000))
    ) as client:

        def session():
            token = client.post("/demo/session").json()["token"]
            return {"Authorization": "Bearer " + token, "Idempotency-Key": str(uuid4())}

        a, b = session(), session()
        initial = m.SafeToSpend.model_validate(
            client.get("/safe-to-spend", headers=a).json()
        )
        assert initial.safe_today_paise == 190000
        body = {
            "txn_type": "spend",
            "direction": "debit",
            "amount_paise": 74000,
            "merchant": "Sample",
            "category": "food",
            "account_last4": None,
            "essential": False,
            "event_time": datetime.now(UTC).isoformat(),
        }
        first = client.post("/captures/manual", json=body, headers=a)
        tx = m.CaptureResult.model_validate(first.json()).transaction
        assert (
            client.post("/captures/manual", json=body, headers=a).json() == first.json()
        )
        assert (
            client.post(
                "/captures/manual", json={**body, "amount_paise": 99}, headers=a
            ).status_code
            == 409
        )
        url = f"/transactions/{tx.id}"
        assert client.get(url, headers=b).status_code == 404
        assert client.get(url, headers=a).json()["transaction"]["amount_paise"] == 74000
        assert len(client.get("/transactions", headers=a).json()["items"]) == 1
        undo = client.post(
            url + "/undo",
            headers={**a, "Idempotency-Key": str(uuid4()), "If-Match": str(tx.version)},
        )
        assert m.TransactionDetail.model_validate(undo.json()).transaction.deleted_at
        assert client.get("/transactions", headers=a).json()["items"] == []
        assert (
            client.get("/safe-to-spend", headers=a).json()["safe_today_paise"] == 190000
        )
