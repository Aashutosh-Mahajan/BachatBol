"""Tests for agents.sarvam.dictate (fakes only, zero real Sarvam calls)."""
from __future__ import annotations

import json
import re

import httpx
import pytest

from agents.sarvam.client import SarvamConfig
from agents.sarvam.dictate import (
    DICTATE_MAX_BYTES,
    DICTATE_MAX_RESERVE_PAISE,
    DICTATE_MAX_VOCABULARY,
    DictateClient,
)
from agents.sarvam.models import (
    InvalidInputError,
    QuotaExhaustedError,
    RateLimitedError,
    SarvamTimeoutError,
    SpendCapExceededError,
)
from agents.sarvam.spend_cap import InMemorySpendCapStore


def _simple_rs_extractor(text: str) -> int | None:
    """Minimal test-only extractor for injected unit tests."""
    m = re.search(r"Rs\s+(\d+)", text)
    return int(m.group(1)) * 100 if m else None


def _make_client(
    handler,
    *,
    cap_paise: int = 1000,
    max_retries: int = 1,
    price_extractor=None,
) -> tuple[DictateClient, InMemorySpendCapStore]:
    store = InMemorySpendCapStore(daily_cap_paise=cap_paise)
    cfg = SarvamConfig(api_key="test-fake-key", max_retries=max_retries, backoff_base_s=0.0)
    client = DictateClient(
        cfg,
        spend_cap=store,
        transport=httpx.MockTransport(handler),
        sleep_fn=lambda _: None,
        price_extractor=price_extractor,
    )
    return client, store


def test_dictate_corrected_price_marks_amount_unsure_and_caps_vocab() -> None:
    seen_vocab_len = 0
    seen_lang = ""
    seen_path = ""

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal seen_vocab_len, seen_lang, seen_path
        seen_path = request.url.path
        assert request.headers["api-subscription-key"] == "test-fake-key"
        body = request.content.decode("utf-8", errors="ignore")
        assert "or-IN" in body
        seen_lang = "or-IN"
        marker = '[{"word":'
        start = body.find(marker)
        end = body.find("}]", start) + 2
        vocab = json.loads(body[start:end])
        seen_vocab_len = len(vocab)
        return httpx.Response(200, json={
            "request_id": "req-1",
            "model": "dictate-v1-2026-11-05",
            "transcript": "Can I buy a phone for Rs 2000?",
            "text": "Can I buy a phone for Rs 2500?",
            "language_code": "or-IN",
            "corrections": [{"heard": "Asha", "wrote": "Asha Stores", "source": "vocabulary"}],
            "degraded": None,
            "usage": {"audio_duration_s": 4.0, "words": 7, "llm_input_tokens": 20, "llm_output_tokens": 10},
        })

    vocab_60 = [f"Shop {i}" for i in range(60)]
    client, store = _make_client(handler, price_extractor=_simple_rs_extractor)
    with client:
        res = client.dictate_question(
            b"fake-audio",
            "audio/webm",
            language_code="od-IN",
            vocabulary=vocab_60,
        )

    assert seen_path == "/v2/dictate"
    assert seen_lang == "or-IN"
    assert seen_vocab_len == DICTATE_MAX_VOCABULARY
    assert res.requires_confirmation is True
    assert res.extracted_price_paise == 250_000
    assert res.transcript_price_paise == 200_000
    assert res.amount_unsure is True
    assert store.spent_today_paise() == 4


def test_dictate_degraded_with_amount_is_unsure_and_zero_cost() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={
            "request_id": "req-2",
            "model": "dictate-v1",
            "transcript": "Can I buy shoes for Rs 1500?",
            "text": "Can I buy shoes for Rs 1500?",
            "language_code": "en-IN",
            "corrections": [],
            "degraded": "llm_timeout",
            "usage": {"audio_duration_s": 5.0, "words": 6, "llm_input_tokens": 0, "llm_output_tokens": 0},
        })

    client, store = _make_client(handler, price_extractor=_simple_rs_extractor)
    with client:
        res = client.dictate_question(b"fake", "audio/mp4", duration_s=5.0)

    assert res.amount_unsure is True  # degraded -> text == transcript proves nothing
    assert res.extracted_price_paise == 150_000
    assert res.degraded == "llm_timeout"
    assert store.spent_today_paise() == 0


def test_dictate_missing_extractor_and_non_prices_never_invent_amount(monkeypatch: pytest.MonkeyPatch) -> None:
    import agents.sarvam.dictate as dictate_mod

    monkeypatch.setattr(dictate_mod, "_load_real_price_extractor", lambda: None)
    for phrase in (
        "Can I buy an iPhone 15?",
        "Trip in 3 days",
        "2 shirts",
        "2000 or 25000",
    ):
        def handler(request: httpx.Request, p: str = phrase) -> httpx.Response:
            return httpx.Response(200, json={
                "request_id": "req-np",
                "model": "dictate-v1",
                "transcript": p,
                "text": p,
                "language_code": "en-IN",
                "corrections": [],
                "degraded": None,
                "usage": {"audio_duration_s": 2.0, "words": 3},
            })

        client, _ = _make_client(handler, price_extractor=None)
        with client:
            res = client.dictate_question(b"fake", "audio/webm", duration_s=2.0)
        assert res.extracted_price_paise is None
        assert res.amount_unsure is True

    def boom(_: str) -> int | None:
        raise RuntimeError("extractor failed")

    def h_ok(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={
            "request_id": "req-boom",
            "model": "dictate-v1",
            "transcript": "Rs 500",
            "text": "Rs 500",
            "language_code": "en-IN",
            "corrections": [],
            "degraded": None,
            "usage": {"audio_duration_s": 2.0, "words": 2},
        })

    c_boom, _ = _make_client(h_ok, price_extractor=boom)
    with c_boom:
        res_boom = c_boom.dictate_question(b"fake", "audio/webm", duration_s=2.0)
    assert res_boom.extracted_price_paise is None
    assert res_boom.amount_unsure is True


