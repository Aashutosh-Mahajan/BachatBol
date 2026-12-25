"""Offline tests for SarvamDocumentProvider using httpx.MockTransport (no real Sarvam calls)."""
from __future__ import annotations

import json
import httpx
import pytest

from api.documents_provider import MAX_TIMEOUT_S, SarvamDocumentProvider
from api.errors import ApiError


def _fake_results() -> dict:
    return {
        "job_id": "job-123",
        "type": "digitise",
        "status": "completed",
        "documents": [
            {
                "pages": [
                    {
                        "page_num": 2,
                        "blocks": [
                            {"text": "25/12/2026", "reading_order": 2},
                            {"text": "Grand Total Rs 250.00", "reading_order": 1},
                        ],
                    },
                    {
                        "page_num": 1,
                        "blocks": [
                            {"text": "Asha Cafe", "reading_order": 1},
                        ],
                    },
                ]
            }
        ],
    }


def test_doc_provider_submit_poll_and_results_in_reading_order() -> None:
    calls: list[tuple[str, str]] = []
    poll_count = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal poll_count
        calls.append((request.method, request.url.path))
        assert request.headers.get("api-subscription-key") == "test-key"
        if request.url.path == "/doc-ai/v1/job/parse":
            assert request.headers.get("Idempotency-Key") == "idem-1"
            return httpx.Response(200, json={"job_id": "job-123", "status": "pending"})
        if request.url.path == "/doc-ai/v1/job/job-123/status":
            poll_count += 1
            st = "running" if poll_count == 1 else "completed"
            return httpx.Response(200, json={"job_id": "job-123", "status": st})
        if request.url.path == "/doc-ai/v1/job/job-123/results":
            return httpx.Response(200, json=_fake_results())
        return httpx.Response(404)

    prov = SarvamDocumentProvider(
        api_key="test-key",
        poll_interval_s=0.0,
        transport=httpx.MockTransport(handler),
    )
    text = prov.extract_text(b"%PDF-1.4...", "application/pdf", idempotency_key="idem-1")
    assert text == "Asha Cafe\nGrand Total Rs 250.00\n25/12/2026"
    assert calls == [
        ("POST", "/doc-ai/v1/job/parse"),
        ("GET", "/doc-ai/v1/job/job-123/status"),
        ("GET", "/doc-ai/v1/job/job-123/status"),
        ("GET", "/doc-ai/v1/job/job-123/results"),
    ]


