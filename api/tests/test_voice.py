"""Tests for api.voice (fakes only; no real Sarvam calls or audio storage)."""
from __future__ import annotations

from datetime import datetime, timezone
import io
import json
import os
import sys
from types import SimpleNamespace
from uuid import uuid4
import wave

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from api.errors import ApiError, register_errors
from api.session import Tenant, current_tenant
from api.voice import VOICE_MAX_BYTES, voice_router


def _make_wav(duration_s: float = 1.0, sample_rate: int = 8000) -> bytes:
    buf = io.BytesIO()
    frames = max(1, int(duration_s * sample_rate))
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(b"\x00\x00" * frames)
    return buf.getvalue()


_WAV_1S = _make_wav(1.0)
_WAV_1S_ALT = _make_wav(1.2)


@pytest.fixture(autouse=True)
def _voice_is_on(monkeypatch):
    monkeypatch.setenv("VOICE_DAILY_CAP_PAISE", "1000000")


class _FakeResult:
    def __init__(self, row=None):
        self._row = row

    def fetchone(self):
        return self._row


class _FakeDB:
    def __init__(self) -> None:
        self.consents: dict[tuple[str, str], bool] = {}
        self.requests: dict[tuple[str, str], tuple[bytes, int, dict]] = {}
        self.captures: dict[str, tuple[str, dict]] = {}
        self.drafts: list[dict] = []
        self.quotas: dict[str, int] = {}
        self.snapshots: dict[str, dict] = {}
        self.active_uid: str = ""
        self.committed = 0

    def commit(self) -> None:
        self.committed += 1

    def cursor(self, row_factory=None):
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
        if "pg_advisory_xact_lock" in s or "set_config('app.user_id'" in s:
            return _FakeResult((1,))
        if s.startswith("DELETE FROM requests"):
            self.requests.pop((str(params[0]), str(params[1])), None)
            return _FakeResult()
        if s.startswith("SELECT ledger_snapshot FROM accounts"):
            return _FakeResult((self.snapshots.get(str(params[0]), {}),))
        if s.startswith("UPDATE accounts SET ledger_snapshot="):
            self.snapshots[str(params[1])] = params[0].obj if hasattr(params[0], "obj") else params[0]
            return _FakeResult()
        if "FROM users" in s:
            return _FakeResult((1,))
        if "FROM accounts" in s:
            return _FakeResult((str(params[0]),))
        if s.startswith("SELECT EXISTS( SELECT 1 FROM consents"):
            uid = str(params[0])
            return _FakeResult((self.consents.get((uid, "sarvam_voice"), False),))
        if s.startswith("SELECT 1 FROM requests"):
            saved = self.requests.get((str(params[0]), str(params[1])))
            return _FakeResult((1,) if saved and saved[1] is None and saved[2].get("attempt") == params[2] else None)
        if s.startswith("SELECT request_hash, status_code, response FROM requests"):
            return _FakeResult(self.requests.get((str(params[0]), str(params[1]))))
        if s.startswith("INSERT INTO quota"):
            scope, limit = str(params[0]), int(params[1])
            used = self.quotas.get(scope, 0)
            if used < limit:
                self.quotas[scope] = used + 1
                return _FakeResult((used + 1,))
            return _FakeResult(None)
        if s.startswith("INSERT INTO requests"):
            resp_obj = params[3].obj if (len(params) > 3 and hasattr(params[3], "obj")) else (params[3] if len(params) > 3 else None)
            self.requests[(str(params[0]), str(params[1]))] = (bytes(params[2]), None, resp_obj)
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
            cid = str(params[0])
            uid = str(params[1]) if len(params) > 1 else self.active_uid
            rec = self.captures.get(cid)
            return _FakeResult((rec[1],) if (rec and rec[0] == uid) else None)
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
    from api.routes import router as core_router
    app.include_router(core_router)
    def _tenant():
        db.active_uid = active_user["id"]
        return Tenant(db=db, user_id=active_user["id"])

    app.dependency_overrides[current_tenant] = _tenant
    return TestClient(app)


def _meta(duration_ms: int = 1000) -> str:
    return json.dumps({
        "duration_ms": duration_ms,
        "language_hint": "en-IN",
        "intent_hint": "expense",
        "recorded_at": datetime.now(timezone.utc).isoformat(),
    })


