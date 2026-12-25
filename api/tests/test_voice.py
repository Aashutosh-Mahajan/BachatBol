"""Tests for api.voice (fakes only; no real Sarvam calls or audio storage)."""
from __future__ import annotations

from datetime import datetime, timezone
import json
from types import SimpleNamespace
from uuid import uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from api.errors import ApiError, register_errors
from api.session import Tenant, current_tenant
from api.voice import VOICE_MAX_BYTES, voice_router


class _FakeResult:
    def __init__(self, row=None):
        self._row = row

    def fetchone(self):
        return self._row


class _FakeDB:
    """Minimal in-memory tenant-scoped DB matching api.voice SQL queries."""

    def __init__(self) -> None:
        self.consents: dict[tuple[str, str], bool] = {}
        self.requests: dict[tuple[str, str], tuple[bytes, int, dict]] = {}
        self.captures: dict[str, tuple[str, dict]] = {}  # capture_id -> (owner_id, payload)
        self.drafts: list[dict] = []
        self.quotas: dict[str, int] = {}

    def execute(self, sql: str, params=()):
        s = " ".join(sql.split())
        if "pg_advisory_xact_lock" in s:
            return _FakeResult((1,))
        if s.startswith("SELECT id FROM users") or "FROM users" in s:
            return _FakeResult((1,))
        if "FROM accounts" in s:
            return _FakeResult((str(params[0]),))
        if s.startswith("SELECT EXISTS( SELECT 1 FROM consents"):
            uid = str(params[0])
            return _FakeResult((self.consents.get((uid, "sarvam_voice"), False),))
        if s.startswith("SELECT request_hash, status_code, response FROM requests"):
            row = self.requests.get((str(params[0]), str(params[1])))
            return _FakeResult(row)
        if s.startswith("INSERT INTO quota"):
            scope, limit = str(params[0]), int(params[1])
            used = self.quotas.get(scope, 0)
            if used < limit:
                self.quotas[scope] = used + 1
                return _FakeResult((used + 1,))
            return _FakeResult(None)
        if s.startswith("INSERT INTO requests"):
            self.requests[(str(params[0]), str(params[1]))] = (bytes(params[2]), 202, {})
            return _FakeResult()
        if s.startswith("INSERT INTO captures"):
            cid, uid, _key, _fp, payload = params
            self.captures[str(cid)] = (str(uid), payload.obj if hasattr(payload, "obj") else payload)
            return _FakeResult()
        if s.startswith("INSERT INTO drafts"):
            did, uid, cid, proposed, reason = params
            self.drafts.append({
                "id": str(did),
                "user_id": str(uid),
                "capture_id": str(cid),
                "proposed": proposed.obj if hasattr(proposed, "obj") else proposed,
                "reason": reason,
            })
            return _FakeResult()
        if s.startswith("UPDATE captures SET result="):
            payload, cid, uid = params
            if str(cid) in self.captures and self.captures[str(cid)][0] == str(uid):
                self.captures[str(cid)] = (str(uid), payload.obj if hasattr(payload, "obj") else payload)
            return _FakeResult()
        if s.startswith("UPDATE requests SET status_code=202"):
            payload, uid, key = params
            old = self.requests[(str(uid), str(key))]
            self.requests[(str(uid), str(key))] = (old[0], 202, payload.obj if hasattr(payload, "obj") else payload)
            return _FakeResult()
        if s.startswith("SELECT result FROM captures"):
            cid, uid = str(params[0]), str(params[1])
            rec = self.captures.get(cid)
            if rec is None or rec[0] != uid:
                return _FakeResult(None)
            return _FakeResult((rec[1],))
        return _FakeResult()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def _build_app(db: _FakeDB, active_user: dict[str, str], processor=None) -> TestClient:
    app = FastAPI()
    register_errors(app)
    app.state.settings = SimpleNamespace(
        connect=lambda: db,
        demo_limit=100,
        speech_ip_limit=300,
        speech_user_limit=5,
        account_limit=5,
    )
    if processor is not None:
        app.state.voice_processor = processor
    app.include_router(voice_router)

    def _override_tenant():
        return Tenant(db=db, user_id=active_user["id"])

    app.dependency_overrides[current_tenant] = _override_tenant
    return TestClient(app)


def _meta(duration_ms: int = 4000) -> str:
    return json.dumps({
        "duration_ms": duration_ms,
        "language_hint": "en-IN",
        "intent_hint": "expense",
        "recorded_at": datetime.now(timezone.utc).isoformat(),
    })


