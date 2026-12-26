"""Locked statements, saving many drafts and the monthly question. Fakes only."""
import os
from datetime import UTC, date, datetime, timedelta
from hashlib import sha256
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from psycopg.types.json import Jsonb

from agents.documents.validator import unlock_pdf
from api.db import Settings, set_owner
from api.main import create_app
from api.statements import IST, covered, last_month, next_statement
from api.tests.test_documents_api import compressed_pdf

NOV = (date(2026, 11, 1), date(2026, 11, 30))
D = date


@pytest.mark.parametrize("read,expected", [
    ([], False),
    ([(D(2026, 11, 1), D(2026, 11, 30), D(2026, 12, 2))], True),
    # A long statement that includes the month.
    ([(D(2026, 7, 1), D(2026, 12, 1), D(2026, 12, 2))], True),
    # Quiet first and last days, uploaded after the month ended.
    ([(D(2026, 11, 3), D(2026, 11, 28), D(2026, 12, 2))], True),
    # The same dates uploaded inside the month: later payments may be missing.
    ([(D(2026, 11, 1), D(2026, 11, 28), D(2026, 11, 28))], False),
    ([(D(2026, 11, 1), D(2026, 11, 15), D(2026, 12, 2))], False),
    ([(D(2026, 11, 10), D(2026, 11, 30), D(2026, 12, 2))], False),
    # Two halves, in any order, and a hole in the middle.
    ([(D(2026, 11, 16), D(2026, 11, 30), D(2026, 12, 2)), (D(2026, 11, 1), D(2026, 11, 15), D(2026, 11, 16))], True),
    ([(D(2026, 11, 1), D(2026, 11, 9), D(2026, 11, 10)), (D(2026, 11, 20), D(2026, 11, 30), D(2026, 12, 2))], False),
    # A misread year, too late or too early.
    ([(D(2026, 11, 1), D(2062, 11, 30), D(2026, 12, 2))], False),
    ([(D(2016, 11, 1), D(2026, 11, 30), D(2026, 12, 2))], False),
    # Another month never counts, however late it was uploaded.
    ([(D(2026, 10, 1), D(2026, 10, 31), D(2026, 12, 2))], False),
])
def test_month_is_covered_by_statement_days_only(read, expected):
    assert covered(*NOV, read) is expected


def test_which_month_is_asked_for():
    assert last_month(D(2027, 1, 1)) == (D(2026, 12, 1), D(2026, 12, 31))
    assert last_month(D(2028, 3, 31)) == (D(2028, 2, 1), D(2028, 2, 29))
    first = next_statement(D(2026, 12, 26), [])
    assert (first.ask, first.month, first.reason) == (True, "2026-11", "setup")
    old = [(D(2026, 11, 1), D(2026, 11, 30), D(2026, 12, 2))]
    assert next_statement(D(2026, 12, 31), old).ask is False
    later = next_statement(D(2027, 1, 1), old)
    assert (later.month, later.reason) == ("2026-12", "monthly")


def test_unlock_pdf():
    locked = compressed_pdf(2, locked=True)
    assert unlock_pdf(locked, "nope") is None
    assert unlock_pdf(locked, "x" * 200) is None
    assert unlock_pdf(locked, "test").startswith(b"%PDF-")
    with pytest.raises(ValueError):
        unlock_pdf(b"not a pdf", "test")


def test_a_failed_unlock_does_not_carry_the_password(monkeypatch):
    import subprocess

    def slow(*args, **kwargs):
        assert "hunter2" not in repr(args)
        raise subprocess.TimeoutExpired("reader", 6, output=kwargs["input"])

    monkeypatch.setattr(subprocess, "run", slow)
    with pytest.raises(ValueError) as error:
        unlock_pdf(b"%PDF-1.7", "hunter2")
    assert error.value.__cause__ is None and "hunter2" not in str(error.value)


class Reader:
    text = (
        "Opening Balance 30,000.00\n"
        "03/11/2026 UPI Swiggy Dr 450.00 29,550.00\n"
        "05/11/2026 DMart Dr 1,250.00 28,300.00\n"
    )

    def __init__(self):
        self.files, self.passwords = [], []

    def extract_text(self, file_bytes, mime_type, *, password=None):
        self.files.append(file_bytes)
        self.passwords.append(password)
        return self.text


