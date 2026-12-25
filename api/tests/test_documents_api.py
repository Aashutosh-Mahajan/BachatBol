"""Tests for api.documents (fakes only; no real Document AI calls or file storage)."""
from __future__ import annotations

from datetime import datetime, timezone
import json
from types import SimpleNamespace
from uuid import uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from agents.documents import MAX_DOCUMENT_BYTES
from api.documents import documents_router
from api.errors import register_errors
from api.session import Tenant, current_tenant

_FAKE_PNG = b"\x89PNG\r\n\x1a\n" + b"fake-png-content"
_FAKE_PDF = b"%PDF-1.4\n1 0 obj << /Type /Page >> endobj\n"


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
        self.committed = 0

    def commit(self) -> None:
        self.committed += 1

    def execute(self, sql: str, params=()):
        s = " ".join(sql.split())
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
            cid, uid = str(params[0]), str(params[1])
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


def _build_client(db: _FakeDocDB, active: dict[str, str], provider=None) -> TestClient:
    app = FastAPI()
    register_errors(app)
    app.state.settings = SimpleNamespace(connect=lambda: db)
    if provider is not None:
        app.state.document_provider = provider
    app.include_router(documents_router)
    app.dependency_overrides[current_tenant] = lambda: Tenant(db=db, user_id=active["id"])
    return TestClient(app)


def _img_meta(kind: str = "receipt") -> str:
    return json.dumps({"kind": kind, "taken_at": datetime.now(timezone.utc).isoformat()})


def test_docs_pre_provider_rejections_locked_huge_bad_magic_and_pages(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SARVAM_DAILY_CAP_PAISE", "500")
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
    locked = _FAKE_PDF + b" /Encrypt 10 0 R"
    r_lock = client.post("/captures/statement", headers={"Idempotency-Key": str(uuid4())}, files={"file": ("s.pdf", locked, "application/pdf")})
    assert r_lock.status_code == 422

    # Too many pages (>50)
    many_pages = b"%PDF-1.4\n" + (b"/Type /Page\n" * 51)
    r_pages = client.post("/captures/statement", headers={"Idempotency-Key": str(uuid4())}, files={"file": ("s.pdf", many_pages, "application/pdf")})
    assert r_pages.status_code == 422

    assert prov.calls == 0


def test_docs_blurry_not_receipt_and_cap_zero(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SARVAM_DAILY_CAP_PAISE", "0")
    db = _FakeDocDB()
    uid = str(uuid4())
    active = {"id": uid}

    # Missing consent -> 403 CONSENT_REQUIRED (demos included)
    c_nocons = _build_client(db, active, provider=_FakeProvider("x"))
    r_nc = c_nocons.post("/captures/image", headers={"Idempotency-Key": str(uuid4())}, data={"meta": _img_meta()}, files={"file": ("r.png", _FAKE_PNG, "image/png")})
    assert r_nc.status_code == 403
    assert r_nc.json()["error"]["code"] == "CONSENT_REQUIRED"

    db.consents[(uid, "sarvam_image")] = True
    c_cap = _build_client(db, active, provider=_FakeProvider("x"))
    r_cap = c_cap.post("/captures/image", headers={"Idempotency-Key": str(uuid4())}, data={"meta": _img_meta()}, files={"file": ("r.png", _FAKE_PNG, "image/png")})
    assert r_cap.status_code == 429

    monkeypatch.setenv("SARVAM_DAILY_CAP_PAISE", "500")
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
    db = _FakeDocDB()
    user_a = str(uuid4())
    user_b = str(uuid4())
    db.consents[(user_a, "sarvam_statement")] = True
    db.consents[(user_b, "sarvam_statement")] = True
    active = {"id": user_a}
    # Pre-existing alert overlapping row 1 (450.00 debit on 2026-12-24)
    db.txns.append((user_a, 45_000, "debit", "999888777666", datetime(2026, 12, 24, 12, 0, tzinfo=timezone.utc)))

    stmt = (
        "Opening Balance 30,000.00\n"
        "24/12/2026 UPI Swiggy Ref 999888777666 Dr 450.00 29,550.00\n"
        "25/12/2026 DMart Dr 1,250.00 28,300.00\n"
    )
    prov = _FakeProvider(stmt)
    client = _build_client(db, active, provider=prov)

    r1 = client.post("/captures/statement", headers={"Idempotency-Key": str(uuid4())}, files={"file": ("s.pdf", _FAKE_PDF, "application/pdf")})
    assert r1.status_code == 202
    body1 = r1.json()
    assert len(body1["results"]) == 1
    assert body1["results"][0]["outcome"] == "review"
    assert body1["results"][0]["draft"]["proposed"]["amount_paise"] == 125_000
    assert prov.calls == 1

    # Same file twice (same user) -> ignored/repost, provider NOT called again
    r2 = client.post("/captures/statement", headers={"Idempotency-Key": str(uuid4())}, files={"file": ("s.pdf", _FAKE_PDF, "application/pdf")})
    assert r2.status_code == 202
    assert r2.json()["results"][0]["outcome"] == "ignored"
    assert prov.calls == 1

    # Cross-user GET /captures/{id} -> 404
    cid = body1["capture_id"]
    assert client.get(f"/captures/{cid}").status_code == 200
    active["id"] = user_b
    assert client.get(f"/captures/{cid}").status_code == 404