def test_voice_requires_consent_even_for_demo(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SARVAM_DAILY_CAP_PAISE", "500")
    db = _FakeDB()
    user = {"id": str(uuid4())}
    client = _build_app(db, user, processor=lambda *a: [])
    res = client.post(
        "/captures/voice",
        headers={"Idempotency-Key": str(uuid4())},
        data={"meta": _meta()},
        files={"file": ("clip.webm", b"fake-audio", "audio/webm")},
    )
    assert res.status_code == 403
    assert res.json()["error"]["code"] == "CONSENT_REQUIRED"


def test_voice_rejects_too_long_wrong_type_empty_url_and_oversize(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SARVAM_DAILY_CAP_PAISE", "500")
    db = _FakeDB()
    uid = str(uuid4())
    db.consents[(uid, "sarvam_voice")] = True
    client = _build_app(db, {"id": uid}, processor=lambda *a: [])

    # Too long (>30s)
    r_long = client.post("/captures/voice", headers={"Idempotency-Key": str(uuid4())}, data={"meta": _meta(31_000)}, files={"file": ("a.webm", b"abc", "audio/webm")})
    assert r_long.status_code == 422

    # Wrong MIME type
    r_mime = client.post("/captures/voice", headers={"Idempotency-Key": str(uuid4())}, data={"meta": _meta()}, files={"file": ("a.mp4", b"abc", "video/mp4")})
    assert r_mime.status_code == 415

    # Empty file
    r_empty = client.post("/captures/voice", headers={"Idempotency-Key": str(uuid4())}, data={"meta": _meta()}, files={"file": ("a.webm", b"", "audio/webm")})
    assert r_empty.status_code == 422

    # URL disguised as audio
    r_url = client.post("/captures/voice", headers={"Idempotency-Key": str(uuid4())}, data={"meta": _meta()}, files={"file": ("a.webm", b"https://evil.example/a.wav", "audio/webm")})
    assert r_url.status_code == 422

    # Real WAV header claiming 35s even though client meta claims 4s -> rejected server-side
    import io, wave
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(1000)
        wf.writeframes(b"\x00\x00" * 35_000)
    r_wav_long = client.post("/captures/voice", headers={"Idempotency-Key": str(uuid4())}, data={"meta": _meta(4_000)}, files={"file": ("long.wav", buf.getvalue(), "audio/wav")})
    assert r_wav_long.status_code == 422

    # Oversize (>10MB)
    r_big = client.post("/captures/voice", headers={"Idempotency-Key": str(uuid4())}, data={"meta": _meta()}, files={"file": ("a.webm", b"x" * (VOICE_MAX_BYTES + 1), "audio/webm")})
    assert r_big.status_code == 413


def test_voice_cap_zero_and_provider_errors(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SARVAM_DAILY_CAP_PAISE", "0")
    db = _FakeDB()
    uid = str(uuid4())
    db.consents[(uid, "sarvam_voice")] = True
    client = _build_app(db, {"id": uid}, processor=lambda *a: [])

    r_cap = client.post("/captures/voice", headers={"Idempotency-Key": str(uuid4())}, data={"meta": _meta()}, files={"file": ("a.webm", b"abc", "audio/webm")})
    assert r_cap.status_code == 429
    assert r_cap.json()["error"]["code"] == "SPEND_CAP_REACHED"
    assert "unavailable" in r_cap.json()["error"]["message"].lower()

    monkeypatch.setenv("SARVAM_DAILY_CAP_PAISE", "500")

    def boom(*args):
        raise ApiError(429, "RATE_LIMITED", "provider busy", retry_after=10)

    c_err = _build_app(db, {"id": uid}, processor=boom)
    r_err = c_err.post("/captures/voice", headers={"Idempotency-Key": str(uuid4())}, data={"meta": _meta()}, files={"file": ("a.webm", b"abc", "audio/webm")})
    assert r_err.status_code == 429
    assert r_err.json()["error"]["code"] == "RATE_LIMITED"


def test_voice_two_spends_drafts_only_idempotency_silence_and_cross_user_404(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SARVAM_DAILY_CAP_PAISE", "500")
    db = _FakeDB()
    user_a = str(uuid4())
    user_b = str(uuid4())
    db.consents[(user_a, "sarvam_voice")] = True
    db.consents[(user_b, "sarvam_voice")] = True
    active = {"id": user_a}

    calls = 0

    def two_spends(audio_bytes, mime, meta, cap):
        nonlocal calls
        calls += 1
        return [
            {"amount_paise": 2500, "direction": "debit", "merchant": "Chai", "category": "food", "confidence": 0.9, "reason": "voice_draft"},
            {"amount_paise": 12000, "direction": "debit", "merchant": "Auto", "category": "travel", "confidence": 0.85, "reason": "voice_draft"},
        ]

    client = _build_app(db, active, processor=two_spends)
    idem = str(uuid4())
    meta = _meta()

    r1 = client.post("/captures/voice", headers={"Idempotency-Key": idem}, data={"meta": meta}, files={"file": ("a.webm", b"audio-1", "audio/webm")})
    assert r1.status_code == 202
    body1 = r1.json()
    assert body1["state"] == "done"
    assert len(body1["results"]) == 2
    assert all(item["outcome"] == "review" and item["transaction"] is None for item in body1["results"])
    assert len(db.drafts) == 2

    # Repeat exact idempotency key -> returns saved result without calling provider again
    r2 = client.post("/captures/voice", headers={"Idempotency-Key": idem}, data={"meta": meta}, files={"file": ("a.webm", b"audio-1", "audio/webm")})
    assert r2.status_code == 202
    assert r2.json() == body1
    assert calls == 1

    # Same key with different payload -> 409
    r_conflict = client.post("/captures/voice", headers={"Idempotency-Key": idem}, data={"meta": meta}, files={"file": ("a.webm", b"different", "audio/webm")})
    assert r_conflict.status_code == 409

    # Owner can GET /captures/{id}
    cid = body1["capture_id"]
    assert client.get(f"/captures/{cid}").status_code == 200

    # Another user gets 404
    active["id"] = user_b
    assert client.get(f"/captures/{cid}").status_code == 404

    # Silence / no spend -> 202 done with empty results
    c_sil = _build_app(db, active, processor=lambda *a: [])
    r_sil = c_sil.post("/captures/voice", headers={"Idempotency-Key": str(uuid4())}, data={"meta": _meta()}, files={"file": ("s.webm", b"silence", "audio/webm")})
    assert r_sil.status_code == 202
    assert r_sil.json()["results"] == []