def test_doc_provider_refusal_4xx_and_429_vs_5xx_and_timeout() -> None:
    # 429 on submit -> ApiError(429) so api/documents.py refunds.
    def h429(_: httpx.Request) -> httpx.Response:
        return httpx.Response(429, text="secret user text should never leak")

    p429 = SarvamDocumentProvider(api_key="k", transport=httpx.MockTransport(h429))
    with pytest.raises(ApiError) as e429:
        p429.extract_text(b"png", "image/png")
    assert e429.value.status == 429
    assert "secret" not in str(e429.value)

    # 400 on submit -> ApiError(422) so api/documents.py refunds.
    def h400(_: httpx.Request) -> httpx.Response:
        return httpx.Response(400, json={"error": "bad file SECRET"})

    p400 = SarvamDocumentProvider(api_key="k", transport=httpx.MockTransport(h400))
    with pytest.raises(ApiError) as e400:
        p400.extract_text(b"png", "image/png")
    assert e400.value.status == 422
    assert "SECRET" not in str(e400.value)

    # 500 on submit -> ApiError(503) so api/documents.py keeps full estimate.
    def h500(_: httpx.Request) -> httpx.Response:
        return httpx.Response(500, text="boom")

    p500 = SarvamDocumentProvider(api_key="k", transport=httpx.MockTransport(h500))
    with pytest.raises(ApiError) as e500:
        p500.extract_text(b"png", "image/png")
    assert e500.value.status == 503

    # Timeout on submit -> ApiError(503), single attempt only.
    attempts = 0

    def hto(_: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        raise httpx.ReadTimeout("timed out")

    pto = SarvamDocumentProvider(api_key="k", transport=httpx.MockTransport(hto))
    with pytest.raises(ApiError) as eto:
        pto.extract_text(b"png", "image/png")
    assert eto.value.status == 503
    assert attempts == 1


def test_doc_provider_poll_timeout_and_failed_job_keep_estimate() -> None:
    # Job accepted then stays pending past deadline -> 503 (never refunds accepted job).
    now = [0.0]

    def fake_clock() -> float:
        return now[0]

    def fake_sleep(dt: float) -> None:
        now[0] += dt

    def h_pending(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/doc-ai/v1/job/parse":
            return httpx.Response(200, json={"job_id": "job-slow", "status": "pending"})
        return httpx.Response(200, json={"job_id": "job-slow", "status": "running"})

    p_slow = SarvamDocumentProvider(
        api_key="k",
        timeout_s=100.0,  # Must be clamped <= MAX_TIMEOUT_S (25 s < Cloud Run 30 s)
        poll_interval_s=5.0,
        transport=httpx.MockTransport(h_pending),
        sleep_fn=fake_sleep,
        clock_fn=fake_clock,
    )
    assert p_slow._timeout_s == MAX_TIMEOUT_S
    with pytest.raises(ApiError) as eslow:
        p_slow.extract_text(b"png", "image/png")
    assert eslow.value.status == 503

    # Job reaches terminal "failed" -> 503 (keeps estimate).
    def h_fail(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/doc-ai/v1/job/parse":
            return httpx.Response(200, json={"job_id": "job-f", "status": "pending"})
        return httpx.Response(200, json={"job_id": "job-f", "status": "failed"})

    p_fail = SarvamDocumentProvider(
        api_key="k",
        poll_interval_s=0.0,
        transport=httpx.MockTransport(h_fail),
    )
    with pytest.raises(ApiError) as efail:
        p_fail.extract_text(b"png", "image/png")
    assert efail.value.status == 503


def test_doc_provider_unreadable_json_raises_503_without_leaking_body() -> None:
    def h_bad(_: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"{not json SECRET_RECEIPT")

    p = SarvamDocumentProvider(api_key="k", transport=httpx.MockTransport(h_bad))
    with pytest.raises(ApiError) as exc:
        p.extract_text(b"png", "image/png")
    assert exc.value.status == 503
    assert "SECRET_RECEIPT" not in str(exc.value)


def test_doc_provider_html_table_parses_statement_and_402_webp_password() -> None:
    from agents.documents.parser import parse_statement_text

    table_html = (
        "<table>"
        "<tr><th>Date</th><th>Description</th><th>Debit</th><th>Credit</th><th>Balance</th></tr>"
        "<tr><td>24/12/2026</td><td>UPI Swiggy</td><td>300.00</td><td></td><td>9700.00</td></tr>"
        "<tr><td>25/12/2026</td><td>UPI Metro</td><td>50.00</td><td></td><td>9650.00</td></tr>"
        "</table>"
    )
    payload = {
        "job_id": "job-tbl",
        "type": "digitise",
        "status": "completed",
        "documents": [
            {
                "pages": [
                    {
                        "page_num": 1,
                        "blocks": [
                            {"text": table_html, "layout_tag": "table", "reading_order": 1},
                        ],
                    }
                ]
            }
        ],
    }

    def h_tbl(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/doc-ai/v1/job/parse":
            return httpx.Response(200, json={"job_id": "job-tbl", "status": "completed"})
        return httpx.Response(200, json=payload)

    prov = SarvamDocumentProvider(api_key="k", poll_interval_s=0.0, transport=httpx.MockTransport(h_tbl))
    text = prov.extract_text(b"%PDF-1.4...", "application/pdf")
    assert "24/12/2026 | UPI Swiggy | 300.00 | 9700.00" in text
    assert "25/12/2026 | UPI Metro | 50.00 | 9650.00" in text
    result = parse_statement_text(text)
    assert len(result.drafts) >= 1

    # 402 (our side / credits exhausted) -> 503 SARVAM_UNAVAILABLE, not 422.
    def h402(_: httpx.Request) -> httpx.Response:
        return httpx.Response(402, json={"error": "insufficient credits"})

    p402 = SarvamDocumentProvider(api_key="k", transport=httpx.MockTransport(h402))
    with pytest.raises(ApiError) as e402:
        p402.extract_text(b"png", "image/png")
    assert e402.value.status == 503

    # WEBP rejected 415 before outbound call.
    called = False

    def h_never(_: httpx.Request) -> httpx.Response:
        nonlocal called
        called = True
        return httpx.Response(200)

    p_never = SarvamDocumentProvider(api_key="k", transport=httpx.MockTransport(h_never))
    with pytest.raises(ApiError) as e_webp:
        p_never.extract_text(b"RIFF1234WEBP", "image/webp")
    assert e_webp.value.status == 415
    assert called is False

    # Password rejected 422 asking for an unlocked PDF (never sent).
    with pytest.raises(ApiError) as e_pw:
        p_never.extract_text(b"%PDF-1.4...", "application/pdf", password="secret")
    assert e_pw.value.status == 422
    assert "unlocked PDF" in str(e_pw.value)
    assert called is False
