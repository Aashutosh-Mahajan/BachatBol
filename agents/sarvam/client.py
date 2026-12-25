"""Unified Sarvam API client for BachatBol.

Bulbul TTS (bulbul:v4-flash) is implemented first. Methods for Saaras STT,
Mayura Translate, Sarvam 105B, Prism, and Document AI are scaffolded with
confirmed model names and limits so later tasks can plug in cleanly.

No real calls are made unless SARVAM_API_KEY is set and a positive daily
spending cap (in integer paise) is configured.
"""
from __future__ import annotations

import base64
from dataclasses import dataclass, field
import os
import time
from typing import Any, Callable, Optional

import httpx

from .models import (
    MODELS,
    STT_REST_MAX_BYTES,
    STT_REST_MAX_SECONDS,
    TTS_REST_MAX_CHARS,
    ContractAudioError,
    InvalidInputError,
    MissingApiKeyError,
    QuotaExhaustedError,
    RateLimitedError,
    SarvamError,
    SarvamTimeoutError,
    ServiceUnavailableError,
    normalize_language_code,
)
from .spend_cap import InMemorySpendCapStore, SpendCapStore

DEFAULT_BASE_URL = "https://api.sarvam.ai"
DEFAULT_TTS_MODEL = MODELS["tts"]
DEFAULT_TTS_SPEAKER = "shubh_enhi_ads"
DEFAULT_TTS_ESTIMATED_COST_PAISE = 10  # conservative pre-call reservation


@dataclass(frozen=True)
class SarvamConfig:
    api_key: Optional[str] = field(default=None, repr=False)
    base_url: str = DEFAULT_BASE_URL
    timeout_s: float = 15.0
    max_retries: int = 2
    backoff_base_s: float = 0.25
    tts_model: str = DEFAULT_TTS_MODEL
    tts_speaker: str = DEFAULT_TTS_SPEAKER
    tts_estimated_cost_paise: int = DEFAULT_TTS_ESTIMATED_COST_PAISE

    @classmethod
    def from_env(cls) -> SarvamConfig:
        raw_cap = os.getenv("SARVAM_DAILY_CAP_PAISE", "0")
        _ = raw_cap  # read by InMemorySpendCapStore helper below
        return cls(
            api_key=os.getenv("SARVAM_API_KEY") or None,
            base_url=os.getenv("SARVAM_BASE_URL", DEFAULT_BASE_URL).rstrip("/"),
            timeout_s=float(os.getenv("SARVAM_TIMEOUT_S", "15")),
            max_retries=int(os.getenv("SARVAM_MAX_RETRIES", "2")),
            tts_model=os.getenv("SARVAM_TTS_MODEL", DEFAULT_TTS_MODEL),
            tts_speaker=os.getenv("SARVAM_TTS_SPEAKER", DEFAULT_TTS_SPEAKER),
        )


def _parse_retry_after(header_value: Optional[str]) -> Optional[int]:
    if not header_value:
        return None
    try:
        seconds = int(float(header_value.strip()))
    except ValueError:
        return None
    return max(0, seconds)


def _extract_error_message(response: httpx.Response, fallback: str) -> str:
    try:
        data = response.json()
    except ValueError:
        return fallback
    if isinstance(data, dict):
        err = data.get("error")
        if isinstance(err, dict) and isinstance(err.get("message"), str):
            return err["message"][:300]
        if isinstance(data.get("message"), str):
            return data["message"][:300]
    return fallback


@dataclass(frozen=True)
class SpeechResult:
    audio_bytes: bytes
    audio_base64: str
    request_id: Optional[str]
    model: str
    language_code: str