@pytest.fixture
def bank(monkeypatch):
    monkeypatch.setenv("DOCUMENTS_DAILY_CAP_PAISE", "100000000")
    monkeypatch.setenv("SARVAM_DAILY_CAP_PAISE", "100000000")
    settings = Settings(os.environ["TEST_DATABASE_URL"], demo_limit=100_000, account_limit=100_000,
                        accounts_daily=100_000)
    app = create_app(settings)
    app.state.document_provider = Reader()
    with TestClient(app, client=(uuid4().hex, 1)) as client:
        yield client, app, settings


def sign_in(client, path="/account"):
    reply = client.post(path)
    assert reply.status_code == 200, reply.text
    auth = {"Authorization": "Bearer " + reply.json()["token"]}
    assert client.post("/consents", headers={**auth, "Idempotency-Key": str(uuid4())}, json={
        "purpose": "sarvam_statement", "granted": True, "policy_version": "1", "language": "en-IN",
    }).status_code == 204
    return auth, reply.json()["token"]


def owner(db, token):
    """Act as the person behind this token, the way the API does."""
    digest = sha256(token.encode()).digest()
    db.execute("SELECT set_config('app.token_hash',%s,true)", (digest.hex(),))
    user_id = db.execute("SELECT user_id FROM sessions WHERE token_hash=%s", (digest,)).fetchone()[0]
    set_owner(db, user_id)
    return user_id


def upload(client, auth, data, **form):
    return client.post("/captures/statement", headers={**auth, "Idempotency-Key": str(uuid4())},
                       files={"file": ("s.pdf", data, "application/pdf")}, data=form)


def save(client, auth, drafts, key=None):
    return client.post("/drafts/confirm-many", headers={**auth, "Idempotency-Key": key or str(uuid4())},
                       json={"drafts": [{"id": d["id"], "version": d["version"]} for d in drafts]})


def test_locked_statement_is_opened_here(bank):
    client, app, _ = bank
    auth, _ = sign_in(client)
    locked = compressed_pdf(1, locked=True)
    ask = upload(client, auth, locked)
    assert ask.status_code == 422 and ask.json()["error"]["details"] == {"password": "required"}
    wrong = upload(client, auth, locked, password="nope")
    assert wrong.status_code == 422 and wrong.json()["error"]["details"] == {"password": "wrong"}
    assert "nope" not in wrong.text
    reader = app.state.document_provider
    assert reader.files == []
    done = upload(client, auth, locked, password="test")
    assert done.status_code == 202, done.text
    assert reader.passwords == [None] and b"/Encrypt" not in reader.files[0]
    # The same locked file again costs nothing.
    assert upload(client, auth, locked, password="test").json()["results"][0]["outcome"] == "ignored"
    assert len(reader.files) == 1


def test_password_is_not_stored(bank):
    client, _, settings = bank
    auth, token = sign_in(client)
    secret = "test"
    marker = "zq-" + uuid4().hex
    upload(client, auth, compressed_pdf(1, locked=True), password=marker)
    upload(client, auth, compressed_pdf(1, locked=True), password=secret)
    with settings.connect() as db:
        owner(db, token)
        for table in ("requests", "captures", "accounts", "drafts"):
            assert db.execute(f"SELECT 1 FROM {table}").fetchall(), table
            assert not db.execute(
                f"SELECT 1 FROM {table} x WHERE x::text LIKE %s", (f"%{marker}%",)
            ).fetchall(), table


def test_all_missing_payments_are_saved_once(bank):
    client, _, _ = bank
    auth, _ = sign_in(client)
    drafts = [r["draft"] for r in upload(client, auth, compressed_pdf(1)).json()["results"]]
    assert len(drafts) == 2
    stale = [drafts[0], {**drafts[1], "version": 9}]
    assert save(client, auth, stale).status_code == 409
    assert client.get("/transactions", headers=auth).json()["items"] == []
    key = str(uuid4())
    first = save(client, auth, drafts, key)
    assert first.status_code == 200, first.text
    assert save(client, auth, drafts, key).json() == first.json()
    items = client.get("/transactions", headers=auth).json()["items"]
    assert sorted(t["amount_paise"] for t in items) == [45_000, 125_000]
    assert client.get("/drafts", headers=auth).json()["items"] == []
    assert save(client, auth, drafts).status_code == 409


def test_nobody_can_save_another_persons_draft(bank):
    client, _, _ = bank
    auth, _ = sign_in(client)
    other, _ = sign_in(client)
    drafts = [r["draft"] for r in upload(client, auth, compressed_pdf(1)).json()["results"]]
    assert save(client, other, drafts).status_code == 404
    assert client.get("/transactions", headers=other).json()["items"] == []


