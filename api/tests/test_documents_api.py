"""Tests for api.documents (fakes only; no real Document AI calls or file storage)."""
from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from types import SimpleNamespace
from uuid import uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from agents.documents import MAX_DOCUMENT_BYTES
from agents.sarvam.spend_cap import InMemorySpendCapStore
from api.documents import documents_router
from api.errors import ApiError, register_errors
from api.session import Tenant, current_tenant

_FAKE_PNG = b"\x89PNG\r\n\x1a\n" + b"fake-png-content"


def compressed_pdf(count, locked=False):
    import io
    import pikepdf

    out = io.BytesIO()
    with pikepdf.Pdf.new() as pdf:
        for _ in range(count):
            pdf.add_blank_page()
        pdf.save(out, object_stream_mode=pikepdf.ObjectStreamMode.generate,
                 encryption=pikepdf.Encryption(owner="owner", user="test") if locked else False)
    return out.getvalue()


@pytest.mark.parametrize("missing", [False, True])
def test_pdf_reader_failures_closed(monkeypatch, missing):
    import subprocess
    from api.documents import _statement_pages

    def fail(*args, **kwargs):
        assert kwargs["timeout"] == 3
        if missing:
            raise FileNotFoundError
        raise subprocess.TimeoutExpired("reader", 3)

    monkeypatch.setattr(subprocess, "run", fail)
    with pytest.raises(ApiError):
        _statement_pages(b"%PDF-1.7", 5000)


def test_receipt_network_limit_precedes_provider(monkeypatch):
    from hashlib import sha256
    from api.db import Settings
    from api.main import create_app

    monkeypatch.setenv("DOCUMENTS_DAILY_CAP_PAISE", "100000000")
    monkeypatch.setenv("SARVAM_DAILY_CAP_PAISE", "100000000")
    settings = Settings(os.environ["TEST_DATABASE_URL"], demo_limit=100000)
    app = create_app(settings)
    provider = app.state.document_provider = _FakeProvider("Total Rs 250")
    first = uuid4().hex
    with TestClient(app, client=(first, 1)) as client:
        with settings.connect() as db:
            db.execute("""INSERT INTO quota(scope,bucket,used)
                VALUES (%s,date_trunc('day',now(),'Asia/Kolkata'),19999950)""",
                ("docs:paise:daily:" + sha256(first.encode()).hexdigest(),))
        auth = {"Authorization": "Bearer " + client.post("/demo/session").json()["token"]}
        assert client.post("/consents", headers={**auth, "Idempotency-Key": str(uuid4())},
                           json={"purpose": "sarvam_image", "granted": True,
                                 "policy_version": "1", "language": "en-IN"}).status_code == 204

        def upload(http):
            return http.post("/captures/image", headers={**auth, "Idempotency-Key": str(uuid4())},
                             data={"meta": _img_meta()},
                             files={"file": ("r.png", _FAKE_PNG + uuid4().bytes, "image/png")})

        assert upload(client).status_code == 202
        assert upload(client).status_code == 429
        assert upload(TestClient(app, client=(uuid4().hex, 1))).status_code == 202
        assert provider.calls == 2


def test_compressed_pdf_counts():
    from agents.documents.validator import pdf_page_count
    from api.documents import _statement_pages

    data = compressed_pdf(20)
    assert b"/ObjStm" in data
    assert _statement_pages(data, 5000) == 20
    assert pdf_page_count(compressed_pdf(1, locked=True)) == -1
    assert pdf_page_count(compressed_pdf(21)) == 21



class _FakeResult:
    def __init__(self, row=None, rows=None):
        self._row = row
        self._rows = rows if rows is not None else ([] if row is None else [row])

    def fetchone(self):
        return self._row

    def fetchall(self):
        return self._rows


