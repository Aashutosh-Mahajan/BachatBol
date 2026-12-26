import logging
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from api.boundary import JSON_LIMIT
from api.cleanup import cleanup
from api.db import Settings, migrate, set_owner
from api.main import create_app
from api.session import issue_demo, issue_session
from api.spend_cap import PostgresSpendCapStore, SpendCapExceededError


@pytest.fixture
def settings():
    config = Settings(os.environ["TEST_DATABASE_URL"])
    migrate(config)
    return config


def auth(session):
    return {"Authorization": "Bearer " + session["token"]}


def test_delete_account_clears_capture_quotas_only(settings):
    with TestClient(create_app(settings), client=(uuid4().hex, 1)) as client:
        account = client.post("/account").json()
        with settings.connect() as db:
            digest = sha256(account["token"].encode()).digest()
            db.execute("SELECT set_config('app.token_hash',%s,true)", (digest.hex(),))
            owner = db.execute("SELECT user_id FROM sessions WHERE token_hash=%s", (digest,)).fetchone()[0]
        scopes = [f"{kind}:user:{owner}" for kind in ("voice", "docs")]
        shared = "voice:paise:daily:" + uuid4().hex
        with settings.connect() as db:
            for name in scopes + [shared]:
                db.execute("INSERT INTO quota(scope,bucket,used) VALUES (%s,now(),1)", (name,))
        assert client.delete("/account", headers=auth(account)).status_code == 204
        with settings.connect() as db:
            rows = db.execute("SELECT scope FROM quota WHERE scope=ANY(%s)", (scopes + [shared],))
            assert rows.fetchall() == [(shared,)]


def test_recovery(settings, caplog):
    caplog.set_level(logging.INFO, logger="uvicorn.error")
    with TestClient(create_app(settings), client=(uuid4().hex, 1)) as c:
        account = c.post("/account").json()
        demo = c.post("/demo/session").json()
        assert c.post("/account/recovery-code", headers=auth(demo)).status_code == 403

        def rotate():
            response = c.post("/account/recovery-code", headers=auth(account))
            assert response.headers["cache-control"] == "no-store"
            return response.json()["recovery_code"]

        def use(code):
            return c.post("/account/recover", json={"recovery_code": code})

        first, code = rotate(), rotate()
        assert use(first).status_code == 401
        plain = code.replace("-", "")
        assert len(plain) == 26 and not set(plain).intersection("ILOU")
        with settings.connect() as db:
            digest = sha256(plain.encode()).digest()
            assert not db.execute("SELECT 1 FROM recovery_codes").fetchone()
            db.execute(
                "SELECT set_config('app.recovery_digest',%s,true)", (digest.hex(),)
            )
            assert db.execute("SELECT digest FROM recovery_codes").fetchall() == [
                (digest,)
            ]
        with ThreadPoolExecutor(2) as pool:
            responses = list(pool.map(use, [code.lower().replace("-", " ")] * 2))
        assert sorted(r.status_code for r in responses) == [200, 401]
        success = next(r for r in responses if r.status_code == 200)
        assert success.headers["cache-control"] == "no-store"
        assert success.json()["account_id"] == account["account_id"]
        assert c.get("/profile", headers=auth(account)).status_code == 401
        assert c.get("/profile", headers=auth(success.json())).status_code == 200
        assert (
            use(code).json()["error"]["message"]
            == use(first).json()["error"]["message"]
        )
        for _ in range(5):
            assert use(first).status_code == 401
        assert use(first).status_code == 429
        assert all(x not in caplog.text for x in (first, code, plain, account["token"]))


def test_limits(settings):
    from dataclasses import replace

    with TestClient(create_app(settings), client=(uuid4().hex, 1)) as c:
        for _ in range(6):
            assert c.post("/account").status_code == 200
    with TestClient(
        create_app(replace(settings, accounts_daily=1)), client=(uuid4().hex, 1)
    ) as c:
        assert c.post("/account").status_code == 429


def test_expiry(settings):
    now = datetime.now(UTC)
    with settings.connect() as db:

        def owner():
            return db.execute("SELECT active_user_id()").fetchone()[0]

        issue_demo(db, uuid4().hex, 1, now - timedelta(days=30))
        expired = owner()
        issue_demo(db, uuid4().hex, 1)
        live = owner()
        issue_session(db, uuid4().hex, 1, demo=False)
        private = owner()
        old, fresh = uuid4(), uuid4()
        for key, when in [(old, now - timedelta(hours=25)), (fresh, now)]:
            db.execute(
                """INSERT INTO requests(user_id,key,request_hash,response,saved_at)
                VALUES (%s,%s,'','{"audio_url":"data:audio/wav;base64,AA==","text":"kept"}',%s)""",
                (private, key, when),
            )
    cleanup(settings)
    with settings.connect() as db:
        for user in (live, private, expired):
            set_owner(db, user)
            assert bool(
                db.execute("SELECT 1 FROM users WHERE id=%s", (user,)).fetchone()
            ) == (user != expired)
        set_owner(db, private)
        rows = dict(
            db.execute("SELECT key,response FROM requests WHERE user_id=%s", (private,))
        )
        assert rows[old]["audio_url"] is None and rows[old]["text"] == "kept"
        assert rows[fresh]["audio_url"]