def test_monthly_question(bank):
    client, app, settings = bank
    auth, token = sign_in(client)
    today = datetime.now(UTC).astimezone(IST).date()
    start, end = last_month(today)
    asked = client.get("/statements/next", headers=auth).json()
    assert asked == {"ask": True, "month": f"{start:%Y-%m}", "reason": "setup"}

    def remember(first, last):
        key = uuid4()
        with settings.connect() as db:
            account = owner(db, token)
            db.execute("INSERT INTO requests(user_id,key,request_hash) VALUES (%s,%s,'x')", (account, key))
            db.execute("INSERT INTO captures(user_id,idempotency_key,result) VALUES (%s,%s,%s)", (
                account, key, Jsonb({"statement": {"from_day": str(first), "to_day": str(last)}})))

    remember(start - timedelta(days=40), start - timedelta(days=1))
    assert client.get("/statements/next", headers=auth).json()["reason"] == "monthly"
    remember(start, end)
    quiet = {"ask": False, "month": None, "reason": None}
    assert client.get("/statements/next", headers=auth).json() == quiet
    # Another person's statements do not count, a demo is never asked, and neither is
    # anyone while reading is switched off.
    other, _ = sign_in(client)
    assert client.get("/statements/next", headers=other).json()["ask"] is True
    demo, _ = sign_in(client, "/demo/session")
    assert client.get("/statements/next", headers=demo).json() == quiet
    app.state.document_provider = None
    assert client.get("/statements/next", headers=other).json() == quiet


def test_summary_counts_and_the_same_month_twice(bank):
    client, app, _ = bank
    auth, _ = sign_in(client)

    def typed(amount, shop, day):
        reply = client.post("/captures/manual", headers={**auth, "Idempotency-Key": str(uuid4())}, json={
            "txn_type": "spend", "direction": "debit", "amount_paise": amount, "merchant": shop,
            "category": "food", "essential": False, "account_last4": None,
            "event_time": f"2026-11-{day:02d}T10:00:00+05:30"})
        assert reply.json()["outcome"] == "created"
        return reply.json()["transaction"]["id"]

    typed(45_000, "Swiggy", 3)
    ramesh = typed(20_000, "Chai", 6)
    app.state.document_provider.text = (
        "Opening Balance 30,000.00\n"
        "01/11/2026 NEFT SALARY ACME Cr 20,000.00 50,000.00\n"
        "03/11/2026 UPI Swiggy Dr 450.00 49,550.00\n"
        "05/11/2026 House Rent Dr 9,000.00 40,550.00\n"
        "07/11/2026 UPI Ramesh Dr 200.00 40,350.00\n"
        "Closing Balance 40,350.00\n"
    )
    body = upload(client, auth, compressed_pdf(1)).json()
    s = body["statement"]
    assert (s["from_day"], s["to_day"], s["closing_balance_paise"]) == ("2026-11-01", "2026-11-07", 4_035_000)
    assert (s["rows_read"], s["already_saved"], s["to_add"], s["to_check"], s["unclear"]) == (4, 1, 2, 1, 0)
    assert [i["amount_paise"] for i in s["income"]] == [2_000_000]
    assert [b["amount_paise"] for b in s["bills"]] == [900_000]
    assert client.get(f"/captures/{body['capture_id']}", headers=auth).json()["statement"] == s

    drafts = [r["draft"] for r in body["results"]]
    [unsure] = [d for d in drafts if d["reason"] == "possible_duplicate"]
    assert unsure["possible_duplicate_of"] == ramesh
    assert save(client, auth, [d for d in drafts if d is not unsure]).status_code == 200
    final = {k: v for k, v in unsure["proposed"].items() if not k.startswith("original_")}
    same = client.post(f"/drafts/{unsure['id']}/confirm", headers={
        **auth, "Idempotency-Key": str(uuid4()), "If-Match": str(unsure["version"])},
        json={"final": final, "merge_into": ramesh})
    assert same.json()["outcome"] == "merged", same.text
    assert len(client.get("/transactions", headers=auth).json()["items"]) == 4

    # Another file for the same days adds nothing and asks nothing.
    again = upload(client, auth, compressed_pdf(2)).json()
    assert again["results"] == [] and again["statement"]["already_saved"] == 4
    assert len(client.get("/transactions", headers=auth).json()["items"]) == 4
