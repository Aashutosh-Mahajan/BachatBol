import pytest
from fastapi.testclient import TestClient
from starlette.requests import Request

from api.db import Settings
from api.hosting import origins, port, visitor
from api.main import create_app


def test_cors(monkeypatch):
    origin = "https://demo.example"
    monkeypatch.setenv("ALLOWED_ORIGINS", "https://second.example, " + origin)
    client = TestClient(create_app(Settings("unused")))
    headers = {
        "Origin": origin,
        "Access-Control-Request-Method": "POST",
        "Access-Control-Request-Headers": "Authorization,Content-Type,Idempotency-Key,If-Match,Language",
    }

    def check(**extra):
        return client.options("/captures/manual", headers={**headers, **extra})

    assert (
        client.options(
            "/profile", headers={**headers, "Access-Control-Request-Method": "PUT"}
        ).status_code
        == 200
    )
    ok = check()
    assert ok.status_code == 200
    assert ok.headers["access-control-allow-origin"] == origin
    assert "access-control-allow-credentials" not in ok.headers
    assert check(Origin=origin + ".evil").status_code == 400
    assert check(**{"Access-Control-Request-Method": "PATCH"}).status_code == 400
    assert (
        client.options(
            "/account", headers={**headers, "Access-Control-Request-Method": "DELETE"}
        ).status_code
        == 200
    )
    assert check(**{"Access-Control-Request-Headers": "X-Untrusted"}).status_code == 400
    assert (
        client.get("/openapi.json", headers={"Origin": origin}).headers[
            "access-control-allow-origin"
        ]
        == origin
    )
    monkeypatch.delenv("ALLOWED_ORIGINS")
    assert not origins()
    monkeypatch.setenv("ALLOWED_ORIGINS", "*")
    with pytest.raises(ValueError):
        origins()


def test_forwarded(monkeypatch):
    def ip(value):
        return visitor(
            Request(
                {
                    "type": "http",
                    "client": ("127.0.0.1", 1234),
                    "headers": [(b"x-forwarded-for", value)],
                }
            )
        )

    monkeypatch.delenv("DIRECT_CLOUD_RUN", raising=False)
    assert ip(b"192.0.2.1") == "127.0.0.1"
    monkeypatch.setenv("DIRECT_CLOUD_RUN", "1")
    monkeypatch.setenv("K_SERVICE", "api")
    assert (
        ip(b"192.0.2.1, 203.0.113.2") == ip(b"192.0.2.3, 203.0.113.2") == "203.0.113.2"
    )
    assert {ip(f"2001:db8::{i}".encode()) for i in range(1, 11)} == {"2001:db8::/64"}
    assert ip(b"2001:db8:0:1::1") != ip(b"2001:db8::1")
    assert ip(b"::ffff:203.0.113.2") == ip(b"203.0.113.2")
    assert ip(b"192.0.2.1, invalid") == "unknown"


def test_port(monkeypatch):
    monkeypatch.delenv("PORT", raising=False)
    assert port() == 8000
    monkeypatch.setenv("PORT", "8080")
    assert port() == 8080