class _FakeDocDB:
    def __init__(self) -> None:
        self.consents: dict[tuple[str, str], bool] = {}
        self.requests: dict[tuple[str, str], tuple[bytes, int, dict]] = {}
        self.captures: dict[str, tuple[str, str | None, dict]] = {}  # id -> (uid, fp, result)
        self.drafts: list[dict] = []
        self.txns: list[tuple[str, int, str, str | None, datetime]] = []
        self.quotas: dict[str, int] = {}
        self.snapshots: dict[str, dict] = {}
        self.active_uid: str = ""
        self.committed = 0
        self.owner_resets = 0

    def commit(self) -> None:
        self.committed += 1

    def cursor(self, row_factory=None):
        db = self

        class _Cur:
            def execute(self, sql, params=()):
                return _FakeResult({
                    "language": "en-IN",
                    "balance_paise": 3_000_000,
                    "balance_as_of": datetime.now(timezone.utc),
                    "next_income_date": None,
                    "next_income_paise": None,
                    "income_confirmed": False,
                    "buffer_paise": 0,
                    "daily_essentials_paise": 40_000,
                })

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        return _Cur()

    def execute(self, sql: str, params=()):
        s = " ".join(sql.split())
        if "set_config('app.user_id'" in s:
            self.owner_resets += 1
            return _FakeResult((params[0],))
        if "FROM users WHERE id=" in s:
            return _FakeResult((str(params[0]),))
        if s.startswith("DELETE FROM requests"):
            self.requests.pop((str(params[0]), str(params[1])), None)
            return _FakeResult()
        if s.startswith("SELECT ledger_snapshot FROM accounts"):
            return _FakeResult((self.snapshots.get(str(params[0]), {}),))
        if s.startswith("UPDATE accounts SET ledger_snapshot="):
            snap_obj = params[0].obj if hasattr(params[0], "obj") else params[0]
            self.snapshots[str(params[1])] = snap_obj
            return _FakeResult()
        if "FROM accounts" in s:
            return _FakeResult((str(params[0]),))
        if s.startswith("SELECT EXISTS( SELECT 1 FROM consents"):
            return _FakeResult((self.consents.get((str(params[0]), str(params[1])), False),))
        if s.startswith("SELECT request_hash, status_code, response FROM requests"):
            return _FakeResult(self.requests.get((str(params[0]), str(params[1]))))
        if s.startswith("SELECT fingerprint FROM captures"):
            uid = str(params[0])
            rows = [(fp,) for (u, fp, _) in self.captures.values() if u == uid and fp]
            return _FakeResult(rows=rows)
        if s.startswith("SELECT amount_paise, direction, ref_id, event_time FROM transactions"):
            uid = str(params[0])
            rows = [(amt, d, r, ev) for (u, amt, d, r, ev) in self.txns if u == uid]
            return _FakeResult(rows=rows)
        if s.startswith("INSERT INTO quota"):
            scope, limit = str(params[0]), int(params[1])
            used = self.quotas.get(scope, 0)
            if used < limit:
                self.quotas[scope] = used + 1
                return _FakeResult((used + 1,))
            return _FakeResult(None)
        if s.startswith("INSERT INTO requests"):
            if len(params) == 4:
                self.requests[(str(params[0]), str(params[1]))] = (bytes(params[2]), 202, params[3].obj if hasattr(params[3], "obj") else params[3])
            else:
                self.requests[(str(params[0]), str(params[1]))] = (bytes(params[2]), 202, {})
            return _FakeResult()
        if s.startswith("INSERT INTO captures"):
            cid, uid, _key, fp, payload = params
            self.captures[str(cid)] = (str(uid), fp, payload.obj if hasattr(payload, "obj") else payload)
            return _FakeResult()
        if s.startswith("INSERT INTO drafts"):
            did, uid, cid, proposed, reason = params
            self.drafts.append({"id": str(did), "user_id": str(uid), "capture_id": str(cid), "proposed": proposed.obj, "reason": reason})
            return _FakeResult()
        if s.startswith("UPDATE captures SET result="):
            payload, cid, uid = params
            old = self.captures[str(cid)]
            if old[0] == str(uid):
                self.captures[str(cid)] = (old[0], old[1], payload.obj if hasattr(payload, "obj") else payload)
            return _FakeResult()
        if s.startswith("UPDATE requests SET status_code=202"):
            payload, uid, key = params
            old = self.requests[(str(uid), str(key))]
            self.requests[(str(uid), str(key))] = (old[0], 202, payload.obj if hasattr(payload, "obj") else payload)
            return _FakeResult()
        if s.startswith("SELECT result FROM captures"):
            cid = str(params[0])
            uid = str(params[1]) if len(params) > 1 else self.active_uid
            rec = self.captures.get(cid)
            return _FakeResult((rec[2],) if (rec and rec[0] == uid) else None)
        return _FakeResult()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class _FakeProvider:
    def __init__(self, text: str) -> None:
        self.text = text
        self.calls = 0

    def extract_text(self, file_bytes: bytes, mime_type: str, *, password=None) -> str:
        self.calls += 1
        return self.text


def _build_client(db: _FakeDocDB, active: dict[str, str], provider=None, cap_store=None) -> TestClient:
    app = FastAPI()
    register_errors(app)
    app.state.settings = SimpleNamespace(connect=lambda: db)
    app.state.document_spend_cap = cap_store or InMemorySpendCapStore(daily_cap_paise=500)
    if provider is not None:
        app.state.document_provider = provider
    app.include_router(documents_router)
    from api.routes import router as core_router
    app.include_router(core_router)
    def _tenant():
        db.active_uid = active["id"]
        return Tenant(db=db, user_id=active["id"])

    app.dependency_overrides[current_tenant] = _tenant
    return TestClient(app)


def _img_meta(kind: str = "receipt") -> str:
    return json.dumps({"kind": kind, "taken_at": datetime.now(timezone.utc).isoformat()})


