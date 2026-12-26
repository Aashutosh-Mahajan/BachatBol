import os
import socket
from time import monotonic

from fastapi.testclient import TestClient

from api.db import Settings
from api.main import create_app
from contracts.models import ErrorResponse

ORIGIN = "https://app.example.org"


def check_unavailable(app, path):
    # Skip startup migrations to model an outage after successful startup.
    client = TestClient(app, raise_server_exceptions=False)
    start = monotonic()
    response = client.get(path, headers={"Origin": ORIGIN})
    assert monotonic() - start < 10
    assert response.status_code == 503
    assert response.headers["access-control-allow-origin"] == ORIGIN
    error = ErrorResponse.model_validate(response.json()).error
    assert error.code == "DATABASE_UNAVAILABLE"
    assert error.retryable and error.retry_after_s == 5
    assert response.headers["retry-after"] == "5"
    assert "127.0.0.1" not in response.text


def test_unreachable_database(monkeypatch):
    monkeypatch.setenv("ALLOWED_ORIGINS", ORIGIN)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))  # Reserve a port without listening.
        settings = Settings(f"host=127.0.0.1 port={sock.getsockname()[1]}")
        check_unavailable(create_app(settings), "/health")


def test_stalled_statement(monkeypatch):
    monkeypatch.setenv("ALLOWED_ORIGINS", ORIGIN)
    settings = Settings(os.environ["TEST_DATABASE_URL"])
    app = create_app(settings)

    @app.get("/stall")
    def stall():
        with settings.connect() as db:
            db.execute("SELECT pg_sleep(15)")

    check_unavailable(app, "/stall")
    assert TestClient(app).get("/health").status_code == 200


def test_transaction_connection_diagnostic(caplog):
    from uuid import uuid4

    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        client = TestClient(
            create_app(Settings(f"host=127.0.0.1 port={sock.getsockname()[1]}"))
        )
        identifier = str(uuid4())
        response = client.get(
            f"/transactions/{identifier}", headers={"Authorization": "Bearer synthetic"}
        )
    assert response.status_code == 503
    logs = [r.message for r in caplog.records if r.name == "uvicorn.error"]
    assert any(
        "GET route=/transactions/{tx_id} pool=none phase=connect" in line
        for line in logs
    )
    assert all(identifier not in line and "synthetic" not in line for line in logs)
