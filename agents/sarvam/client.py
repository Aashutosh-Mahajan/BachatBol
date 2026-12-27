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
import math
import os
import time
from typing import Any, Callable, Optional

import httpx

from .models import (
    MODELS,
    STT_ALLOWED_MIME_TYPES,
    STT_ALLOWED_MODES,
    STT_REST_MAX_BYTES,
    STT_REST_MAX_SECONDS,
    TRANSLATE_MAX_CHARS,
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
# Sarvam pricing (docs.sarvam.ai/api/getting-started/pricing.md, 25 Dec 2026):
# Bulbul v4 Flash is Rs 2.00 per 1,000 characters = 200 paise per 1,000 chars.
DEFAULT_TTS_PRICE_PAISE_PER_1K_CHARS = 200
# Instant voice cloning (Content Studio) is Rs 2.00 per 1,000 characters, at most 1,000 per request.
VOICE_CLONE_PRICE_PAISE_PER_1K_CHARS = 200
VOICE_CLONE_MAX_CHARS = 1000
# Mayura v1 is Rs 2.00 per 1,000 characters = 200 paise per 1,000 chars.
DEFAULT_TRANSLATE_PRICE_PAISE_PER_1K_CHARS = 200
# Conservative pre-call reservations for low-cost token/decision endpoints.
# Sarvam 105B PAYG: Rs 10 input / Rs 25 output per 1M tokens
# = 1,000 paise input / 2,500 paise output per 1M tokens.
DEFAULT_LLM_INPUT_PAISE_PER_1M = 1000
DEFAULT_LLM_OUTPUT_PAISE_PER_1M = 2500
# Token Factory backup planner (GET /v2/models, 25 Dec 2026):
# deepseekv4.1-flash-1214 is ga, supports tools & reasoning_effort="none".
# PAYG: Rs 14.00 input / Rs 55.00 output per 1M tokens (excl. GST).
DEFAULT_BACKUP_PLANNER_MODEL = "deepseekv4.1-flash-1214"
DEFAULT_BACKUP_LLM_INPUT_PAISE_PER_1M = 1400
DEFAULT_BACKUP_LLM_OUTPUT_PAISE_PER_1M = 5500
DEFAULT_LLM_ESTIMATED_COST_PAISE = 2
DEFAULT_PRISM_ESTIMATED_COST_PAISE = 1
# Saaras v4 PAYG is ~Rs 0.49/min (~Rs 30/hr); reserve conservatively at 50 paise/min.
DEFAULT_STT_PRICE_PAISE_PER_MINUTE = 50
DEFAULT_STT_MODEL = MODELS["stt"]
DEFAULT_MAX_RETRY_WAIT_S = 2.0


def estimate_llm_cost_paise(
    input_tokens: int,
    output_tokens: int,
    *,
    input_paise_per_1m: int = DEFAULT_LLM_INPUT_PAISE_PER_1M,
    output_paise_per_1m: int = DEFAULT_LLM_OUTPUT_PAISE_PER_1M,
) -> int:
    """Return ceil((input_tokens * in_rate + output_tokens * out_rate) / 1_000_000) paise."""
    if input_tokens <= 0 and output_tokens <= 0:
        return 0
    in_t = max(0, input_tokens)
    out_t = max(0, output_tokens)
    return max(1, math.ceil((in_t * input_paise_per_1m + out_t * output_paise_per_1m) / 1_000_000))


def _estimate_prompt_tokens(messages: list[dict[str, Any]], tools: Optional[list[dict[str, Any]]]) -> int:
    """Conservative upper-bound token count (~2 chars/token handles Indic scripts safely)."""
    import json as _json
    raw = _json.dumps({"messages": messages, "tools": tools or []}, ensure_ascii=False)
    return max(1, math.ceil(len(raw) / 2))


def estimate_tts_cost_paise(char_count: int, price_paise_per_1k_chars: int = DEFAULT_TTS_PRICE_PAISE_PER_1K_CHARS) -> int:
    """Return ceil(char_count * price_paise_per_1k_chars / 1000) in integer paise."""
    if char_count <= 0:
        return 0
    return math.ceil((char_count * price_paise_per_1k_chars) / 1000)


def estimate_translate_cost_paise(
    char_count: int,
    price_paise_per_1k_chars: int = DEFAULT_TRANSLATE_PRICE_PAISE_PER_1K_CHARS,
) -> int:
    """Return ceil(char_count * price_paise_per_1k_chars / 1000) in integer paise."""
    if char_count <= 0:
        return 0
    return math.ceil((char_count * price_paise_per_1k_chars) / 1000)


def estimate_stt_cost_paise(
    duration_ms: Optional[int],
    price_paise_per_minute: int = DEFAULT_STT_PRICE_PAISE_PER_MINUTE,
) -> int:
    """Return conservative STT cost in integer paise.

    When duration is unknown, reserves the full 30-second REST maximum so the
    daily cap cannot be bypassed by omitting duration metadata.
    """
    ms = STT_REST_MAX_SECONDS * 1000 if duration_ms is None else duration_ms
    if ms <= 0:
        return 0
    return math.ceil((ms * price_paise_per_minute) / 60_000)


@dataclass(frozen=True)
class SarvamConfig:
    api_key: Optional[str] = field(default=None, repr=False)
    base_url: str = DEFAULT_BASE_URL
    timeout_s: float = 6.0
    max_retries: int = 1
    backoff_base_s: float = 0.25
    max_retry_wait_s: float = DEFAULT_MAX_RETRY_WAIT_S
    tts_model: str = DEFAULT_TTS_MODEL
    tts_speaker: str = DEFAULT_TTS_SPEAKER
    tts_price_paise_per_1k_chars: int = DEFAULT_TTS_PRICE_PAISE_PER_1K_CHARS
    translate_model: str = MODELS["translate"]
    translate_price_paise_per_1k_chars: int = DEFAULT_TRANSLATE_PRICE_PAISE_PER_1K_CHARS
    llm_model: str = MODELS["llm"]
    llm_estimated_cost_paise: int = DEFAULT_LLM_ESTIMATED_COST_PAISE
    backup_llm_model: str = DEFAULT_BACKUP_PLANNER_MODEL
    backup_llm_input_paise_per_1m: int = DEFAULT_BACKUP_LLM_INPUT_PAISE_PER_1M
    backup_llm_output_paise_per_1m: int = DEFAULT_BACKUP_LLM_OUTPUT_PAISE_PER_1M
    prism_model: str = MODELS["prism"]
    prism_estimated_cost_paise: int = DEFAULT_PRISM_ESTIMATED_COST_PAISE
    stt_model: str = DEFAULT_STT_MODEL
    stt_price_paise_per_minute: int = DEFAULT_STT_PRICE_PAISE_PER_MINUTE

    @classmethod
    def from_env(cls) -> SarvamConfig:
        return cls(
            api_key=os.getenv("SARVAM_API_KEY") or None,
            base_url=os.getenv("SARVAM_BASE_URL", DEFAULT_BASE_URL).rstrip("/"),
            timeout_s=float(os.getenv("SARVAM_TIMEOUT_S", "6")),
            max_retries=int(os.getenv("SARVAM_MAX_RETRIES", "1")),
            max_retry_wait_s=float(os.getenv("SARVAM_MAX_RETRY_WAIT_S", str(DEFAULT_MAX_RETRY_WAIT_S))),
            tts_model=os.getenv("SARVAM_TTS_MODEL", DEFAULT_TTS_MODEL),
            tts_speaker=os.getenv("SARVAM_TTS_SPEAKER", DEFAULT_TTS_SPEAKER),
            tts_price_paise_per_1k_chars=int(
                os.getenv("SARVAM_TTS_PRICE_PAISE_PER_1K_CHARS", str(DEFAULT_TTS_PRICE_PAISE_PER_1K_CHARS))
            ),
            stt_model=os.getenv("SARVAM_STT_MODEL", DEFAULT_STT_MODEL),
            stt_price_paise_per_minute=int(
                os.getenv("SARVAM_STT_PRICE_PAISE_PER_MINUTE", str(DEFAULT_STT_PRICE_PAISE_PER_MINUTE))
            ),
        )


def _parse_retry_after(header_value: Optional[str]) -> Optional[int]:
    if not header_value:
        return None
    try:
        seconds = int(float(header_value.strip()))
    except (ValueError, OverflowError):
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


@dataclass(frozen=True)
class TranscriptResult:
    transcript: str
    language_code: Optional[str]
    language_probability: Optional[float]
    request_id: Optional[str]
    model: str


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
        purpose: str,
        estimated_cost_paise: int,
        json_body: Optional[dict[str, Any]] = None,
        actual_cost_fn: Optional[Callable[[dict[str, Any]], Optional[int]]] = None,
        max_retries: Optional[int] = None,
        timeout_s: Optional[float] = None,
        deadline_monotonic: Optional[float] = None,
        data: Optional[dict[str, str]] = None,
        files: Optional[dict[str, Any]] = None,
    ) -> dict[str, Any]:
        api_key = self._require_api_key()
        headers: dict[str, str] = {"api-subscription-key": api_key}
        if json_body is not None:
            headers["Content-Type"] = "application/json"
        last_error: Optional[SarvamError] = None
        effective_retries = self.config.max_retries if max_retries is None else max(0, max_retries)

        for attempt in range(effective_retries + 1):
            req_kwargs: dict[str, Any] = {}
            req_timeout = timeout_s
            if deadline_monotonic is not None:
                rem = deadline_monotonic - time.monotonic()
                if rem <= 0:
                    raise last_error or SarvamTimeoutError("Sarvam request deadline exceeded")
                req_timeout = rem if req_timeout is None else min(req_timeout, rem)
            if req_timeout is not None:
                req_kwargs["timeout"] = req_timeout

            # Reserve BEFORE each outbound HTTP attempt leaves this process.
            reservation = self.spend_cap.reserve(estimated_cost_paise, purpose=purpose)
            try:
                response = self._http.request(
                    method,
                    path,
                    headers=headers,
                    json=json_body,
                    **req_kwargs,
                    data=data,
                    files=files,
                )
            except httpx.TimeoutException as exc:
                # Uncertain outcome: Sarvam may have completed and billed the call.
                # Settle at the full estimate and do not retry a timeout.
                self.spend_cap.settle(reservation, estimated_cost_paise)
                raise SarvamTimeoutError(
                    f"Sarvam request timed out: {type(exc).__name__}"
                ) from exc
            except httpx.HTTPError as exc:
                # Broken connection / transport failure: outcome is uncertain, keep charge.
                self.spend_cap.settle(reservation, estimated_cost_paise)
                raise ServiceUnavailableError(
                    f"Sarvam transport error: {type(exc).__name__}",
                    status_code=None,
                ) from exc

            req_id = response.headers.get("x-request-id")
            if 200 <= response.status_code < 300:
                try:
                    data = response.json()
                except ValueError as exc:
                    # Server responded 2xx, so keep the charge.
                    self.spend_cap.settle(reservation, estimated_cost_paise)
                    raise SarvamError(
                        "Sarvam returned invalid JSON",
                        status_code=response.status_code,
                        retryable=False,
                        request_id=req_id,
                    ) from exc
                if not isinstance(data, dict):
                    self.spend_cap.settle(reservation, estimated_cost_paise)
                    raise SarvamError(
                        "Sarvam returned unexpected JSON payload",
                        status_code=response.status_code,
                        retryable=False,
                        request_id=req_id,
                    )
                settled_cost = estimated_cost_paise
                if actual_cost_fn is not None:
                    computed = actual_cost_fn(data)
                    if computed is not None:
                        settled_cost = computed
                self.spend_cap.settle(reservation, settled_cost)
                return data

            # Explicit non-2xx HTTP error: safe to release this attempt's reservation.
            self.spend_cap.release(reservation)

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
                if retry_after is not None and retry_after > self.config.max_retry_wait_s:
                    raise last_error
            elif response.status_code in (502, 503, 504):
                retry_after = _parse_retry_after(response.headers.get("retry-after"))
                last_error = ServiceUnavailableError(
                    _extract_error_message(response, f"Sarvam unavailable ({response.status_code})"),
                    status_code=response.status_code,
                    retry_after_s=retry_after,
                    request_id=req_id,
                )
                if retry_after is not None and retry_after > self.config.max_retry_wait_s:
                    raise last_error
            else:
                # 4xx (other than 402/429) and 500 are not retried.
                raise SarvamError(
                    _extract_error_message(response, f"Sarvam error ({response.status_code})"),
                    status_code=response.status_code,
                    retryable=False,
                    request_id=req_id,
                )

            if attempt < effective_retries:
                delay = (
                    float(last_error.retry_after_s)
                    if last_error.retry_after_s is not None
                    else self.config.backoff_base_s * (2**attempt)
                )
                if delay > self.config.max_retry_wait_s:
                    raise last_error
                if deadline_monotonic is not None and time.monotonic() + delay >= deadline_monotonic:
                    raise last_error
                self._sleep(delay)

        assert last_error is not None
        raise last_error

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
            estimate_tts_cost_paise(len(cleaned), self.config.tts_price_paise_per_1k_chars)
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

    def speak_in_voice(self, text: str, language_code: str, voice_wav: bytes) -> SpeechResult:
        """Say `text` in the voice of a 5 to 15 second WAV clip (Content Studio instant voice cloning).

        The clip goes along with this one request (`ref_audio`), so no voice is saved at Sarvam.
        https://docs.sarvam.ai/api-reference/voice-cloning/clone
        """
        cleaned = (text or "").strip()
        if not cleaned or len(cleaned) > VOICE_CLONE_MAX_CHARS:
            raise InvalidInputError(f"Text must be 1 to {VOICE_CLONE_MAX_CHARS} characters")
        if not voice_wav:
            raise InvalidInputError("Voice clip cannot be empty")
        language = normalize_language_code(language_code, service="tts")
        data = self._request_json(
            "POST",
            "/voices/clone",
            purpose="content_studio_clone",
            estimated_cost_paise=estimate_tts_cost_paise(len(cleaned), VOICE_CLONE_PRICE_PAISE_PER_1K_CHARS),
            data={"text": cleaned, "language_code": language, "output_audio_codec": "wav"},
            files={"ref_audio": ("voice.wav", voice_wav, "audio/wav")},
        )
        audio_b64 = data.get("audio_b64") or data.get("audio")
        if not isinstance(audio_b64, str) or not audio_b64:
            raise SarvamError("Voice cloning response has no audio")
        try:
            audio_bytes = base64.b64decode(audio_b64, validate=True)
        except ValueError as exc:
            raise SarvamError("Voice cloning returned invalid base64 audio") from exc
        request_id = data.get("request_id")
        return SpeechResult(
            audio_bytes=audio_bytes,
            audio_base64=audio_b64,
            request_id=request_id if isinstance(request_id, str) else None,
            model="instant-voice-cloning",
            language_code=language,
        )

    # ---- Scaffolds for upcoming Sarvam integrations (Phase 2/3) ----

    def transcribe_audio(
        self,
        audio_bytes: bytes,
        *,
        filename: str = "audio.webm",
        content_type: str = "audio/webm",
        language_code: Optional[str] = None,
        duration_ms: Optional[int] = None,
        mode: str = "transcribe",
        estimated_cost_paise: Optional[int] = None,
    ) -> TranscriptResult:
        """Transcribe short audio (<=30s, <=10MB) via Saaras (`saaras:v4`)."""
        if not audio_bytes:
            raise InvalidInputError("Audio payload cannot be empty")
        if len(audio_bytes) > STT_REST_MAX_BYTES:
            raise InvalidInputError(f"Audio size exceeds REST limit of {STT_REST_MAX_BYTES} bytes")
        if duration_ms is not None and (duration_ms <= 0 or duration_ms > STT_REST_MAX_SECONDS * 1000):
            raise InvalidInputError(
                f"Audio duration must be between 1 and {STT_REST_MAX_SECONDS * 1000} ms"
            )
        base_mime = content_type.split(";", 1)[0].strip().lower()
        if base_mime not in STT_ALLOWED_MIME_TYPES:
            raise InvalidInputError(f"Unsupported audio MIME type: {base_mime}")
        if mode not in STT_ALLOWED_MODES:
            raise InvalidInputError(f"Unsupported STT mode: {mode}")

        form_data: dict[str, str] = {
            "model": self.config.stt_model,
            "mode": mode,
        }
        if language_code:
            form_data["language_code"] = normalize_language_code(language_code, service="stt")

        cost = (
            estimate_stt_cost_paise(duration_ms, self.config.stt_price_paise_per_minute)
            if estimated_cost_paise is None
            else estimated_cost_paise
        )
        payload = self._request_json(
            "POST",
            "/speech-to-text",
            purpose="saaras_stt",
            estimated_cost_paise=cost,
            data=form_data,
            files={"file": (filename, audio_bytes, base_mime)},
        )
        transcript = payload.get("transcript")
        if not isinstance(transcript, str):
            raise SarvamError("Saaras response missing transcript string")
        raw_prob = payload.get("language_probability")
        prob = float(raw_prob) if isinstance(raw_prob, (int, float)) and not isinstance(raw_prob, bool) else None
        out_lang = payload.get("language_code") if isinstance(payload.get("language_code"), str) else None
        req_id = payload.get("request_id") if isinstance(payload.get("request_id"), str) else None
        return TranscriptResult(
            transcript=transcript,
            language_code=out_lang,
            language_probability=prob,
            request_id=req_id,
            model=self.config.stt_model,
        )

    def translate_text(
        self,
        text: str,
        source_language_code: str,
        target_language_code: str,
        *,
        mode: str = "formal",  # the colloquial modes keep many English words
        estimated_cost_paise: Optional[int] = None,
    ) -> str:
        """Translate text via Mayura (`mayura:v1`, POST /translate, max 1,000 chars)."""
        cleaned = (text or "").strip()
        if not cleaned:
            raise InvalidInputError("Translate text cannot be empty")
        if len(cleaned) > TRANSLATE_MAX_CHARS:
            raise InvalidInputError(
                f"Translate text length {len(cleaned)} exceeds limit of {TRANSLATE_MAX_CHARS} characters"
            )
        src = (
            "auto"
            if source_language_code == "auto"
            else normalize_language_code(source_language_code, service="translate")
        )
        tgt = normalize_language_code(target_language_code, service="translate")
        cost = (
            estimate_translate_cost_paise(len(cleaned), self.config.translate_price_paise_per_1k_chars)
            if estimated_cost_paise is None
            else estimated_cost_paise
        )
        data = self._request_json(
            "POST",
            "/translate",
            json_body={
                "input": cleaned,
                "source_language_code": src,
                "target_language_code": tgt,
                "model": self.config.translate_model,
                "mode": mode,
            },
            purpose="mayura_translate",
            estimated_cost_paise=cost,
        )
        translated = data.get("translated_text")
        if not isinstance(translated, str):
            raise SarvamError("Mayura response missing translated_text")
        return translated

    def chat_completion(
        self,
        messages: list[dict[str, Any]],
        *,
        tools: Optional[list[dict[str, Any]]] = None,
        max_tokens: int = 1024,
        reasoning_effort: str = "low",
        estimated_cost_paise: Optional[int] = None,
        model: Optional[str] = None,
        input_paise_per_1m: Optional[int] = None,
        output_paise_per_1m: Optional[int] = None,
        purpose: Optional[str] = None,
        max_retries: Optional[int] = None,
        timeout_s: Optional[float] = None,
        deadline_monotonic: Optional[float] = None,
    ) -> dict[str, Any]:
        """Call Sarvam chat completions (`POST /v2/chat/completions`) with optional tools."""
        if not messages:
            raise InvalidInputError("messages cannot be empty")
        chosen_model = model or self.config.llm_model
        in_rate = input_paise_per_1m if input_paise_per_1m is not None else DEFAULT_LLM_INPUT_PAISE_PER_1M
        out_rate = output_paise_per_1m if output_paise_per_1m is not None else DEFAULT_LLM_OUTPUT_PAISE_PER_1M
        body: dict[str, Any] = {
            "model": chosen_model,
            "messages": messages,
            "max_tokens": max_tokens,
            "reasoning_effort": reasoning_effort,
        }
        if tools:
            body["tools"] = tools
        cost = (
            estimate_llm_cost_paise(
                _estimate_prompt_tokens(messages, tools),
                max_tokens,
                input_paise_per_1m=in_rate,
                output_paise_per_1m=out_rate,
            )
            if estimated_cost_paise is None
            else estimated_cost_paise
        )

        def _usage_cost(payload: dict[str, Any]) -> Optional[int]:
            usage = payload.get("usage")
            if not isinstance(usage, dict):
                return None
            p_tok = usage.get("prompt_tokens")
            c_tok = usage.get("completion_tokens")
            if isinstance(p_tok, int) and isinstance(c_tok, int) and not isinstance(p_tok, bool) and not isinstance(c_tok, bool):
                return estimate_llm_cost_paise(
                    p_tok,
                    c_tok,
                    input_paise_per_1m=in_rate,
                    output_paise_per_1m=out_rate,
                )
            return None

        return self._request_json(
            "POST",
            "/v2/chat/completions",
            json_body=body,
            purpose=purpose or ("sarvam_105b" if chosen_model == self.config.llm_model else chosen_model),
            estimated_cost_paise=cost,
            actual_cost_fn=_usage_cost,
            max_retries=max_retries,
            timeout_s=timeout_s,
            deadline_monotonic=deadline_monotonic,
        )

    def decide_systemone(
        self,
        state: str | dict[str, Any],
        questions: dict[str, dict[str, Any]],
        *,
        estimated_cost_paise: Optional[int] = None,
    ) -> dict[str, Any]:
        """Call Sarvam Prism (`sarvam-prism`, POST /v2/systemone)."""
        if not questions:
            raise InvalidInputError("questions cannot be empty")
        body: dict[str, Any] = {
            "model": self.config.prism_model,
            "state": state,
            "questions": questions,
        }
        cost = (
            self.config.prism_estimated_cost_paise
            if estimated_cost_paise is None
            else estimated_cost_paise
        )
        return self._request_json(
            "POST",
            "/v2/systemone",
            json_body=body,
            purpose="sarvam_prism",
            estimated_cost_paise=cost,
        )

    def embed(self, texts: list[str]) -> list[list[float]]:
        """Unit vectors from EmbeddingGemma 2 (POST /v2/embeddings), in the order of the texts."""
        if not texts or any(not t.strip() for t in texts):
            raise InvalidInputError("texts cannot be empty")
        raw = self._request_json(
            "POST",
            "/v2/embeddings",
            json_body={"model": MODELS["embeddings"], "input": texts},
            purpose="embeddinggemma_2",
            estimated_cost_paise=1,  # Rs 2 per 1M input tokens; 1 paisa pays for 5,000
        )
        rows = raw.get("data")
        try:
            vectors = [row["embedding"] for row in sorted(rows, key=lambda r: r["index"])]
            size = len(vectors[0])
            if len(vectors) != len(texts) or not size:
                raise ValueError
            if any(len(v) != size or not all(type(x) in (int, float) for x in v) for v in vectors):
                raise ValueError
        except (TypeError, KeyError, ValueError, IndexError) as exc:
            raise SarvamError("Sarvam returned unusable embeddings", retryable=False) from exc
        return vectors

    def decide(
        self,
        text: str,
        options: list[str],
        *,
        instructions: str = "Choose the best matching intent.",
    ) -> dict[str, float]:
        """Convenience wrapper returning calibrated choice probabilities from Prism."""
        if len(options) < 2:
            raise InvalidInputError("Prism choice requires at least 2 options")
        criteria = {opt: opt.replace("_", " ") for opt in options}
        raw = self.decide_systemone(
            text,
            {
                "intent": {
                    "type": "choice",
                    "instructions": instructions,
                    "criteria": criteria,
                }
            },
        )
        answers = raw.get("answers") if isinstance(raw.get("answers"), dict) else raw
        intent_block = answers.get("intent") if isinstance(answers, dict) else None
        probs = intent_block.get("probabilities") if isinstance(intent_block, dict) else None
        if not isinstance(probs, dict):
            return {}
        out: dict[str, float] = {}
        for opt in options:
            val = probs.get(opt)
            if isinstance(val, (int, float)) and not isinstance(val, bool):
                out[opt] = float(val)
        return out

    def parse_document(self, file_bytes: bytes, mime_type: str) -> str:
        """Document AI (`sarvam-vision-v1`) job scaffold."""
        _ = (file_bytes, mime_type)
        raise NotImplementedError("Document AI job endpoint will be wired with receipts task")
