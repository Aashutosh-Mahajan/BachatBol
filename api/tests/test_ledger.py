"""Integration test enabled when the task 2 package is present."""

import os
from datetime import timedelta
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
        profile = m.Profile.model_validate(client.get("/profile", headers=a).json())
        assert profile.next_income_paise == 6000000 and profile.income_confirmed
        body = {
            "txn_type": "spend",
            "direction": "debit",
            "amount_paise": 74000,
            "merchant": "Sample",
            "category": "food",
            "account_last4": None,
            "essential": False,
            "event_time": (
                profile.balance_as_of + timedelta(minutes=9, seconds=59)
            ).isoformat(),
        }
        history = {
            t["id"] for t in client.get("/transactions", headers=a).json()["items"]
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
        after = m.SafeToSpend.model_validate(
            client.get("/safe-to-spend", headers=a).json()
        )
        assert after.pool_paise == initial.pool_paise - 74000
        url = f"/transactions/{tx.id}"

        def own():
            # Without the invented payments every demo starts with.
            items = client.get("/transactions", headers=a).json()["items"]
            return [t["id"] for t in items if t["id"] not in history]

        assert client.get(url, headers=b).status_code == 404
        assert client.get(url, headers=a).json()["transaction"]["amount_paise"] == 74000
        assert own() == [str(tx.id)]
        undo = client.post(
            url + "/undo",
            headers={**a, "Idempotency-Key": str(uuid4()), "If-Match": str(tx.version)},
        )
        assert m.TransactionDetail.model_validate(undo.json()).transaction.deleted_at
        assert own() == []
        assert (
            client.get("/safe-to-spend", headers=a).json()["safe_today_paise"] == 190000
        )


@pytest.mark.parametrize("zone", ["Asia/Kolkata", "UTC"])
def test_manual_browser_payment_reduces_safe_today(zone):
    """Match toIstIso() and Date.toISOString() with millisecond precision."""
    from datetime import datetime
    from zoneinfo import ZoneInfo

    pytest.importorskip("services", exc_type=ModuleNotFoundError)
    settings = Settings(os.environ["TEST_DATABASE_URL"], demo_limit=100000)
    with TestClient(create_app(settings)) as client:
        token = client.post("/demo/session").json()["token"]
        headers = {"Authorization": f"Bearer {token}"}

        def budget():
            response = client.get("/safe-to-spend", headers=headers)
            return m.SafeToSpend.model_validate(response.json())

        before = budget()
        assert before.safe_today_paise == 190000
        event_time = (
            datetime.now(ZoneInfo(zone))
            .isoformat(timespec="milliseconds")
            .replace("+00:00", "Z")
        )
        response = client.post(
            "/captures/manual",
            headers={**headers, "Idempotency-Key": str(uuid4())},
            json={
                "txn_type": "spend",
                "direction": "debit",
                "amount_paise": 50000,
                "merchant": "Auto",
                "category": "travel",
                "essential": False,
                "account_last4": None,
                "event_time": event_time,
            },
        )
        assert response.status_code == 200
        transaction = m.CaptureResult.model_validate(response.json()).transaction
        assert transaction.event_time == datetime.fromisoformat(event_time)
        after = budget()
        assert after.pool_paise == before.pool_paise - 50000
        assert after.spent_today_paise == 50000
        assert after.safe_today_paise == 140000
