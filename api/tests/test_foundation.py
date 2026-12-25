import os
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from threading import Barrier
from typing import Annotated
from uuid import UUID, uuid4

import psycopg
import pytest
from fastapi import Depends, Header, Request
from fastapi.testclient import TestClient

from api.db import Settings, migrate, set_owner
from api.errors import ApiError
from api.main import create_app
from api.replay import once
from api.session import Tenant, current_tenant, issue_demo


def probes(app):
    @app.post("/test/session")
    def session(request: Request):
        settings = request.app.state.settings
        with settings.connect() as db:
            token, _ = issue_demo(db, request.client.host, settings.demo_limit)
            return {"token": token}

    @app.post("/test/write")
    def write(
        body: dict,
        idempotency_key: Annotated[UUID, Header()],
        t: Annotated[Tenant, Depends(current_tenant, scope="function")],
    ):
        def apply():
            row = t.db.execute("""UPDATE accounts SET ledger_version=ledger_version+1
                 RETURNING id,ledger_version""").fetchone()
            if body.get("rollback"):
                raise ApiError(409, "VERSION_CONFLICT", "Rollback")
            return {"id": row[0], "version": row[1]}

        return once(t, idempotency_key, "/test/write", body, apply, status_code=201)

    @app.get("/test/read/{account_id}")
    def read(
        account_id: UUID,
        t: Annotated[Tenant, Depends(current_tenant, scope="function")],
    ):
        # No user filter here, deliberately exercise database policy.
        row = t.db.execute(
            "SELECT ledger_version FROM accounts WHERE id=%s", (account_id,)
        ).fetchone()
        if row is None:
            raise ApiError(404, "NOT_FOUND", "Missing account")
        return {"version": row[0]}


@pytest.fixture
def settings(tmp_path):
    (tmp_path / "index.html").write_text("Sample page")
    return Settings(os.environ["TEST_DATABASE_URL"], tmp_path, 100000)


@pytest.fixture
def client(settings):
    with TestClient(create_app(settings, configure=probes)) as c:
        yield c


def auth(client):
    return {
        "Authorization": "Bearer " + client.post("/test/session").json()["token"],
        "Idempotency-Key": str(uuid4()),
    }


def test_health_static_and_validation(client, settings):
    migrate(settings)
    assert client.get("/health").json() == {"status": "ok"}
    assert client.get("/").text == "Sample page"
    assert client.get("/missing").json()["error"]["code"] == "NOT_FOUND"
    headers = auth(client)
    headers["Idempotency-Key"] = "bad"
    response = client.post("/test/write", headers=headers, json={})
    assert response.status_code == 422
    assert response.json()["error"].keys() == {
        "code",
        "message",
        "retryable",
        "details",
        "retry_after_s",
        "request_id",
    }


def test_sessions_and_tenant_isolation(client, settings):
    a, b = auth(client), auth(client)
    b["Idempotency-Key"] = a["Idempotency-Key"]
    first = client.post("/test/write", headers=a, json={"amount": 1})
    second = client.post("/test/write", headers=b, json={"amount": 2})
    assert first.status_code == second.status_code == 201
    account = first.json()["id"]
    assert account != second.json()["id"]
    url = "/test/read/" + account
    assert client.get(url, headers=a).json() == {"version": 1}
    assert client.get(url, headers=b).status_code == 404
    assert client.get(url).status_code == 401
    assert client.get(url, headers={"Authorization": "Bearer bogus"}).status_code == 401
    with settings.connect() as db:
        assert db.execute("SELECT count(*) FROM accounts").fetchone() == (0,)
        set_owner(db, uuid4())
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            db.execute("INSERT INTO accounts(user_id) VALUES (%s)", (uuid4(),))


@pytest.mark.parametrize("different", [False, True])
def test_racing_requests(client, different):
    headers = auth(client)
    start = Barrier(2)

    def write(n):
        start.wait(timeout=10)
        return client.post("/test/write", headers=headers, json={"n": n})

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(write, [0, int(different)]))
    assert sorted(r.status_code for r in results) == (
        [201, 409] if different else [201, 201]
    )
    winner = next(r for r in results if r.status_code == 201)
    if different:
        assert (
            next(r for r in results if r.status_code == 409).json()["error"]["code"]
            == "IDEMPOTENCY_CONFLICT"
        )
    else:
        assert results[0].json() == results[1].json()
    assert client.get("/test/read/" + winner.json()["id"], headers=headers).json() == {
        "version": 1
    }


def test_rollback_and_replay(client):
    headers = auth(client)

    def send(body):
        return client.post("/test/write", headers=headers, json=body)

    assert send({"rollback": True}).status_code == 409
    original = send({"a": 1, "b": 2})
    assert original.json()["version"] == 1
    assert send({"b": 2, "a": 1}).json() == original.json()
    assert send({"a": 2}).status_code == 409


def test_expired_and_rate_limit(client, settings):
    with settings.connect() as db:
        ip = str(uuid4())
        token, _ = issue_demo(db, ip, 1, datetime.now(UTC) - timedelta(days=2))
        issue_demo(db, ip, 1)
        with pytest.raises(ApiError) as err:
            issue_demo(db, ip, 1)
        assert err.value.status == 429
        assert (
            db.execute("SELECT token_hash FROM sessions").fetchone()[0]
            != sha256(token.encode()).digest()
        )
    assert (
        client.get(
            "/test/read/" + str(uuid4()), headers={"Authorization": "Bearer " + token}
        ).status_code
        == 401
    )


def test_no_test_routes_in_app(settings):
    with TestClient(create_app(settings)) as c:
        assert c.get("/test/session").status_code == 404


def test_shared_wifi_limits(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "unused")
    for name in (
        "DEMO_SESSIONS_PER_HOUR",
        "SPEECH_PER_IP_PER_HOUR",
        "SPEECH_PER_USER_PER_HOUR",
    ):
        monkeypatch.delenv(name, raising=False)
    assert Settings.from_env() == Settings(
        "unused", Settings.from_env().static_dir, 100, 300, 5
    )
    monkeypatch.setenv("DEMO_SESSIONS_PER_HOUR", "10")
    monkeypatch.setenv("SPEECH_PER_IP_PER_HOUR", "2")
    monkeypatch.setenv("SPEECH_PER_USER_PER_HOUR", "0")
    limits = Settings.from_env()
    assert (limits.demo_limit, limits.speech_ip_limit, limits.speech_user_limit) == (
        10,
        2,
        0,
    )


def test_speech_bucket(settings, client):
    from api.speech import allow_request

    with settings.connect() as db:
        scope = "speech:ip:" + str(uuid4())
        assert not allow_request(db, scope, 0)
        assert allow_request(db, scope, 1)
        assert not allow_request(db, scope, 1)
        assert allow_request(db, scope + "other", 1)


def test_ipv6_demo_quota(settings, monkeypatch):
    monkeypatch.setenv("DIRECT_CLOUD_RUN", "1")
    monkeypatch.setenv("K_SERVICE", "demo")
    prefix = uuid4().int & 0xFFFFFFFF
    with TestClient(create_app(Settings(settings.database_url, demo_limit=8))) as app:

        def attempt(i):
            addr = f"2001:db8:{prefix >> 16:x}:{prefix & 65535:x}::{i:x}"
            return app.post(
                "/demo/session", headers={"X-Forwarded-For": addr}
            ).status_code

        assert [attempt(i) for i in range(1, 11)] == [200] * 8 + [429] * 2