def test_dictate_with_real_price_extractor() -> None:
    for phrase in (
        "Can I buy an iPhone 15?",
        "Trip in 3 days",
        "2 shirts",
        "2000 or 25000",
    ):
        def handler(request: httpx.Request, p: str = phrase) -> httpx.Response:
            return httpx.Response(200, json={
                "request_id": "req-real-np",
                "model": "dictate-v1",
                "transcript": p,
                "text": p,
                "language_code": "en-IN",
                "corrections": [],
                "degraded": None,
                "usage": {"audio_duration_s": 2.0, "words": 3},
            })

        client, _ = _make_client(handler, price_extractor=None)
        with client:
            res = client.dictate_question(b"fake", "audio/webm", duration_s=2.0)
        assert res.extracted_price_paise is None
        assert res.amount_unsure is False

    def h_25k(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={
            "request_id": "req-real-25k",
            "model": "dictate-v1",
            "transcript": "Can I buy a phone for 25,000?",
            "text": "Can I buy a phone for 25,000?",
            "language_code": "en-IN",
            "corrections": [],
            "degraded": None,
            "usage": {"audio_duration_s": 3.0, "words": 7},
        })

    client, _ = _make_client(h_25k, price_extractor=None)
    with client:
        res_25k = client.dictate_question(b"fake", "audio/webm", duration_s=3.0)
    assert res_25k.extracted_price_paise == 2_500_000
    assert res_25k.amount_unsure is False


def test_dictate_bad_usage_duration_settles_full_reservation() -> None:
    for bad_dur in ("abc", "inf", [1], True, -5):
        def handler(request: httpx.Request, d=bad_dur) -> httpx.Response:
            return httpx.Response(200, json={
                "request_id": "req-dur",
                "model": "dictate-v1",
                "transcript": "hello",
                "text": "hello",
                "language_code": "en-IN",
                "corrections": [],
                "degraded": None,
                "usage": {"audio_duration_s": d, "words": 1},
            })

        client, store = _make_client(handler, price_extractor=_simple_rs_extractor)
        with client:
            res = client.dictate_question(b"fake", "audio/webm")
        assert res.audio_duration_s == 0.0
        assert store.spent_today_paise() == DICTATE_MAX_RESERVE_PAISE


def test_dictate_empty_text_with_non_empty_transcript_is_unsure() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={
            "request_id": "req-empty-text",
            "model": "dictate-v1",
            "transcript": "Can I buy a phone?",
            "text": "",
            "language_code": "en-IN",
            "corrections": [],
            "degraded": None,
            "usage": {"audio_duration_s": 2.0, "words": 5},
        })

    client, _ = _make_client(handler, price_extractor=_simple_rs_extractor)
    with client:
        res = client.dictate_question(b"fake", "audio/webm", duration_s=2.0)

    assert res.silence is False
    assert res.amount_unsure is True


def test_dictate_silence() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={
            "request_id": "req-3",
            "model": "dictate-v1",
            "transcript": "",
            "text": "",
            "language_code": None,
            "corrections": [],
            "degraded": None,
            "usage": {"audio_duration_s": 2.0, "words": 0, "llm_input_tokens": 0, "llm_output_tokens": 0},
        })

    client, _ = _make_client(handler, price_extractor=_simple_rs_extractor)
    with client:
        res = client.dictate_question(b"fake", "audio/wav", duration_s=2.0)

    assert res.silence is True
    assert res.text == ""
    assert res.extracted_price_paise is None
    assert res.amount_unsure is False


def test_dictate_timeout_keeps_reservation_and_does_not_retry() -> None:
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        raise httpx.ReadTimeout("timed out")

    client, store = _make_client(handler, max_retries=1)
    with client:
        with pytest.raises(SarvamTimeoutError):
            client.dictate_question(b"fake", "audio/webm")

    assert calls == 1
    assert store.spent_today_paise() == DICTATE_MAX_RESERVE_PAISE


def test_dictate_402_and_429_release_reservation() -> None:
    def h402(request: httpx.Request) -> httpx.Response:
        return httpx.Response(402, json={"error": {"message": "insufficient credits"}})

    c402, s402 = _make_client(h402)
    with c402:
        with pytest.raises(QuotaExhaustedError):
            c402.dictate_question(b"fake", "audio/webm")
    assert s402.spent_today_paise() == 0

    def h429(request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, headers={"retry-after": "10"}, json={"error": {"message": "rate limited"}})

    c429, s429 = _make_client(h429)
    with c429:
        with pytest.raises(RateLimitedError) as exc_info:
            c429.dictate_question(b"fake", "audio/webm")
    assert exc_info.value.retry_after_s == 10
    assert s429.spent_today_paise() == 0


def test_dictate_over_long_oversized_empty_and_spend_cap() -> None:
    called = False

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal called
        called = True
        return httpx.Response(200, json={})

    client, _ = _make_client(handler, cap_paise=10)
    with client:
        with pytest.raises(InvalidInputError):
            client.dictate_question(b"fake", "audio/webm", duration_s=31.0)
        with pytest.raises(InvalidInputError):
            client.dictate_question(b"", "audio/webm")
        with pytest.raises(InvalidInputError):
            client.dictate_question(b"x" * (DICTATE_MAX_BYTES + 1), "audio/webm")
        with pytest.raises(SpendCapExceededError):
            client.dictate_question(b"fake", "audio/webm")

    assert called is False