def test_docs_pre_provider_rejections_locked_huge_bad_magic_and_pages(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SARVAM_DAILY_CAP_PAISE", "500")
    monkeypatch.setenv("DOCUMENTS_DAILY_CAP_PAISE", "500")
    db = _FakeDocDB()
    uid = str(uuid4())
    db.consents[(uid, "sarvam_image")] = True
    db.consents[(uid, "sarvam_statement")] = True
    prov = _FakeProvider("never")
    client = _build_client(db, {"id": uid}, provider=prov)

    # Spoofed magic bytes (text claimed as PNG)
    r_magic = client.post("/captures/image", headers={"Idempotency-Key": str(uuid4())}, data={"meta": _img_meta()}, files={"file": ("r.png", b"not-a-png", "image/png")})
    assert r_magic.status_code == 422

    # Huge file (>10MB)
    r_huge = client.post("/captures/image", headers={"Idempotency-Key": str(uuid4())}, data={"meta": _img_meta()}, files={"file": ("r.png", _FAKE_PNG + b"x" * MAX_DOCUMENT_BYTES, "image/png")})
    assert r_huge.status_code == 413

    # Locked PDF without password
    locked = compressed_pdf(1, locked=True)
    r_lock = client.post("/captures/statement", headers={"Idempotency-Key": str(uuid4())}, files={"file": ("s.pdf", locked, "application/pdf")})
    assert r_lock.status_code == 422

    # Compressed/0-page PDF -> refused 422 before provider call
    zero_page_pdf = b"%PDF-1.4\n1 0 obj << /Filter /FlateDecode >> endobj\n"
    r_zero = client.post("/captures/statement", headers={"Idempotency-Key": str(uuid4())}, files={"file": ("z.pdf", zero_page_pdf, "application/pdf")})
    assert r_zero.status_code == 422

    # Too many pages (>20) — matches Sarvam Document AI Parse limit
    many_pages = compressed_pdf(21)
    r_pages = client.post("/captures/statement", headers={"Idempotency-Key": str(uuid4())}, files={"file": ("s.pdf", many_pages, "application/pdf")})
    assert r_pages.status_code == 422

    # WEBP is not accepted by Sarvam Document AI Parse
    r_webp = client.post("/captures/image", headers={"Idempotency-Key": str(uuid4())}, data={"meta": _img_meta()}, files={"file": ("r.webp", b"RIFF1234WEBP", "image/webp")})
    assert r_webp.status_code == 415

    assert prov.calls == 0


def test_docs_blurry_not_receipt_and_cap_zero(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SARVAM_DAILY_CAP_PAISE", "0")
    monkeypatch.setenv("DOCUMENTS_DAILY_CAP_PAISE", "0")
    db = _FakeDocDB()
    uid = str(uuid4())
    active = {"id": uid}

    # Missing consent -> 403 CONSENT_REQUIRED (demos included)
    c_nocons = _build_client(db, active, provider=_FakeProvider("x"))
    r_nc = c_nocons.post("/captures/image", headers={"Idempotency-Key": str(uuid4())}, data={"meta": _img_meta()}, files={"file": ("r.png", _FAKE_PNG, "image/png")})
    assert r_nc.status_code == 403
    assert r_nc.json()["error"]["code"] == "CONSENT_REQUIRED"

    db.consents[(uid, "sarvam_image")] = True
    cap_zero = InMemorySpendCapStore(daily_cap_paise=500)
    c_cap = _build_client(db, active, provider=_FakeProvider("x"), cap_store=cap_zero)
    r_cap = c_cap.post("/captures/image", headers={"Idempotency-Key": str(uuid4())}, data={"meta": _img_meta()}, files={"file": ("r.png", _FAKE_PNG, "image/png")})
    assert r_cap.status_code == 503
    assert cap_zero.spent_today_paise() == 0

    # No reader configured with positive caps -> 503 BEFORE quota/reservation/requests
    monkeypatch.setenv("SARVAM_DAILY_CAP_PAISE", "500")
    monkeypatch.setenv("DOCUMENTS_DAILY_CAP_PAISE", "500")
    cap_noreader = InMemorySpendCapStore(daily_cap_paise=500)
    c_noreader = _build_client(db, active, provider=None, cap_store=cap_noreader)
    r_nr = c_noreader.post("/captures/image", headers={"Idempotency-Key": str(uuid4())}, data={"meta": _img_meta()}, files={"file": ("r0.png", _FAKE_PNG, "image/png")})
    assert r_nr.status_code == 503
    assert cap_noreader.spent_today_paise() == 0
    assert db.requests == {}

    # SpendCapExceededError -> 429 SPEND_CAP_REACHED (not 500)
    cap_tiny = InMemorySpendCapStore(daily_cap_paise=10)
    c_tiny = _build_client(db, active, provider=_FakeProvider("x"), cap_store=cap_tiny)
    r_tiny = c_tiny.post("/captures/image", headers={"Idempotency-Key": str(uuid4())}, data={"meta": _img_meta()}, files={"file": ("r0.png", _FAKE_PNG, "image/png")})
    assert r_tiny.status_code == 429
    assert r_tiny.json()["error"]["code"] == "SPEND_CAP_REACHED"

    c_blur = _build_client(db, active, provider=_FakeProvider("!!! ???"))
    r_blur = c_blur.post("/captures/image", headers={"Idempotency-Key": str(uuid4())}, data={"meta": _img_meta()}, files={"file": ("r1.png", _FAKE_PNG + b"1", "image/png")})
    assert r_blur.status_code == 202
    assert r_blur.json()["results"][0]["outcome"] == "failed"

    c_non = _build_client(db, active, provider=_FakeProvider("Hello world this is a random note about weather."))
    r_non = c_non.post("/captures/image", headers={"Idempotency-Key": str(uuid4())}, data={"meta": _img_meta()}, files={"file": ("r2.png", _FAKE_PNG + b"2", "image/png")})
    assert r_non.status_code == 202
    assert r_non.json()["results"][0]["outcome"] == "failed"


def test_docs_same_file_twice_overlap_and_cross_user_404(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SARVAM_DAILY_CAP_PAISE", "500")
    monkeypatch.setenv("DOCUMENTS_DAILY_CAP_PAISE", "500")
    db = _FakeDocDB()
    user_a = str(uuid4())
    user_b = str(uuid4())
    db.consents[(user_a, "sarvam_statement")] = True
    db.consents[(user_b, "sarvam_statement")] = True
    active = {"id": user_a}
    # Pre-existing payment lives in the ledger snapshot, not the unused SQL table.
    db.snapshots[user_a] = {
            "transactions": [{
            "id": str(uuid4()),
            "version": 1,
            "txn_type": "spend",
            "direction": "debit",
            "status": "success",
            "amount_paise": 45_000,
            "merchant": "Swiggy",
            "category": "food",
            "essential": False,
            "ref_id": "999888777666",
            "account_last4": None,
            "event_time": datetime(2026, 12, 24, 12, 0, tzinfo=timezone.utc).isoformat(),
            "source": "manual",
            "confidence": 1.0,
            "evidence_count": 1,
            "is_demo": True,
            "deleted_at": None,
        }],
        "drafts": [],
        "alerts": {},
        "draft_captures": {},
    }

    stmt = (
        "Opening Balance 30,000.00\n"
        "24/12/2026 UPI Swiggy Ref 999888777666 Dr 450.00 29,550.00\n"
        "25/12/2026 DMart Dr 1,250.00 28,300.00\n"
    )
    prov = _FakeProvider(stmt)
    client = _build_client(db, active, provider=prov)

    import subprocess
    original = subprocess.run
    starts = []

    def track(*args, **kwargs):
        starts.append(1)
        return original(*args, **kwargs)

    monkeypatch.setattr(subprocess, "run", track)
    document = compressed_pdf(1)
    r1 = client.post("/captures/statement", headers={"Idempotency-Key": str(uuid4())}, files={"file": ("s.pdf", document, "application/pdf")})
    assert r1.status_code == 202
    body1 = r1.json()
    assert len(body1["results"]) == 1
    assert body1["results"][0]["outcome"] == "review"
    assert body1["results"][0]["draft"]["proposed"]["amount_paise"] == 125_000
    assert prov.calls == 1

    # Same file twice (same user) -> ignored/repost, provider NOT called again
    r2 = client.post("/captures/statement", headers={"Idempotency-Key": str(uuid4())}, files={"file": ("s.pdf", document, "application/pdf")})
    assert r2.status_code == 202
    assert r2.json()["results"][0]["outcome"] == "ignored"
    assert prov.calls == 1

    assert len(starts) == 1  # No second parse during extraction or on duplicate.

    # Cross-user GET /captures/{id} -> 404
    cid = body1["capture_id"]
    assert client.get(f"/captures/{cid}").status_code == 200
    active["id"] = user_b
    assert client.get(f"/captures/{cid}").status_code == 404
    assert db.owner_resets >= 2  # Restored after commit()


def test_docs_spend_reservation_and_failed_read_can_be_retried(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SARVAM_DAILY_CAP_PAISE", "500")
    monkeypatch.setenv("DOCUMENTS_DAILY_CAP_PAISE", "500")
    db = _FakeDocDB()
    uid = str(uuid4())
    db.consents[(uid, "sarvam_image")] = True
    cap = InMemorySpendCapStore(daily_cap_paise=500)
    idem = str(uuid4())

    class _FlakyProvider:
        def __init__(self) -> None:
            self.calls = 0

        def extract_text(self, file_bytes: bytes, mime_type: str, *, password=None) -> str:
            self.calls += 1
            if self.calls == 1:
                raise ApiError(503, "SARVAM_UNAVAILABLE", "temporary outage")
            return "Asha Cafe\nGrand Total Rs 250.00\n25/12/2026"

    prov = _FlakyProvider()
    client = _build_client(db, {"id": uid}, provider=prov, cap_store=cap)
    r1 = client.post("/captures/image", headers={"Idempotency-Key": idem}, data={"meta": _img_meta()}, files={"file": ("r.png", _FAKE_PNG, "image/png")})
    assert r1.status_code == 503
    assert (uid, idem) not in db.requests  # Cleaned up so retry works!
    assert cap.spent_today_paise() == 50  # 503 is uncertain: keep full estimate

    r2 = client.post("/captures/image", headers={"Idempotency-Key": idem}, data={"meta": _img_meta()}, files={"file": ("r.png", _FAKE_PNG, "image/png")})
    assert r2.status_code == 202
    assert r2.json()["results"][0]["outcome"] == "review"
    assert cap.spent_today_paise() == 100  # 50 uncertain retained + 50 settled


def test_docs_timeout_keeps_estimate_and_refusal_refunds(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SARVAM_DAILY_CAP_PAISE", "500")
    monkeypatch.setenv("DOCUMENTS_DAILY_CAP_PAISE", "500")
    db = _FakeDocDB()
    uid = str(uuid4())
    db.consents[(uid, "sarvam_image")] = True

    class _TimeoutProvider:
        def extract_text(self, file_bytes: bytes, mime_type: str, *, password=None) -> str:
            raise TimeoutError("Sarvam timed out")

    cap_to = InMemorySpendCapStore(daily_cap_paise=500)
    c_to = _build_client(db, {"id": uid}, provider=_TimeoutProvider(), cap_store=cap_to)
    r_to = c_to.post("/captures/image", headers={"Idempotency-Key": str(uuid4())}, data={"meta": _img_meta()}, files={"file": ("t.png", _FAKE_PNG, "image/png")})
    assert r_to.status_code == 503
    assert r_to.json()["error"]["code"] == "SARVAM_UNAVAILABLE"
    assert cap_to.spent_today_paise() == 50  # Timeout may still be billed: keep full estimate

    class _RefusalProvider:
        def extract_text(self, file_bytes: bytes, mime_type: str, *, password=None) -> str:
            raise ApiError(422, "VALIDATION", "wrong password")

    cap_ref = InMemorySpendCapStore(daily_cap_paise=500)
    c_ref = _build_client(db, {"id": uid}, provider=_RefusalProvider(), cap_store=cap_ref)
    r_ref = c_ref.post("/captures/image", headers={"Idempotency-Key": str(uuid4())}, data={"meta": _img_meta()}, files={"file": ("r.png", _FAKE_PNG + b"2", "image/png")})
    assert r_ref.status_code == 422
    assert cap_ref.spent_today_paise() == 0  # Certain 4xx refusal: refund


@pytest.mark.skipif(not os.getenv("TEST_DATABASE_URL"), reason="TEST_DATABASE_URL not set")
def test_documents_postgres_roundtrip(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DOCUMENTS_DAILY_CAP_PAISE", "100000000")
    monkeypatch.setenv("SARVAM_DAILY_CAP_PAISE", "100000000")
    from api.db import Settings
    from api.main import create_app

    settings = Settings(os.environ["TEST_DATABASE_URL"], demo_limit=100_000)
    app = create_app(settings)
    calls = 0

    class _PgFakeProvider:
        def extract_text(self, file_bytes: bytes, mime_type: str, *, password=None) -> str:
            nonlocal calls
            calls += 1
            if calls == 1:
                raise ApiError(503, "SARVAM_UNAVAILABLE", "boom")
            return "Asha Cafe\nGrand Total Rs 250.00\n25/12/2026"

    app.state.document_provider = _PgFakeProvider()
    with TestClient(app, client=(uuid4().hex, 1)) as client:
        sess = client.post("/demo/session")
        assert sess.status_code == 200
        tok = sess.json()["token"]
        auth = {"Authorization": f"Bearer {tok}"}

        # Without consent -> 403
        idem = str(uuid4())
        meta = _img_meta()
        r0 = client.post("/captures/image", headers={**auth, "Idempotency-Key": idem}, data={"meta": meta}, files={"file": ("r.png", _FAKE_PNG, "image/png")})
        assert r0.status_code == 403

        # Grant sarvam_image consent
        rc = client.post("/consents", headers={**auth, "Idempotency-Key": str(uuid4())}, json={"purpose": "sarvam_image", "granted": True, "policy_version": "1", "language": "en-IN"})
        assert rc.status_code == 204

        # First upload fails -> 503 and row cleaned up so same key can retry
        r1 = client.post("/captures/image", headers={**auth, "Idempotency-Key": idem}, data={"meta": meta}, files={"file": ("r.png", _FAKE_PNG, "image/png")})
        assert r1.status_code == 503

        # Retry with same key succeeds -> Review draft appears in GET /drafts
        r2 = client.post("/captures/image", headers={**auth, "Idempotency-Key": idem}, data={"meta": meta}, files={"file": ("r.png", _FAKE_PNG, "image/png")})
        assert r2.status_code == 202
        body = r2.json()
        assert body["results"][0]["outcome"] == "review"
        draft_id = body["results"][0]["draft"]["id"]

        # GET /drafts must include the uploaded draft
        dr = client.get("/drafts", headers=auth)
        assert dr.status_code == 200
        assert any(d["id"] == draft_id for d in dr.json()["items"])

        # Confirming the draft creates a real transaction (CaptureManual has no original_* fields)
        rcf = client.post(
            f"/drafts/{draft_id}/confirm",
            headers={**auth, "Idempotency-Key": str(uuid4()), "If-Match": "1"},
            json={
                "final": {
                    "txn_type": "spend",
                    "direction": "debit",
                    "amount_paise": 25000,
                    "merchant": "Asha Cafe",
                    "category": "food",
                    "essential": False,
                    "account_last4": None,
                    "event_time": body["results"][0]["draft"]["proposed"]["event_time"],
                },
                "merge_into": None,
            },
        )
        assert rcf.status_code == 200
        assert rcf.json()["transaction"] is not None

        # Pending, failed, and two different totals -> safe-to-spend stays 200 & confirm with typed amount works
        for label, ocr_text in (
            ("pending", "Paid to Cafe\nRs 250.00\nPayment pending"),
            ("failed", "Paid to Cafe\nRs 250.00\nPayment failed"),
            ("two_totals", "Chai Corner\nTotal Rs 200\nTotal Rs 300"),
        ):
            app.state.document_provider = _FakeProvider(ocr_text)
            rp = client.post(
                "/captures/image",
                headers={**auth, "Idempotency-Key": str(uuid4())},
                data={"meta": meta},
                files={"file": (f"{label}.png", _FAKE_PNG + label.encode(), "image/png")},
            )
            assert rp.status_code == 202, label
            assert client.get("/safe-to-spend", headers=auth).status_code == 200, label
            p_draft = rp.json()["results"][0]["draft"]
            assert p_draft["proposed"]["amount_paise"] is None, label
            rc2 = client.post(
                f"/drafts/{p_draft['id']}/confirm",
                headers={**auth, "Idempotency-Key": str(uuid4()), "If-Match": "1"},
                json={
                    "final": {
                        "txn_type": "spend",
                        "direction": "debit",
                        "amount_paise": 10000,
                        "merchant": "Cafe",
                        "category": "food",
                        "essential": False,
                        "account_last4": None,
                        "event_time": p_draft["proposed"]["event_time"],
                    },
                    "merge_into": None,
                },
            )
            assert rc2.status_code == 200, label

        # GET /captures/{id} through real Store.status() works for owner
        cid = body["capture_id"]
        g_ok = client.get(f"/captures/{cid}", headers=auth)
        assert g_ok.status_code == 200
        assert g_ok.json()["capture_id"] == cid

        # Another user gets 404
        other = client.post("/demo/session").json()["token"]
        assert client.get(f"/captures/{cid}", headers={"Authorization": f"Bearer {other}"}).status_code == 404

        # Manual capture GET /captures/{id} still returns 200
        rm = client.post(
            "/captures/manual",
            headers={**auth, "Idempotency-Key": str(uuid4())},
            json={
                "txn_type": "spend",
                "direction": "debit",
                "amount_paise": 5000,
                "merchant": "Tea",
                "category": "food",
                "essential": False,
                "account_last4": None,
                "event_time": body["results"][0]["draft"]["proposed"]["event_time"],
            },
        )
        assert rm.status_code == 200
        assert client.get(f"/captures/{rm.json()['capture_id']}", headers=auth).status_code == 200

        # Same key again returns same answer without calling provider again
        r3 = client.post("/captures/image", headers={**auth, "Idempotency-Key": idem}, data={"meta": meta}, files={"file": ("r.png", _FAKE_PNG, "image/png")})
        assert r3.status_code == 202
        assert r3.json() == body
        assert calls == 2


def test_scoped_spend_cap_isolates_voice_and_documents() -> None:
    """Voice at 2,000 paise must not block receipts; docs at 2,000 paise must not block voice."""
    from agents.sarvam.models import SpendCapExceededError
    from api.spend_cap import ScopedSpendCapStore

    class _C:
        def __init__(self, rows: list[tuple[Any, ...]]) -> None:
            self._rows = rows

        def fetchone(self) -> Optional[tuple[Any, ...]]:
            return self._rows[0] if self._rows else None

    class _FakeBudgetDB:
        def __init__(self) -> None:
            self.quota: dict[tuple[str, Any], int] = {}
            self.days: dict[str, int] = {}
            self.res: dict[str, tuple[str, int, Optional[int]]] = {}

        def execute(self, sql: str, params: tuple[Any, ...] = ()) -> _C:
            q = " ".join(sql.split())
            if q.startswith("INSERT INTO quota(scope,bucket,used)"):
                scope, bucket, change, _c1, cap, _c2, _c3 = params
                cur = self.quota.get((scope, bucket))
                if cur is None:
                    self.quota[(scope, bucket)] = max(change, 0)
                    return _C([(self.quota[(scope, bucket)],)])
                if cap is not None and cur + change > cap:
                    return _C([])
                nxt = max(cur + change, 0)
                self.quota[(scope, bucket)] = nxt
                return _C([(nxt,)])
            if q.startswith("INSERT INTO spend_days(day_ist)"):
                (day,) = params
                self.days.setdefault(day, 0)
                return _C([])
            if q.startswith("SELECT used_paise FROM spend_days"):
                (day,) = params
                return _C([(self.days.get(day, 0),)])
            if q.startswith("UPDATE spend_days SET used_paise=used_paise+%s"):
                delta, day = params
                self.days[day] = self.days.get(day, 0) + delta
                return _C([])
            if q.startswith("INSERT INTO spend_reservations"):
                rid, day, amt = params
                self.res[rid.hex] = (day, amt, None)
                return _C([])
            if q.startswith("UPDATE spend_reservations SET actual_paise=%s"):
                actual, rid = params
                entry = self.res.get(rid)
                if entry is None or entry[2] is not None:
                    return _C([])
                day, reserved, _ = entry
                self.res[rid] = (day, reserved, actual)
                return _C([(day, reserved)])
            raise AssertionError(f"Unexpected SQL: {q}")

        def __enter__(self) -> _FakeBudgetDB:
            return self

        def __exit__(self, *_: Any) -> None:
            return None

    class _FakeSettings:
        def __init__(self, db: _FakeBudgetDB) -> None:
            self._db = db

        def connect(self) -> _FakeBudgetDB:
            return self._db

    shared = _FakeBudgetDB()
    settings = _FakeSettings(shared)
    voice = ScopedSpendCapStore(settings, 8000, scope="voice:paise", sub_cap_paise=2000)
    docs = ScopedSpendCapStore(settings, 8000, scope="docs:paise", sub_cap_paise=2000)

    # 1. Fill voice to its full 2,000 paise limit -> receipt is STILL accepted.
    rv = voice.reserve(2000, purpose="stt")
    voice.settle(rv, 2000)
    with pytest.raises(SpendCapExceededError):
        voice.reserve(10, purpose="stt")

    rd = docs.reserve(50, purpose="document_ai")
    docs.settle(rd, 50)
    assert docs.spent_today_paise() == 2050
    # Double release after settle must not subtract from either counter.
    docs.release(rd)
    docs.release(rd)
    assert docs.spent_today_paise() == 2050
    assert list(shared.quota.values()) in ([2000, 50], [50, 2000])

    # 2. Fill documents to 2,000 paise (using a fresh day/store where voice has headroom).
    shared2 = _FakeBudgetDB()
    settings2 = _FakeSettings(shared2)
    voice2 = ScopedSpendCapStore(settings2, 8000, scope="voice:paise", sub_cap_paise=2000)
    docs2 = ScopedSpendCapStore(settings2, 8000, scope="docs:paise", sub_cap_paise=2000)
    rd2 = docs2.reserve(2000, purpose="document_ai")
    docs2.settle(rd2, 2000)
    with pytest.raises(SpendCapExceededError):
        docs2.reserve(50, purpose="document_ai")
    rv2 = voice2.reserve(100, purpose="stt")
    voice2.settle(rv2, 100)
    assert voice2.spent_today_paise() == 2100


def test_pdf_offset_zero_annotation():
    import io
    import re
    import pikepdf
    from api.documents import _statement_pages

    out = io.BytesIO()
    with pikepdf.Pdf.new() as pdf:
        page = pdf.add_blank_page()
        page.obj.Annots = pdf.make_indirect(pikepdf.Array())
        pdf.save(out)
    data = out.getvalue()
    obj = re.search(rb"/Annots (\d+) 0 R", data)[1]
    offset = data.index(b"\n" + obj + b" 0 obj") + 1
    data = data.replace(b"%010d 00000 n" % offset, b"0000000000 00000 n")
    with pikepdf.open(io.BytesIO(data), attempt_recovery=False) as pdf:
        assert len(pdf.pages) == 1
        assert any("offset 0" in w for w in pdf.get_warnings())
    assert _statement_pages(data, 5000) == 1


def test_pdf_reader_after_gates(monkeypatch):
    db, uid = _FakeDocDB(), str(uuid4())
    provider = _FakeProvider("never")
    client = _build_client(db, {"id": uid}, provider=provider)
    monkeypatch.setattr("api.documents.pdf_page_count", lambda data: pytest.fail("early reader"))
    monkeypatch.setenv("SARVAM_DAILY_CAP_PAISE", "500")
    monkeypatch.setenv("DOCUMENTS_DAILY_CAP_PAISE", "500")

    def upload():
        return client.post("/captures/statement", headers={"Idempotency-Key": str(uuid4())},
                           files={"file": ("s.pdf", b"%PDF-1.7", "application/pdf")})

    assert upload().status_code == 403
    db.consents[(uid, "sarvam_statement")] = True
    for setting in ("SARVAM_DAILY_CAP_PAISE", "DOCUMENTS_DAILY_CAP_PAISE"):
        monkeypatch.setenv(setting, "0")
        assert upload().status_code == 503
        monkeypatch.setenv(setting, "500")
    for results in ([False], [True, False]):
        monkeypatch.setattr("api.documents.allow_request", lambda *args: results.pop(0))
        assert upload().status_code == 429
    assert provider.calls == 0


def test_pdf_reader_busy(monkeypatch):
    import subprocess
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event
    from agents.documents.validator import pdf_page_count

    entered, release = Event(), Event()
    calls = []

    def slow(*args, **kwargs):
        calls.append(1)
        entered.set()
        assert release.wait(5)
        return SimpleNamespace(stdout=b"1")

    db, uid = _FakeDocDB(), str(uuid4())
    db.consents[(uid, "sarvam_statement")] = True
    provider = _FakeProvider("never")
    client = _build_client(db, {"id": uid}, provider=provider)
    monkeypatch.setenv("SARVAM_DAILY_CAP_PAISE", "500")
    monkeypatch.setenv("DOCUMENTS_DAILY_CAP_PAISE", "500")
    monkeypatch.setattr(subprocess, "run", slow)
    with ThreadPoolExecutor(1) as pool:
        first = pool.submit(pdf_page_count, b"%PDF-1.7")
        try:
            assert entered.wait(2)
            reply = client.post("/captures/statement", headers={"Idempotency-Key": str(uuid4())},
                                files={"file": ("s.pdf", b"%PDF-1.7", "application/pdf")})
            assert reply.status_code == 429
            assert reply.headers["retry-after"] == "1"
            assert provider.calls == 0
            assert len(calls) == 1
        finally:
            release.set()
        assert first.result() == 1


def test_pdf_linux_address_limit():
    import subprocess
    import sys
    from agents.documents import pdf_probe

    if sys.platform != "linux":
        pytest.skip("RLIMIT_AS production check needs Linux")
    # Inspect the real limits after the probe returns, inside the disposable child.
    script = """
import resource, runpy, sys
count = runpy.run_path(sys.argv[1])["main"]()
print(count, *resource.getrlimit(resource.RLIMIT_AS))
"""
    child = subprocess.run([sys.executable, "-P", "-c", script, pdf_probe.__file__],
                           input=compressed_pdf(20), capture_output=True, timeout=3, check=True)
    assert child.stdout.split() == [b"20", b"268435456", b"268435456"]


@pytest.mark.parametrize("cap,limit", [(2000, 8), (5000, 20)])
def test_pdf_budget_page_limit(monkeypatch, cap, limit):
    db, uid = _FakeDocDB(), str(uuid4())
    db.consents[(uid, "sarvam_statement")] = True
    provider = _FakeProvider("no transactions")
    budget = InMemorySpendCapStore(daily_cap_paise=limit * 50)
    client = _build_client(db, {"id": uid}, provider=provider, cap_store=budget)
    monkeypatch.setenv("SARVAM_DAILY_CAP_PAISE", "8000")
    monkeypatch.setenv("DOCUMENTS_DAILY_CAP_PAISE", str(cap))

    def upload(n, language="ta-IN"):
        return client.post("/captures/statement",
                           headers={"Idempotency-Key": str(uuid4()), "Language": language},
                           files={"file": ("s.pdf", compressed_pdf(n), "application/pdf")})

    reply = upload(limit + 1)
    assert reply.status_code == 422
    count = "more than 20" if limit == 20 else "9"
    assert f"has {count} pages. We can read up to {limit}." in reply.json()["error"]["message"]
    hindi = upload(limit + 1, "hi-IN")
    assert hindi.status_code == 422
    pages = "20 से ज़्यादा" if limit == 20 else "9"
    assert hindi.json()["error"]["message"] == (
        f"इस स्टेटमेंट में {pages} पन्ने हैं। हम अधिकतम {limit} पन्ने पढ़ सकते हैं। "
        "कृपया छोटा स्टेटमेंट अपलोड करें या भुगतान की जानकारी खुद भरें।"
    )
    assert provider.calls == 0
    assert upload(limit).status_code == 202
    assert upload(1).status_code == 429
    assert provider.calls == 1


def test_document_day_never_lands_after_now():
    from datetime import datetime
    from api.documents import _to_aware_datetime as when

    def at(text):
        return datetime.fromisoformat(f"{text}+05:30")

    morning, evening = at("2026-12-26T09:15:00"), at("2026-12-26T21:40:00")
    # Receipts carry the upload time: today's receipt is saved as paid now.
    assert when("2026-12-26", morning, morning) == morning
    assert when("2026-12-26", evening, evening) == evening
    # Statements carry no upload time: noon, but never later than now.
    assert when("2026-12-26", None, morning) == morning
    assert when("2026-12-26", None, evening) == at("2026-12-26T12:00:00")
    # An earlier day keeps its own date.
    assert when("2026-12-12", evening, evening) == at("2026-12-12T12:00:00")
    # Just after midnight in India it is still the day before in UTC.
    night = at("2026-12-26T00:20:00")
    assert when("2026-12-26", night, night) == night
    # A day still to come was misread, so the person checks it.
    assert when("2026-12-27", evening, evening) is None
    assert when(None, evening, evening) == evening
    assert when("2026-13-40", evening, evening) == evening


@pytest.mark.skipif(not os.getenv("TEST_DATABASE_URL"), reason="TEST_DATABASE_URL not set")
def test_todays_receipt_is_saved_and_lowers_the_balance(monkeypatch: pytest.MonkeyPatch) -> None:
    from datetime import datetime, timedelta, timezone
    monkeypatch.setenv("DOCUMENTS_DAILY_CAP_PAISE", "100000000")
    monkeypatch.setenv("SARVAM_DAILY_CAP_PAISE", "100000000")
    from api.db import Settings
    from api.main import create_app

    app = create_app(Settings(os.environ["TEST_DATABASE_URL"], demo_limit=100_000))
    today = datetime.now(timezone(timedelta(hours=5, minutes=30)))
    app.state.document_provider = _FakeProvider(f"Asha Cafe\nGrand Total Rs 250.00\n{today:%d/%m/%Y}")
    with TestClient(app, client=(uuid4().hex, 1)) as client:
        auth = {"Authorization": f"Bearer {client.post('/demo/session').json()['token']}"}

        def key():
            return {**auth, "Idempotency-Key": str(uuid4())}

        def balance():
            lines = client.get("/safe-to-spend", headers=auth).json()["lines"]
            return next(x["amount_paise"] for x in lines if x["key"] == "balance")

        client.post("/consents", headers=key(), json={"purpose": "sarvam_image", "granted": True, "policy_version": "1", "language": "en-IN"})
        before = balance()
        sent = client.post("/captures/image", headers=key(), data={"meta": _img_meta()}, files={"file": ("r.png", _FAKE_PNG, "image/png")})
        draft = sent.json()["results"][0]["draft"]
        final = {k: draft["proposed"][k] for k in ("txn_type", "direction", "amount_paise", "merchant", "category", "essential", "account_last4", "event_time")}
        done = client.post(f"/drafts/{draft['id']}/confirm", headers={**key(), "If-Match": "1"}, json={"final": final, "merge_into": None})
        assert done.status_code == 200, done.text
        assert client.get("/transactions", headers=auth).json()["items"][0]["id"] == done.json()["transaction"]["id"]
        assert balance() == before - 25000
