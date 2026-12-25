"""Tests for agents.sarvam against fake transports and a local loopback server.

Zero external network calls are made.
"""
from __future__ import annotations

import base64
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import threading

import httpx
import pytest

from agents.sarvam import (
    MODELS,
    InMemorySpendCapStore,
    InvalidInputError,
    MissingApiKeyError,
    QuotaExhaustedError,
    RateLimitedError,
    SarvamClient,
    SarvamConfig,
    SarvamTimeoutError,
    ServiceUnavailableError,
    SpendCapExceededError,
    TTS_REST_MAX_CHARS,
    normalize_language_code,
)
from contracts.models import SpeechResponse

IST = timezone(timedelta(hours=5, minutes=30))
FAKE_AUDIO = b"RIFFfakewavbytes"
FAKE_AUDIO_B64 = base64.b64encode(FAKE_AUDIO).decode("ascii")


def _make_client(
    handler,
    *,
    api_key: str | None = "test-fake-key",
    daily_cap_paise: int = 100,
    max_retries: int = 2,
    clock=None,
) -> tuple[SarvamClient, InMemorySpendCapStore, list[float]]:
    sleeps: list[float] = []
    cap = InMemorySpendCapStore(daily_cap_paise=daily_cap_paise, clock=clock)
    cfg = SarvamConfig(
        api_key=api_key,
        base_url="https://fake.sarvam.test",
        timeout_s=2.0,
        max_retries=max_retries,
        backoff_base_s=0.01,
        tts_estimated_cost_paise=10,
    )
    client = SarvamClient(
        cfg,
        spend_cap=cap,
        transport=httpx.MockTransport(handler),
        sleep_fn=sleeps.append,
    )
    return client, cap, sleeps


def test_tts_success_sends_expected_request_and_decodes_audio() -> None:
    seen: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["method"] = request.method
        seen["path"] = request.url.path
        seen["api_key"] = request.headers.get("api-subscription-key")
        seen["body"] = json.loads(request.content.decode("utf-8"))
        return httpx.Response(
            200,
            json={"request_id": "req-123", "audios": [FAKE_AUDIO_B64]},
        )

    client, cap, _ = _make_client(handler, daily_cap_paise=50)
    with client:
        result = client.synthesize_speech("अभी रुकिए।", "hi-IN")

    assert seen["method"] == "POST"
    assert seen["path"] == "/text-to-speech"
    assert seen["api_key"] == "test-fake-key"
    body = seen["body"]
    assert isinstance(body, dict)
    assert body["model"] == MODELS["tts"] == "bulbul:v4-flash"
    assert body["language_code"] == "hi-IN"
    assert body["text"] == "अभी रुकिए।"
    assert result.audio_bytes == FAKE_AUDIO
    assert result.audio_base64 == FAKE_AUDIO_B64
    assert result.request_id == "req-123"
    assert result.language_code == "hi-IN"
    assert cap.spent_today_paise() == 10


def test_tts_against_real_local_http_server() -> None:
    captured: dict[str, object] = {}

    class FakeSarvamHandler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length)
            captured["path"] = self.path
            captured["key"] = self.headers.get("api-subscription-key")
            captured["body"] = json.loads(raw.decode("utf-8"))
            payload = json.dumps({"request_id": "local-1", "audios": [FAKE_AUDIO_B64]}).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, format: str, *args: object) -> None:
            return

    server = HTTPServer(("127.0.0.1", 0), FakeSarvamHandler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        cap = InMemorySpendCapStore(daily_cap_paise=25)
        cfg = SarvamConfig(
            api_key="local-test-key",
            base_url=f"http://127.0.0.1:{port}",
            timeout_s=3.0,
            max_retries=0,
        )
        with SarvamClient(cfg, spend_cap=cap) as client:
            res = client.synthesize_speech("Yes, buy it.", "en-IN")
        assert captured["path"] == "/text-to-speech"
        assert captured["key"] == "local-test-key"
        assert res.audio_bytes == FAKE_AUDIO
        assert res.request_id == "local-1"
    finally:
        server.shutdown()
        server.server_close()


def test_default_spend_cap_is_zero_and_refuses_before_http() -> None:
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(200, json={"audios": [FAKE_AUDIO_B64]})

    cap = InMemorySpendCapStore()  # defaults to 0
    assert cap.daily_cap_paise == 0
    cfg = SarvamConfig(api_key="test-fake-key", base_url="https://fake.sarvam.test")
    with SarvamClient(cfg, spend_cap=cap, transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(SpendCapExceededError) as exc_info:
            client.synthesize_speech("Hello", "en-IN")
        res, err = client.synthesize_speech_safe("Hello", "en-IN")

    assert calls == 0
    assert exc_info.value.audio_error == "SPEND_CAP_REACHED"
    assert res is None
    assert err == "SPEND_CAP_REACHED"
    # Verify contract SpeechResponse accepts this error code.
    contract = SpeechResponse(
        text="Hello",
        language="en-IN",
        audio_url=None,
        audio_error=err,
        is_recorded=False,
        verify_status="fallback",
    )
    assert contract.audio_error == "SPEND_CAP_REACHED"


def test_spend_cap_resets_on_new_ist_day() -> None:
    now = [datetime(2026, 12, 25, 23, 55, tzinfo=IST)]

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"audios": [FAKE_AUDIO_B64]})

    client, cap, _ = _make_client(handler, daily_cap_paise=10, clock=lambda: now[0])
    with client:
        client.synthesize_speech("First", "en-IN")
        with pytest.raises(SpendCapExceededError):
            client.synthesize_speech("Second same IST day", "en-IN")
        # 10 minutes later is 26 Dec IST.
        now[0] = datetime(2026, 12, 26, 0, 5, tzinfo=IST)
        assert cap.spent_today_paise() == 0
        res = client.synthesize_speech("First next IST day", "en-IN")
        assert res.audio_bytes == FAKE_AUDIO


