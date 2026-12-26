"""Fake-server tests for Saaras v4 `SarvamClient.transcribe_audio`.

Zero external network calls are made.
"""
from __future__ import annotations

import httpx
import pytest

from agents.sarvam import (
    MODELS,
    STT_REST_MAX_BYTES,
    STT_REST_MAX_SECONDS,
    InMemorySpendCapStore,
    InvalidInputError,
    QuotaExhaustedError,
    RateLimitedError,
    SarvamClient,
    SarvamConfig,
    SarvamTimeoutError,
    ServiceUnavailableError,
    SpendCapExceededError,
    estimate_stt_cost_paise,
)

FAKE_AUDIO = b"RIFFfakewebaudiobytes"


def _make_client(
    handler,
    *,
    daily_cap_paise: int = 100,
    max_retries: int = 1,
    max_retry_wait_s: float = 2.0,
) -> tuple[SarvamClient, InMemorySpendCapStore, list[float]]:
    sleeps: list[float] = []
    cap = InMemorySpendCapStore(daily_cap_paise=daily_cap_paise)
    cfg = SarvamConfig(
        api_key="test-fake-key",
        base_url="https://fake.sarvam.test",
        timeout_s=6.0,
        max_retries=max_retries,
        backoff_base_s=0.01,
        max_retry_wait_s=max_retry_wait_s,
    )
    client = SarvamClient(
        cfg,
        spend_cap=cap,
        transport=httpx.MockTransport(handler),
        sleep_fn=sleeps.append,
    )
    return client, cap, sleeps


def test_stt_success_chrome_webm_and_safari_mp4() -> None:
    seen: list[tuple[str, str, str | None]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((request.method, request.url.path, request.headers.get("api-subscription-key")))
        assert request.headers.get("content-type", "").startswith("multipart/form-data")
        return httpx.Response(
            200,
            json={
                "request_id": "stt-1",
                "transcript": "chai 30 and auto 90",
                "language_code": "en-IN",
                "language_probability": 0.96,
            },
        )

    client, cap, _ = _make_client(handler, daily_cap_paise=100)
    with client:
        res_webm = client.transcribe_audio(
            FAKE_AUDIO, filename="clip.webm", content_type="audio/webm;codecs=opus",
            language_code="or-IN", duration_ms=12_000,
        )
        res_mp4 = client.transcribe_audio(
            FAKE_AUDIO, filename="clip.m4a", content_type="audio/mp4",
            duration_ms=6_000,
        )

    assert seen == [
        ("POST", "/speech-to-text", "test-fake-key"),
        ("POST", "/speech-to-text", "test-fake-key"),
    ]
    assert res_webm.model == MODELS["stt"] == "saaras:v4"
    assert res_webm.transcript == "chai 30 and auto 90"
    assert res_webm.language_probability == 0.96
    assert res_mp4.request_id == "stt-1"
    # 12s -> ceil(12000 * 50 / 60000) = 10; 6s -> 5; total = 15 paise.
    assert cap.spent_today_paise() == 15
    assert len(cap._active) == 0


def test_stt_cost_scaling_and_unknown_duration_reserves_30s() -> None:
    assert estimate_stt_cost_paise(1000) == 1
    assert estimate_stt_cost_paise(30_000) == 25
    assert estimate_stt_cost_paise(None) == 25

    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(200, json={"transcript": "ok"})

    client, cap, _ = _make_client(handler, daily_cap_paise=20)
    with client:
        with pytest.raises(SpendCapExceededError) as exc_info:
            client.transcribe_audio(FAKE_AUDIO, duration_ms=None)

    assert calls == 0
    assert exc_info.value.requested_paise == 25
    assert cap.spent_today_paise() == 0


def test_stt_default_cap_zero_refuses_before_http() -> None:
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(200, json={"transcript": "ok"})

    client, _, _ = _make_client(handler, daily_cap_paise=0)
    with client:
        with pytest.raises(SpendCapExceededError):
            client.transcribe_audio(FAKE_AUDIO, duration_ms=5000)
    assert calls == 0


def test_stt_402_releases_cap_no_retry() -> None:
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(402, json={"message": "Insufficient quota"})

    client, cap, sleeps = _make_client(handler, daily_cap_paise=100, max_retries=1)
    with client:
        with pytest.raises(QuotaExhaustedError):
            client.transcribe_audio(FAKE_AUDIO, duration_ms=10_000)

    assert calls == 1
    assert sleeps == []
    assert cap.spent_today_paise() == 0


def test_stt_429_retries_then_succeeds() -> None:
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if calls == 1:
            return httpx.Response(429, headers={"Retry-After": "1"}, json={"message": "Limited"})
        return httpx.Response(200, json={"transcript": "chai 20", "request_id": "stt-ok"})

    client, cap, sleeps = _make_client(handler, daily_cap_paise=100, max_retries=1)
    with client:
        res = client.transcribe_audio(FAKE_AUDIO, duration_ms=6_000)

    assert calls == 2
    assert sleeps == [1.0]
    assert res.transcript == "chai 20"
    assert cap.spent_today_paise() == 5


def test_stt_503_releases_cap_after_retry() -> None:
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(503, json={"message": "Unavailable"})

    client, cap, _ = _make_client(handler, daily_cap_paise=100, max_retries=1)
    with client:
        with pytest.raises(ServiceUnavailableError):
            client.transcribe_audio(FAKE_AUDIO, duration_ms=6_000)

    assert calls == 2
    assert cap.spent_today_paise() == 0


def test_stt_timeout_keeps_uncertain_charge_no_retry() -> None:
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        raise httpx.ReadTimeout("timeout")

    client, cap, sleeps = _make_client(handler, daily_cap_paise=100, max_retries=1)
    with client:
        with pytest.raises(SarvamTimeoutError):
            client.transcribe_audio(FAKE_AUDIO, duration_ms=12_000)

    assert calls == 1
    assert sleeps == []
    assert cap.spent_today_paise() == 10


def test_stt_validation_rejects_bad_duration_size_mime_mode() -> None:
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(200, json={"transcript": "ok"})

    client, cap, _ = _make_client(handler, daily_cap_paise=100)
    with client:
        with pytest.raises(InvalidInputError):
            client.transcribe_audio(b"")
        with pytest.raises(InvalidInputError):
            client.transcribe_audio(FAKE_AUDIO, duration_ms=STT_REST_MAX_SECONDS * 1000 + 1)
        with pytest.raises(InvalidInputError):
            client.transcribe_audio(b"x" * (STT_REST_MAX_BYTES + 1))
        with pytest.raises(InvalidInputError):
            client.transcribe_audio(FAKE_AUDIO, content_type="video/avi")
        with pytest.raises(InvalidInputError):
            client.transcribe_audio(FAKE_AUDIO, mode="invalid_mode")

    assert calls == 0
    assert cap.spent_today_paise() == 0
