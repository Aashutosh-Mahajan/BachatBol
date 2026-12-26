"""HTTP proof that statement matching reads the ledger snapshot. Fakes only."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import os
from uuid import uuid4

from fastapi.testclient import TestClient
import pytest

IST = timezone(timedelta(hours=5, minutes=30))


def _pdf():
    import io
    import pikepdf

    out = io.BytesIO()
    with pikepdf.Pdf.new() as pdf:
        pdf.add_blank_page()
        pdf.save(out)
    return out.getvalue()


class _FakeProvider:
    def __init__(self, text: str) -> None:
        self.text = text
        self.calls = 0

    def extract_text(self, file_bytes: bytes, mime_type: str, *, password=None) -> str:
        self.calls += 1
        return self.text


def _manual(amount: int, merchant: str, when: datetime, txn_type: str = "spend") -> dict:
    return {
        "txn_type": txn_type,
        "direction": "debit",
        "amount_paise": amount,
        "merchant": merchant,
        "category": "food",
        "essential": False,
        "account_last4": None,
        "event_time": when.isoformat(),
    }


@pytest.mark.skipif(not os.getenv("TEST_DATABASE_URL"), reason="TEST_DATABASE_URL not set")
def test_manual_then_statement_same_payment_is_not_counted_twice(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DOCUMENTS_DAILY_CAP_PAISE", "100000000")
    monkeypatch.setenv("SARVAM_DAILY_CAP_PAISE", "100000000")
    from api.db import Settings
    from api.main import create_app

    when = datetime(2026, 12, 24, 12, 0, tzinfo=IST)
    stmt = (
        "Opening Balance 30,000.00\n"
        "24/12/2026 UPI CornerTea Dr 451.23 29,548.77\n"
        "25/12/2026 DMart Dr 1,250.00 28,298.77\n"
    )
    app = create_app(Settings(os.environ["TEST_DATABASE_URL"], demo_limit=100_000))
    app.state.document_provider = _FakeProvider(stmt)
    with TestClient(app, client=(uuid4().hex, 1)) as client:
        auth = {"Authorization": f"Bearer {client.post('/demo/session').json()['token']}"}

        def key():
            return {**auth, "Idempotency-Key": str(uuid4())}

        typed = client.post("/captures/manual", headers=key(), json=_manual(45_123, "CornerTea", when))
        assert typed.status_code == 200, typed.text
        assert typed.json()["outcome"] == "created"
        before = client.get("/transactions", headers=auth).json()["items"]
        assert any(tx["amount_paise"] == 45_123 for tx in before)

        client.post(
            "/consents",
            headers=key(),
            json={"purpose": "sarvam_statement", "granted": True, "policy_version": "1", "language": "en-IN"},
        )
        uploaded = client.post(
            "/captures/statement",
            headers=key(),
            files={"file": ("s.pdf", _pdf(), "application/pdf")},
        )
        assert uploaded.status_code == 202, uploaded.text
        drafts = [row["draft"] for row in uploaded.json()["results"] if row.get("draft")]
        amounts = [d["proposed"]["amount_paise"] for d in drafts]
        assert 45_123 not in amounts
        assert 125_000 in amounts

        for draft in drafts:
            final = {
                k: draft["proposed"][k]
                for k in (
                    "txn_type",
                    "direction",
                    "amount_paise",
                    "merchant",
                    "category",
                    "essential",
                    "account_last4",
                    "event_time",
                )
            }
            saved = client.post(
                f"/drafts/{draft['id']}/confirm",
                headers={**key(), "If-Match": "1"},
                json={"final": final, "merge_into": None},
            )
            assert saved.status_code == 200, saved.text

        after = client.get("/transactions", headers=auth).json()["items"]
        assert len(after) == len(before) + 1
        assert sum(1 for tx in after if tx["amount_paise"] == 45_123) == 1
        assert any(tx["amount_paise"] == 125_000 for tx in after)


@pytest.mark.skipif(not os.getenv("TEST_DATABASE_URL"), reason="TEST_DATABASE_URL not set")
def test_typed_while_the_row_waits_makes_the_row_ask(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DOCUMENTS_DAILY_CAP_PAISE", "100000000")
    monkeypatch.setenv("SARVAM_DAILY_CAP_PAISE", "100000000")
    from api.db import Settings
    from api.main import create_app

    when = datetime(2026, 12, 24, 12, 0, tzinfo=IST)
    stmt = (
        "Opening Balance 30,000.00\n"
        "24/12/2026 UPI CornerTea Dr 451.23 29,548.77\n"
    )
    app = create_app(Settings(os.environ["TEST_DATABASE_URL"], demo_limit=100_000))
    app.state.document_provider = _FakeProvider(stmt)
    with TestClient(app, client=(uuid4().hex, 1)) as client:
        auth = {"Authorization": f"Bearer {client.post('/demo/session').json()['token']}"}

        def key():
            return {**auth, "Idempotency-Key": str(uuid4())}

        client.post(
            "/consents",
            headers=key(),
            json={"purpose": "sarvam_statement", "granted": True, "policy_version": "1", "language": "en-IN"},
        )
        uploaded = client.post(
            "/captures/statement",
            headers=key(),
            files={"file": ("s.pdf", _pdf(), "application/pdf")},
        )
        assert uploaded.status_code == 202, uploaded.text
        before = client.get("/transactions", headers=auth).json()["items"]
        typed = client.post("/captures/manual", headers=key(), json=_manual(45_123, "CornerTea", when))
        assert typed.status_code == 200, typed.text
        assert typed.json()["outcome"] == "created"
        after = client.get("/transactions", headers=auth).json()["items"]
        assert len(after) == len(before) + 1
        [draft] = client.get("/drafts", headers=auth).json()["items"]
        assert draft["reason"] == "possible_duplicate"
        assert draft["possible_duplicate_of"] == typed.json()["transaction"]["id"]
        # The list the person saw is old now, so saving it all at once is refused.
        many = client.post("/drafts/confirm-many", headers=key(), json={
            "drafts": [{"id": draft["id"], "version": draft["version"]}]})
        assert many.status_code == 422
        assert len(client.get("/transactions", headers=auth).json()["items"]) == len(after)
