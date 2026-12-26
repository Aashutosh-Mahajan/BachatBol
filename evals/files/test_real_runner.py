"""Offline tests for Task 59: real Document AI wiring and --max-paise guard."""
from __future__ import annotations

import json
from pathlib import Path
import sys

import httpx
from fastapi.testclient import TestClient

BASE_DIR = Path(__file__).resolve().parent
REPO_ROOT = BASE_DIR.parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from api.db import Settings
from api.documents_provider import SarvamDocumentProvider, sarvam_document_provider
from api.main import create_app
import run_eval


def test_app_document_provider_stays_off_without_key_or_caps(monkeypatch):
    settings = Settings(database_url="postgresql://unused", static_dir=None)
    monkeypatch.delenv("SARVAM_API_KEY", raising=False)
    monkeypatch.setenv("SARVAM_DAILY_CAP_PAISE", "2000")
    monkeypatch.setenv("DOCUMENTS_DAILY_CAP_PAISE", "2000")
    assert create_app(settings).state.document_provider is None

    monkeypatch.setenv("SARVAM_API_KEY", "fake-test-key-never-logged")
    monkeypatch.setenv("SARVAM_DAILY_CAP_PAISE", "0")
    assert create_app(settings).state.document_provider is None

    monkeypatch.setenv("SARVAM_DAILY_CAP_PAISE", "2000")
    monkeypatch.setenv("DOCUMENTS_DAILY_CAP_PAISE", "0")
    assert create_app(settings).state.document_provider is None


def test_app_document_provider_connects_when_key_and_caps_set(monkeypatch):
    settings = Settings(database_url="postgresql://unused", static_dir=None)
    monkeypatch.setenv("SARVAM_API_KEY", "fake-test-key-never-logged")
    monkeypatch.setenv("SARVAM_DAILY_CAP_PAISE", "2000")
    monkeypatch.setenv("DOCUMENTS_DAILY_CAP_PAISE", "2000")
    app = create_app(settings)
    assert isinstance(app.state.document_provider, SarvamDocumentProvider)


def test_real_provider_uses_fake_http_transport_and_respects_max_paise(monkeypatch, capsys):
    secret_marker = "SECRET-KEY-SHOULD-NEVER-PRINT"
    ocr_marker = "SUPER-PRIVATE-OCR-TEXT-DO-NOT-PRINT"
    monkeypatch.setenv("SARVAM_API_KEY", secret_marker)

    http_calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        http_calls.append(f"{request.method} {request.url.path}")
        if request.url.path == "/doc-ai/v1/job/parse":
            return httpx.Response(200, json={"job_id": "job-1", "status": "completed"})
        if request.url.path == "/doc-ai/v1/job/job-1/results":
            return httpx.Response(
                200,
                json={
                    "documents": [
                        {
                            "pages": [
                                {
                                    "page_num": 1,
                                    "text": f"{ocr_marker}\nDate: 2026-12-20\nGrand Total Rs 446.25",
                                }
                            ]
                        }
                    ]
                },
            )
        return httpx.Response(404, json={"error": "unexpected"})

    provider = sarvam_document_provider(
        transport=httpx.MockTransport(handler),
        poll_interval_s=0.0,
        timeout_s=5.0,
    )
    budget = run_eval._FakeSpendBudget()
    app = run_eval._build_local_fake_app(provider, budget)

    spec = json.loads((BASE_DIR / "expected.json").read_text(encoding="utf-8"))
    # Select 2 receipts (50p each = 100p total), cap at 50p -> must STOP BEFORE 2nd receipt.
    selected = run_eval._filter_files(spec["files"], ["rcpt_01_clear_grocery,rcpt_02_clear_pharmacy"])
    failures, settled, stopped = run_eval.run_suite(
        selected,
        real=True,
        max_paise=50,
        client_override=TestClient(app),
        auth_headers={"Authorization": "Bearer test"},
        settled_reader=lambda: sum(budget.settled),
    )

    out = capsys.readouterr().out
    assert failures == 0
    assert stopped == 1
    assert settled == 50
    assert http_calls == ["POST /doc-ai/v1/job/parse", "GET /doc-ai/v1/job/job-1/results"]
    assert secret_marker not in out
    assert ocr_marker not in out


def test_real_flag_refuses_without_max_paise_and_approval(monkeypatch, capsys):
    monkeypatch.setenv("SARVAM_API_KEY", "fake-key")
    monkeypatch.setattr(sys, "argv", ["run_eval.py", "--real"])
    assert run_eval.main() == 2
    assert "--max-paise" in capsys.readouterr().out

    monkeypatch.setattr(sys, "argv", ["run_eval.py", "--real", "--max-paise", "500"])
    assert run_eval.main() == 2
    assert "REFUSED" in capsys.readouterr().out


def test_503_counts_against_max_paise_and_stops_next_call(monkeypatch, capsys):
    """Per Task 39: 503/uncertain errors keep the full estimate and stop overspending."""
    monkeypatch.setenv("SARVAM_API_KEY", "fake-key")
    http_calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        http_calls.append(f"{request.method} {request.url.path}")
        return httpx.Response(503, json={"error": "provider down"})

    provider = sarvam_document_provider(
        transport=httpx.MockTransport(handler),
        poll_interval_s=0.0,
        timeout_s=5.0,
    )
    budget = run_eval._FakeSpendBudget()
    app = run_eval._build_local_fake_app(provider, budget)

    spec = json.loads((BASE_DIR / "expected.json").read_text(encoding="utf-8"))
    selected = run_eval._filter_files(spec["files"], ["rcpt_01_clear_grocery,rcpt_02_clear_pharmacy"])
    failures, settled, stopped = run_eval.run_suite(
        selected,
        real=True,
        max_paise=50,
        client_override=TestClient(app),
        auth_headers={"Authorization": "Bearer test"},
        settled_reader=lambda: sum(budget.settled),
    )

    out = capsys.readouterr().out
    assert failures == 1
    assert stopped == 1
    assert settled == 50
    assert http_calls == ["POST /doc-ai/v1/job/parse"]
    assert "would exceed --max-paise=50" in out