def test_boundary(settings, monkeypatch, caplog):
    monkeypatch.setenv("APP_ENV", "production")
    caplog.set_level(logging.INFO, logger="uvicorn.error")
    with TestClient(create_app(settings)) as c:
        for path in ("/docs", "/redoc", "/openapi.json"):
            assert c.get(path).status_code == 404
        for data in (b"x" * (JSON_LIMIT + 1), iter([b"x" * JSON_LIMIT, b"y"])):
            r = c.post("/consents?private=hidden", content=data)
            assert r.status_code == 413
            assert r.headers["x-request-id"] == r.json()["error"]["request_id"]
            assert r.headers["x-request-id"] in caplog.text
        assert "hidden" not in " ".join(
            record.message
            for record in caplog.records
            if record.name == "uvicorn.error"
        )


def test_shared_voice_budget(settings):
    network = uuid4().hex

    def store():
        return PostgresSpendCapStore(
            settings,
            1000,
            speech_network=network,
            clock=lambda: datetime(2050, 1, 1, tzinfo=UTC),
        )

    first = store().reserve(200, "speech")
    store().release(first)
    with pytest.raises(SpendCapExceededError):
        store().reserve(1, "speech")


@pytest.mark.parametrize(
    "limit,expected",
    [(1, ["SARVAM_UNAVAILABLE", "RATE_LIMITED"]), (None, ["SARVAM_UNAVAILABLE"] * 8)],
)
def test_shared_network_voice_limit(settings, monkeypatch, limit, expected):
    from dataclasses import replace

    from api.speech import SarvamClient

    calls = []

    def fake(self, *args, **kwargs):
        calls.append(self.spend_cap.speech_network)
        return None, "SARVAM_UNAVAILABLE"

    monkeypatch.setenv("SARVAM_DAILY_CAP_PAISE", "1000")
    monkeypatch.setattr(SarvamClient, "synthesize_speech_safe", fake)
    with TestClient(
        create_app(
            settings if limit is None else replace(settings, speech_ip_limit=limit)
        ),
        client=(uuid4().hex, 1),
    ) as c:
        for error in expected:
            headers = auth(c.post("/demo/session").json())
            headers["Idempotency-Key"] = str(uuid4())
            result = c.post(
                "/affordability",
                headers=headers,
                json={
                    "item": "phone",
                    "price_paise": 2500000,
                    "essential": False,
                    "language": "en-IN",
                },
            ).json()
            headers["Idempotency-Key"] = str(uuid4())
            speech = c.post(
                "/speech",
                headers=headers,
                json={"verdict_id": result["verdict_id"], "language": "en-IN"},
            )
            assert speech.json()["audio_error"] == error
        assert (
            len(calls) == expected.count("SARVAM_UNAVAILABLE")
            and len(set(calls)) == 1
            and calls[0]
        )


def test_unhandled_failure_has_trace_and_cors(settings, monkeypatch, caplog):
    origin = "https://app.example.org"
    monkeypatch.setenv("ALLOWED_ORIGINS", origin)
    app = create_app(settings)

    def lookup(value):
        raise KeyError(value)

    @app.get("/failure/{item}")
    def fail(item: str):
        lookup("synthetic-private-message")

    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.get(
            "/failure/synthetic-private-path?personal=synthetic-private-query",
            headers={"Origin": origin},
        )
        assert response.status_code == 500
        assert response.headers["access-control-allow-origin"] == origin
        assert (
            "x-request-id" in response.headers["access-control-expose-headers"].lower()
        )
        request_id = response.headers["x-request-id"]
        assert response.json()["error"]["request_id"] == request_id
        assert response.json()["error"]["code"] == "INTERNAL"
        assert f"request_id={request_id} status=500" in caplog.text
        cause = next(r for r in caplog.records if "error=KeyError" in r.message)
        assert (
            f"request_id={request_id} method=GET route=/failure/{{item}}"
            in cause.message
        )
        assert (
            f"api/tests/test_production.py:{lookup.__code__.co_firstlineno + 1}"
            in cause.message
        )
        assert cause.exc_info is None
        assert "synthetic-private" not in caplog.text + response.text


def test_stale_quota_cleanup(settings):
    from contextlib import nullcontext
    from types import SimpleNamespace

    scope = "account:" + uuid4().hex
    with settings.connect() as db:
        # Isolate the batch from stale counters left by earlier test runs.
        db.execute("CREATE TEMP TABLE quota (LIKE public.quota INCLUDING ALL)")
        db.execute(
            """INSERT INTO quota SELECT %s, now()-interval '100 days'-n*interval '1 hour', 1
                       FROM generate_series(1,101) n""",
            (scope,),
        )
        db.execute("INSERT INTO quota VALUES (%s,now(),2)", (scope,))
        cleanup(SimpleNamespace(connect=lambda: nullcontext(db)))
        assert db.execute("SHOW idle_in_transaction_session_timeout").fetchone() == (
            "5s",
        )
        rows = db.execute(
            "SELECT used FROM quota WHERE scope=%s ORDER BY bucket", (scope,)
        ).fetchall()
        assert rows == [(1,), (2,)]
        db.rollback()


def test_daily_warning(settings, caplog):
    with settings.connect() as db:
        # This synthetic day is isolated and the entire operation rolls back.
        day = datetime(2095, 1, 1, tzinfo=UTC)
        for _ in range(5):
            issue_session(db, uuid4().hex, 30, day, demo=False, daily_limit=5)
        db.rollback()
    for total in (4, 5):
        assert f"daily account quota used={total} limit=5" in caplog.text