class SarvamClient:
    """Single HTTP client for all Sarvam services."""

    def __init__(
        self,
        config: Optional[SarvamConfig] = None,
        *,
        spend_cap: Optional[SpendCapStore] = None,
        transport: Optional[httpx.BaseTransport] = None,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        self.config = config or SarvamConfig.from_env()
        if spend_cap is None:
            env_cap = int(os.getenv("SARVAM_DAILY_CAP_PAISE", "0"))
            spend_cap = InMemorySpendCapStore(daily_cap_paise=env_cap)
        self.spend_cap = spend_cap
        self._sleep = sleep_fn
        self._http = httpx.Client(
            base_url=self.config.base_url.rstrip("/"),
            timeout=self.config.timeout_s,
            transport=transport,
        )

    def close(self) -> None:
        self._http.close()

    def __enter__(self) -> SarvamClient:
        return self

    def __exit__(self, *args: object) -> None:
        self.close()

    def _require_api_key(self) -> str:
        key = self.config.api_key
        if not key:
            raise MissingApiKeyError("SARVAM_API_KEY is not set in environment")
        return key

    def _request_json(
        self,
        method: str,
        path: str,
        *,
        json_body: dict[str, Any],
        purpose: str,
        estimated_cost_paise: int,
    ) -> dict[str, Any]:
        api_key = self._require_api_key()
        # Reserve BEFORE any outbound HTTP request leaves this process.
        reservation = self.spend_cap.reserve(estimated_cost_paise, purpose=purpose)
        headers = {
            "api-subscription-key": api_key,
            "Content-Type": "application/json",
        }
        last_error: Optional[SarvamError] = None
        charged = False

        try:
            for attempt in range(self.config.max_retries + 1):
                try:
                    response = self._http.request(
                        method,
                        path,
                        headers=headers,
                        json=json_body,
                    )
                except httpx.TimeoutException as exc:
                    last_error = SarvamTimeoutError(f"Sarvam request timed out: {type(exc).__name__}")
                except httpx.HTTPError as exc:
                    last_error = ServiceUnavailableError(
                        f"Sarvam transport error: {type(exc).__name__}",
                        status_code=None,
                    )
                else:
                    req_id = response.headers.get("x-request-id")
                    if 200 <= response.status_code < 300:
                        try:
                            data = response.json()
                        except ValueError as exc:
                            raise SarvamError(
                                "Sarvam returned invalid JSON",
                                status_code=response.status_code,
                                retryable=False,
                                request_id=req_id,
                            ) from exc
                        if not isinstance(data, dict):
                            raise SarvamError(
                                "Sarvam returned unexpected JSON payload",
                                status_code=response.status_code,
                                retryable=False,
                                request_id=req_id,
                            )
                        charged = True
                        return data

                    if response.status_code == 402:
                        raise QuotaExhaustedError(
                            _extract_error_message(response, "Sarvam quota exhausted (402)"),
                            request_id=req_id,
                        )
                    if response.status_code == 429:
                        retry_after = _parse_retry_after(response.headers.get("retry-after"))
                        last_error = RateLimitedError(
                            _extract_error_message(response, "Sarvam rate limit exceeded (429)"),
                            retry_after_s=retry_after,
                            request_id=req_id,
                        )
                    elif response.status_code in (502, 503, 504):
                        retry_after = _parse_retry_after(response.headers.get("retry-after"))
                        last_error = ServiceUnavailableError(
                            _extract_error_message(response, f"Sarvam unavailable ({response.status_code})"),
                            status_code=response.status_code,
                            retry_after_s=retry_after,
                            request_id=req_id,
                        )
                    else:
                        raise SarvamError(
                            _extract_error_message(response, f"Sarvam error ({response.status_code})"),
                            status_code=response.status_code,
                            retryable=False,
                            request_id=req_id,
                        )

                if attempt < self.config.max_retries:
                    delay = (
                        float(last_error.retry_after_s)
                        if last_error.retry_after_s is not None
                        else self.config.backoff_base_s * (2**attempt)
                    )
                    self._sleep(delay)

            assert last_error is not None
            raise last_error
        finally:
            if not charged:
                self.spend_cap.release(reservation)

    def synthesize_speech(
        self,
        text: str,
        language_code: str,
        *,
        speaker: Optional[str] = None,
        pace: float = 1.0,
        speech_sample_rate: int = 24000,
        estimated_cost_paise: Optional[int] = None,
    ) -> SpeechResult:
        """Convert text to speech via Bulbul (`bulbul:v4-flash` REST endpoint)."""
        cleaned = (text or "").strip()
        if not cleaned:
            raise InvalidInputError("TTS text cannot be empty")
        if len(cleaned) > TTS_REST_MAX_CHARS:
            raise InvalidInputError(
                f"TTS text length {len(cleaned)} exceeds REST limit of {TTS_REST_MAX_CHARS} characters"
            )
        if not (0.5 <= pace <= 2.0):
            raise InvalidInputError("TTS pace must be between 0.5 and 2.0")

        norm_lang = normalize_language_code(language_code, service="tts")
        cost = (
            self.config.tts_estimated_cost_paise
            if estimated_cost_paise is None
            else estimated_cost_paise
        )
        body = {
            "text": cleaned,
            "language_code": norm_lang,
            "model": self.config.tts_model,
            "speaker": speaker or self.config.tts_speaker,
            "pace": pace,
            "speech_sample_rate": speech_sample_rate,
        }
        data = self._request_json(
            "POST",
            "/text-to-speech",
            json_body=body,
            purpose="bulbul_tts",
            estimated_cost_paise=cost,
        )
        audios = data.get("audios")
        if not isinstance(audios, list) or not audios or not isinstance(audios[0], str):
            raise SarvamError("Bulbul response missing base64 audio chunk")
        audio_b64 = "".join(chunk for chunk in audios if isinstance(chunk, str))
        try:
            audio_bytes = base64.b64decode(audio_b64, validate=True)
        except Exception as exc:
            raise SarvamError("Bulbul returned invalid base64 audio") from exc
        req_id = data.get("request_id") if isinstance(data.get("request_id"), str) else None
        return SpeechResult(
            audio_bytes=audio_bytes,
            audio_base64=audio_b64,
            request_id=req_id,
            model=self.config.tts_model,
            language_code=norm_lang,
        )

    def synthesize_speech_safe(
        self,
        text: str,
        language_code: str,
        *,
        speaker: Optional[str] = None,
    ) -> tuple[Optional[SpeechResult], Optional[ContractAudioError]]:
        """Never raises for Sarvam/cap errors; returns `(result, audio_error)`."""
        try:
            return self.synthesize_speech(text, language_code, speaker=speaker), None
        except SarvamError as exc:
            return None, exc.audio_error

    # ---- Scaffolds for upcoming Sarvam integrations (Phase 2/3) ----

    def transcribe_audio(
        self,
        audio_bytes: bytes,
        *,
        language_code: Optional[str] = None,
        duration_ms: Optional[int] = None,
        mode: str = "transcribe",
    ) -> dict[str, Any]:
        """Saaras (`saaras:v4`) REST STT scaffold. Enforces 30s and 10MB limits."""
        if len(audio_bytes) > STT_REST_MAX_BYTES:
            raise InvalidInputError(f"Audio size exceeds REST limit of {STT_REST_MAX_BYTES} bytes")
        if duration_ms is not None and duration_ms > STT_REST_MAX_SECONDS * 1000:
            raise InvalidInputError(f"Audio duration exceeds REST limit of {STT_REST_MAX_SECONDS} seconds")
        _ = (language_code, mode, normalize_language_code(language_code or "en-IN", service="stt"))
        raise NotImplementedError("Saaras STT endpoint will be wired in the voice task")

    def translate_text(
        self,
        text: str,
        source_language_code: str,
        target_language_code: str,
    ) -> str:
        """Mayura (`mayura:v1`) translation scaffold."""
        _ = (
            text,
            normalize_language_code(source_language_code, service="translate"),
            normalize_language_code(target_language_code, service="translate"),
        )
        raise NotImplementedError("Mayura translation endpoint will be wired after thin path")

    def chat_completion(
        self,
        messages: list[dict[str, Any]],
        *,
        tools: Optional[list[dict[str, Any]]] = None,
        max_tokens: int = 512,
    ) -> dict[str, Any]:
        """Sarvam 105B (`sarvam-105b`) chat/tool-calling scaffold."""
        _ = (messages, tools, max_tokens)
        raise NotImplementedError("Sarvam 105B chat endpoint will be wired with coach task")

    def decide(self, text: str, options: list[str]) -> dict[str, float]:
        """Sarvam Prism (`sarvam-prism`) decision model scaffold."""
        _ = (text, options)
        raise NotImplementedError("Sarvam Prism endpoint will be wired after thin path")

    def parse_document(self, file_bytes: bytes, mime_type: str) -> str:
        """Document AI (`sarvam-vision-v1`) job scaffold."""
        _ = (file_bytes, mime_type)
        raise NotImplementedError("Document AI job endpoint will be wired with receipts task")