def test_spend_cap_is_thread_safe_under_concurrent_reservations() -> None:
    cap = InMemorySpendCapStore(daily_cap_paise=50)
    successes = 0
    failures = 0
    lock = threading.Lock()

    def worker() -> None:
        nonlocal successes, failures
        try:
            cap.reserve(10, purpose="bulbul_tts")
            with lock:
                successes += 1
        except SpendCapExceededError:
            with lock:
                failures += 1

    threads = [threading.Thread(target=worker) for _ in range(12)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert successes == 5
    assert failures == 7
    assert cap.spent_today_paise() == 50


def test_402_quota_exhausted_no_retry_and_releases_cap() -> None:
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(402, json={"error": {"message": "Insufficient quota"}})

    client, cap, sleeps = _make_client(handler, daily_cap_paise=50, max_retries=2)
    with client:
        with pytest.raises(QuotaExhaustedError) as exc_info:
            client.synthesize_speech("Hello", "en-IN")

    assert calls == 1
    assert sleeps == []
    assert exc_info.value.status_code == 402
    assert exc_info.value.audio_error == "SARVAM_UNAVAILABLE"
    assert cap.spent_today_paise() == 0


def test_429_rate_limited_retries_with_retry_after_then_succeeds() -> None:
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if calls == 1:
            return httpx.Response(429, headers={"Retry-After": "1"}, json={"message": "Rate limited"})
        return httpx.Response(200, json={"request_id": "ok-after-429", "audios": [FAKE_AUDIO_B64]})

    client, cap, sleeps = _make_client(handler, daily_cap_paise=50, max_retries=2)
    with client:
        res = client.synthesize_speech("Hello", "en-IN")

    assert calls == 2
    assert sleeps == [1.0]
    assert res.request_id == "ok-after-429"
    assert cap.spent_today_paise() == 10


def test_429_exhausted_raises_and_releases_cap() -> None:
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(429, headers={"Retry-After": "2"}, json={"message": "Still limited"})

    client, cap, _ = _make_client(handler, daily_cap_paise=50, max_retries=1)
    with client:
        with pytest.raises(RateLimitedError) as exc_info:
            client.synthesize_speech("Hello", "en-IN")

    assert calls == 2
    assert exc_info.value.retry_after_s == 2
    assert exc_info.value.audio_error == "RATE_LIMITED"
    assert cap.spent_today_paise() == 0


def test_503_service_unavailable_retries_and_releases_cap() -> None:
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(503, json={"message": "Down for maintenance"})

    client, cap, sleeps = _make_client(handler, daily_cap_paise=50, max_retries=2)
    with client:
        with pytest.raises(ServiceUnavailableError) as exc_info:
            client.synthesize_speech("Hello", "en-IN")

    assert calls == 3
    assert sleeps == [0.01, 0.02]
    assert exc_info.value.status_code == 503
    assert exc_info.value.audio_error == "SARVAM_UNAVAILABLE"
    assert cap.spent_today_paise() == 0


def test_timeout_retries_and_releases_cap() -> None:
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        raise httpx.ReadTimeout("timed out")

    client, cap, sleeps = _make_client(handler, daily_cap_paise=50, max_retries=1)
    with client:
        with pytest.raises(SarvamTimeoutError) as exc_info:
            client.synthesize_speech("Hello", "en-IN")

    assert calls == 2
    assert sleeps == [0.01]
    assert exc_info.value.audio_error == "SARVAM_UNAVAILABLE"
    assert cap.spent_today_paise() == 0


def test_odia_language_code_normalization_and_fallback() -> None:
    assert normalize_language_code("od-IN", service="tts") == "od-IN"
    assert normalize_language_code("or-IN", service="tts") == "od-IN"
    assert normalize_language_code("od-IN", service="stt") == "od-IN"
    assert normalize_language_code("or-IN", service="translate") == "od-IN"
    assert normalize_language_code("od-IN", service="dictate") == "or-IN"
    assert normalize_language_code("or-IN", service="realtime_stt") == "or-IN"
    assert normalize_language_code("xx-YY", service="tts") == "en-IN"
    assert normalize_language_code("", service="tts") == "en-IN"


def test_validation_and_missing_key_refuse_before_http() -> None:
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(200, json={"audios": [FAKE_AUDIO_B64]})

    no_key_client, _, _ = _make_client(handler, api_key=None)
    with no_key_client:
        assert "test-fake-key" not in repr(no_key_client.config)
        with pytest.raises(MissingApiKeyError):
            no_key_client.synthesize_speech("Hello", "en-IN")

    client, cap, _ = _make_client(handler, api_key="secret-should-not-appear")
    assert "secret-should-not-appear" not in repr(client.config)
    with client:
        with pytest.raises(InvalidInputError):
            client.synthesize_speech("   ", "en-IN")
        with pytest.raises(InvalidInputError):
            client.synthesize_speech("a" * (TTS_REST_MAX_CHARS + 1), "en-IN")
        with pytest.raises(InvalidInputError):
            client.synthesize_speech("Hello", "en-IN", pace=3.0)

    assert calls == 0
    assert cap.spent_today_paise() == 0
