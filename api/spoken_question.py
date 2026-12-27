"""POST /agents/heard: one spoken clip becomes the text of a question for the coach.

The text goes back to the person who spoke, who checks it and sends it with POST /agents/ask.
The audio and the text are never stored or logged.
"""
from __future__ import annotations

from dataclasses import replace
import os
from typing import Optional

from fastapi import APIRouter, File, Request, Response, UploadFile
import httpx
from starlette.concurrency import run_in_threadpool

from agents.sarvam import SarvamClient, SarvamConfig, SarvamError
from contracts import models as m

from .db import Settings
from .errors import ApiError
from .setup_voice import Key, Session, read_clip
from .voice import VOICE_MAX_BYTES
from .voice_provider import DEFAULT_TIMEOUT_S, EXTENSIONS, VoiceBudget, _api_error, voice_cap_paise

spoken_question_router = APIRouter()


def sarvam_question(settings: Settings, *, transport: Optional[httpx.BaseTransport] = None):
    """Build the reader used by POST /agents/heard. Tests pass a fake transport."""

    def read(audio: bytes, mime_type: str, seconds: float, cap_paise: int, network: str) -> m.HeardQuestion:
        config = replace(
            SarvamConfig.from_env(),
            timeout_s=float(os.getenv("SARVAM_STT_TIMEOUT_S", str(DEFAULT_TIMEOUT_S))),
            max_retries=0,
        )
        budget = VoiceBudget(settings, cap_paise, network=network)
        try:
            with SarvamClient(config, spend_cap=budget, transport=transport) as client:
                heard = client.transcribe_audio(
                    audio,
                    filename=f"question.{EXTENSIONS.get(mime_type, 'webm')}",
                    content_type=mime_type,
                    duration_ms=max(1, round(seconds * 1000)),
                )
        except SarvamError as exc:
            # "from None": the original error must not reach a log through the traceback.
            raise _api_error(exc) from None
        text = " ".join(heard.transcript.split())
        if not text or len(text) > 500:
            raise ApiError(422, "VALIDATION", "No clear question was heard. Try again or type it.")
        return m.HeardQuestion(question=text)

    read.ready = lambda: bool(os.getenv("SARVAM_API_KEY"))
    return read


def _read(request: Request, t, key, audio: bytes, content_type: str) -> m.HeardQuestion:
    state = request.app.state
    reader = getattr(state, "question_reader", None) or sarvam_question(state.settings)
    return read_clip(
        request, t, key, audio, content_type, tag=b"question", reader=reader, share_paise=voice_cap_paise(),
        off="Voice is unavailable right now. Please type your question.",
    )


@spoken_question_router.post("/agents/heard", response_model=m.HeardQuestion)
async def heard_question(request: Request, response: Response, t: Session, key: Key, file: UploadFile = File(...)):
    """Accept one clip of at most 30 seconds. The app stops recording at 29."""
    response.headers["Cache-Control"] = "no-store"
    audio = await file.read(VOICE_MAX_BYTES + 1)
    return await run_in_threadpool(_read, request, t, key, audio, file.content_type or "")