def test_voice_requires_consent_even_for_demo(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SARVAM_DAILY_CAP_PAISE", "500")
    db = _FakeDB()
    client = _build_app(db, {"id": str(uuid4())}, processor=lambda *a: [])
    res = client.post(
        "/captures/voice",
        headers={"Idempotency-Key": str(uuid4())},
        data={"meta": _meta()},
        files={"file": ("clip.wav", _WAV_1S, "audio/wav")},
    )
    assert res.status_code == 403
    assert res.json()["error"]["code"] == "CONSENT_REQUIRED"


def test_voice_rejects_too_long_wrong_type_empty_url_oversize_and_unverifiable_webm(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SARVAM_DAILY_CAP_PAISE", "500")
    db = _FakeDB()
    uid = str(uuid4())
    db.consents[(uid, "sarvam_voice")] = True
    client = _build_app(db, {"id": uid}, processor=lambda *a: [])

    # Meta too long (>30s)
    assert client.post("/captures/voice", headers={"Idempotency-Key": str(uuid4())}, data={"meta": _meta(31_000)}, files={"file": ("a.wav", _WAV_1S, "audio/wav")}).status_code == 422

    # Wrong MIME type
    assert client.post("/captures/voice", headers={"Idempotency-Key": str(uuid4())}, data={"meta": _meta()}, files={"file": ("a.mp4", b"abc", "video/mp4")}).status_code == 415

    # Empty file
    assert client.post("/captures/voice", headers={"Idempotency-Key": str(uuid4())}, data={"meta": _meta()}, files={"file": ("a.wav", b"", "audio/wav")}).status_code == 422

    # URL disguised as audio
    assert client.post("/captures/voice", headers={"Idempotency-Key": str(uuid4())}, data={"meta": _meta()}, files={"file": ("a.wav", b"https://evil.example/a.wav", "audio/wav")}).status_code == 422

    # Real WAV 35s with lying meta=4s -> rejected server-side
    assert client.post("/captures/voice", headers={"Idempotency-Key": str(uuid4())}, data={"meta": _meta(4_000)}, files={"file": ("long.wav", _make_wav(35.0), "audio/wav")}).status_code == 422

    # Lying WAV header claiming 1 s while carrying 40 s of PCM payload -> rejected server-side
    lying_wav = _make_wav(1.0, sample_rate=8000) + (b"\x00\x00" * (40 * 8000))
    assert client.post("/captures/voice", headers={"Idempotency-Key": str(uuid4())}, data={"meta": _meta(1_000)}, files={"file": ("lying.wav", lying_wav, "audio/wav")}).status_code == 422

    # WAV with out-of-range sample rate (e.g. multiplied by 100) -> 422
    assert client.post("/captures/voice", headers={"Idempotency-Key": str(uuid4())}, data={"meta": _meta(1_000)}, files={"file": ("badrate.wav", _make_wav(1.0, sample_rate=160_000), "audio/wav")}).status_code == 422

    # Plain text disguised as audio/wav -> 422 (NOT 503)
    assert client.post("/captures/voice", headers={"Idempotency-Key": str(uuid4())}, data={"meta": _meta()}, files={"file": ("fake.wav", b"not a wav file", "audio/wav")}).status_code == 422

    # Missing decoder (`av` absent) for WebM -> fails closed (503), never accepts unknown duration
    monkeypatch.setitem(sys.modules, "av", None)
    assert client.post("/captures/voice", headers={"Idempotency-Key": str(uuid4())}, data={"meta": _meta()}, files={"file": ("u.webm", b"webm-no-dur", "audio/webm")}).status_code == 503

    # Unknown-duration WebM (mock `av` yields 0 frames) -> rejected (422)
    class _EmptyContainer:
        streams = [SimpleNamespace(type="audio", sample_rate=48000)]

        def decode(self, stream):
            return []

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    fake_av = SimpleNamespace(open=lambda buf: _EmptyContainer())
    monkeypatch.setitem(sys.modules, "av", fake_av)
    assert client.post("/captures/voice", headers={"Idempotency-Key": str(uuid4())}, data={"meta": _meta()}, files={"file": ("u.webm", b"webm-empty", "audio/webm")}).status_code == 422

    # Oversize (>10MB)
    assert client.post("/captures/voice", headers={"Idempotency-Key": str(uuid4())}, data={"meta": _meta()}, files={"file": ("a.wav", b"x" * (VOICE_MAX_BYTES + 1), "audio/wav")}).status_code == 413


def test_voice_cap_zero_rate_limits_and_provider_errors(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SARVAM_DAILY_CAP_PAISE", "0")
    db = _FakeDB()
    uid = str(uuid4())
    db.consents[(uid, "sarvam_voice")] = True
    client = _build_app(db, {"id": uid}, processor=lambda *a: [])

    r_cap = client.post("/captures/voice", headers={"Idempotency-Key": str(uuid4())}, data={"meta": _meta()}, files={"file": ("a.wav", _WAV_1S, "audio/wav")})
    assert r_cap.status_code == 429
    assert r_cap.json()["error"]["code"] == "SPEND_CAP_REACHED"
    assert "unavailable" in r_cap.json()["error"]["message"].lower()

    # Per-user hourly limit
    monkeypatch.setenv("SARVAM_DAILY_CAP_PAISE", "500")
    monkeypatch.setenv("VOICE_PER_USER_PER_HOUR", "1")
    monkeypatch.setenv("VOICE_PER_IP_PER_HOUR", "10")
    assert client.post("/captures/voice", headers={"Idempotency-Key": str(uuid4())}, data={"meta": _meta()}, files={"file": ("a.wav", _WAV_1S, "audio/wav")}).status_code == 202
    assert client.post("/captures/voice", headers={"Idempotency-Key": str(uuid4())}, data={"meta": _meta()}, files={"file": ("a2.wav", _WAV_1S_ALT, "audio/wav")}).status_code == 429

    # Per-IP hourly limit (second user on same IP)
    uid2 = str(uuid4())
    db.consents[(uid2, "sarvam_voice")] = True
    monkeypatch.setenv("VOICE_PER_USER_PER_HOUR", "10")
    monkeypatch.setenv("VOICE_PER_IP_PER_HOUR", "1")
    c2 = _build_app(db, {"id": uid2}, processor=lambda *a: [])
    assert c2.post("/captures/voice", headers={"Idempotency-Key": str(uuid4())}, data={"meta": _meta()}, files={"file": ("b.wav", _WAV_1S, "audio/wav")}).status_code == 429

    # Provider error
    monkeypatch.setenv("VOICE_PER_IP_PER_HOUR", "50")

    def boom(*args):
        raise ApiError(429, "RATE_LIMITED", "provider busy", retry_after=10)

    c_err = _build_app(db, {"id": uid}, processor=boom)
    r_err = c_err.post("/captures/voice", headers={"Idempotency-Key": str(uuid4())}, data={"meta": _meta()}, files={"file": ("c.wav", _WAV_1S, "audio/wav")})
    assert r_err.status_code == 429
    assert r_err.json()["error"]["code"] == "RATE_LIMITED"


def test_voice_two_spends_drafts_only_idempotency_silence_and_cross_user_404(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SARVAM_DAILY_CAP_PAISE", "500")
    monkeypatch.setenv("VOICE_PER_USER_PER_HOUR", "20")
    monkeypatch.setenv("VOICE_PER_IP_PER_HOUR", "50")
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
            {"amount_paise": 2500, "direction": "debit", "merchant": "Chai", "category": "food", "confidence": 0.9, "reason": "low_confidence"},
            {"amount_paise": 12000, "direction": "debit", "merchant": "Auto", "category": "travel", "confidence": 0.85, "reason": "low_confidence"},
        ]

    client = _build_app(db, active, processor=two_spends)
    idem = str(uuid4())
    meta = _meta()

    r1 = client.post("/captures/voice", headers={"Idempotency-Key": idem}, data={"meta": meta}, files={"file": ("a.wav", _WAV_1S, "audio/wav")})
    assert r1.status_code == 202
    body1 = r1.json()
    assert body1["state"] == "done"
    assert len(body1["results"]) == 2
    assert all(item["outcome"] == "review" and item["transaction"] is None for item in body1["results"])
    assert len(db.drafts) == 2

    # Repeat exact idempotency key -> returns saved result without calling provider again
    r2 = client.post("/captures/voice", headers={"Idempotency-Key": idem}, data={"meta": meta}, files={"file": ("a.wav", _WAV_1S, "audio/wav")})
    assert r2.status_code == 202
    assert r2.json() == body1
    assert calls == 1

    # Same key with different payload -> 409
    assert client.post("/captures/voice", headers={"Idempotency-Key": idem}, data={"meta": meta}, files={"file": ("a2.wav", _WAV_1S_ALT, "audio/wav")}).status_code == 409

    # Owner can GET /captures/{id}; another user gets 404
    cid = body1["capture_id"]
    assert client.get(f"/captures/{cid}").status_code == 200
    active["id"] = user_b
    assert client.get(f"/captures/{cid}").status_code == 404

    # Silence / no spend -> 202 done with empty results
    c_sil = _build_app(db, active, processor=lambda *a: [])
    r_sil = c_sil.post("/captures/voice", headers={"Idempotency-Key": str(uuid4())}, data={"meta": _meta()}, files={"file": ("s.wav", _WAV_1S, "audio/wav")})
    assert r_sil.status_code == 202
    assert r_sil.json()["results"] == []


@pytest.mark.skipif(not os.getenv("TEST_DATABASE_URL"), reason="TEST_DATABASE_URL not set")
def test_voice_postgres_roundtrip(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SARVAM_DAILY_CAP_PAISE", "500")
    monkeypatch.setenv("VOICE_PER_USER_PER_HOUR", "20")
    monkeypatch.setenv("VOICE_PER_IP_PER_HOUR", "50")
    from api.db import Settings
    from api.main import create_app

    settings = Settings(os.environ["TEST_DATABASE_URL"], demo_limit=100_000)
    app = create_app(settings)
    calls = 0

    def flaky_voice(audio_bytes, mime, meta, cap):
        nonlocal calls
        calls += 1
        if calls == 1:
            raise ApiError(503, "SARVAM_UNAVAILABLE", "temporary failure")
        if calls == 2:
            return [{"amount_paise": 25000, "direction": "debit", "merchant": "Chai", "category": "food", "confidence": 0.8, "reason": "low_confidence"}]
        return [{"amount_paise": None, "direction": "debit", "merchant": "Shop", "category": "other", "confidence": 0.4, "reason": "missing_field"}]

    app.state.voice_processor = flaky_voice
    with TestClient(app) as client:
        sess = client.post("/demo/session")
        assert sess.status_code == 200
        auth = {"Authorization": f"Bearer {sess.json()['token']}"}
        idem = str(uuid4())
        meta = _meta()

        # Without consent -> 403
        assert client.post("/captures/voice", headers={**auth, "Idempotency-Key": idem}, data={"meta": meta}, files={"file": ("v.wav", _WAV_1S, "audio/wav")}).status_code == 403

        # Grant sarvam_voice consent
        assert client.post("/consents", headers={**auth, "Idempotency-Key": str(uuid4())}, json={"purpose": "sarvam_voice", "granted": True, "policy_version": "1", "language": "en-IN"}).status_code == 204

        # First upload fails -> 503 and row cleaned up so same key retries cleanly
        assert client.post("/captures/voice", headers={**auth, "Idempotency-Key": idem}, data={"meta": meta}, files={"file": ("v.wav", _WAV_1S, "audio/wav")}).status_code == 503

        before = client.get("/safe-to-spend", headers=auth).json()["safe_today_paise"]

        # Retry succeeds -> draft appears in GET /drafts and GET /captures/{id} works via Store.status()
        r2 = client.post("/captures/voice", headers={**auth, "Idempotency-Key": idem}, data={"meta": meta}, files={"file": ("v.wav", _WAV_1S, "audio/wav")})
        assert r2.status_code == 202
        cid = r2.json()["capture_id"]
        assert client.get(f"/captures/{cid}", headers=auth).status_code == 200
        other = client.post("/demo/session").json()["token"]
        assert client.get(f"/captures/{cid}", headers={"Authorization": f"Bearer {other}"}).status_code == 404
        draft = r2.json()["results"][0]["draft"]
        dr = client.get("/drafts", headers=auth)
        assert dr.status_code == 200
        assert any(d["id"] == draft["id"] for d in dr.json()["items"])

        # Confirming lowers safe-to-spend
        rc = client.post(
            f"/drafts/{draft['id']}/confirm",
            headers={**auth, "Idempotency-Key": str(uuid4()), "If-Match": "1"},
            json={
                "final": {
                    "txn_type": "spend",
                    "direction": "debit",
                    "amount_paise": 25000,
                    "merchant": "Chai",
                    "category": "food",
                    "essential": False,
                    "account_last4": None,
                    "event_time": draft["proposed"]["event_time"],
                },
                "merge_into": None,
            },
        )
        assert rc.status_code == 200
        after = client.get("/safe-to-spend", headers=auth).json()["safe_today_paise"]
        assert after < before

        # Unclear/blank amount draft leaves /safe-to-spend at 200
        r3 = client.post("/captures/voice", headers={**auth, "Idempotency-Key": str(uuid4())}, data={"meta": meta}, files={"file": ("v2.wav", _WAV_1S_ALT, "audio/wav")})
        assert r3.status_code == 202
        assert client.get("/safe-to-spend", headers=auth).status_code == 200
