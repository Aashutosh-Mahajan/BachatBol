"""Voice capture routes: POST /captures/voice and GET /captures/{capture_id}.

Security & privacy invariants:
- `sarvam_voice` consent is required for EVERYONE, demos included.
- Size (<=10MB), MIME type, and duration (<=30s) are checked BEFORE any decoding.
- Optional bounded single-stream audio probe hook rejects >30s or multi-stream
  containers and never accepts URLs as input.
- Idempotent by `Idempotency-Key` (hash covers original `meta` + SHA-256 of audio
  bytes without ever storing or logging the audio).
- Per-user and per-network hourly rate limits share `quota`.
- Spend cap <= 0 returns a clear "voice unavailable" error while manual entry
  keeps working.
- Every spoken spend becomes a Review `Draft`, never an automatic transaction.
- Transcript text is treated strictly as untrusted data, never instructions.
- `GET /captures/{id}` is strictly owner-scoped (404 for another user's capture).
"""
from __future__ import annotations

from hashlib import sha256
import io
import json
import os
from typing import Annotated, Any, Callable, Optional
from uuid import UUID, uuid4
import wave

from fastapi import APIRouter, Depends, File, Form, Header, Request, UploadFile
from psycopg.types.json import Jsonb
from pydantic import ValidationError

from contracts import models as m

from .errors import ApiError
from .hosting import visitor
from .session import Tenant, current_tenant
from .speech import allow_request
from .store import Store

voice_router = APIRouter()
Session = Annotated[Tenant, Depends(current_tenant, scope="function")]
Key = Annotated[UUID, Header(alias="Idempotency-Key")]

VOICE_MAX_BYTES = 10_000_000
VOICE_MAX_MS = 30_000
VOICE_USER_LIMIT_DEFAULT = 10
VOICE_IP_LIMIT_DEFAULT = 60

ALLOWED_VOICE_MIMES: frozenset[str] = frozenset({
    "audio/webm",
    "audio/mp4",
    "audio/m4a",
    "audio/x-m4a",
    "audio/ogg",
    "audio/opus",
    "audio/wav",
    "audio/x-wav",
    "audio/mpeg",
    "audio/mp3",
    "audio/aac",
    "audio/flac",
})

# Type alias for injectable voice processor (used in tests and real Sarvam wiring):
# (audio_bytes, mime_type, meta, spend_cap_paise) -> list[dict[str, Any]]
# Each returned dict represents a spoken spend draft proposal:
# {"amount_paise": int, "direction": "debit"|"credit", "merchant": str|None,
#  "category": str, "confidence": float, "reason": str}
VoiceProcessor = Callable[[bytes, str, m.CaptureVoiceMeta, int], list[dict[str, Any]]]


def _probe_audio_duration_s(audio_bytes: bytes, base_mime: str) -> Optional[float]:
    """Server-side bounded duration check.

    Uses WAV header inspection natively (zero extra deps) and PyAV (`av`) when
    available for container formats (webm, mp4, ogg, mp3). Rejects multi-stream
    containers and audio exceeding 30 seconds even if client `meta` claims less.
    """
    if base_mime in ("audio/wav", "audio/x-wav") and audio_bytes.startswith(b"RIFF"):
        try:
            with wave.open(io.BytesIO(audio_bytes), "rb") as wf:
                rate = wf.getframerate()
                frames = wf.getnframes()
                if rate <= 0:
                    raise ApiError(422, "VALIDATION", "Invalid audio sample rate")
                return frames / float(rate)
        except wave.Error as exc:
            raise ApiError(422, "VALIDATION", "Corrupt WAV audio file") from exc

    try:
        import av  # type: ignore[import-not-found]
    except ImportError:
        return None

    try:
        with av.open(io.BytesIO(audio_bytes)) as container:
            audio_streams = [s for s in container.streams if s.type == "audio"]
            if len(audio_streams) != 1:
                raise ApiError(422, "VALIDATION", "Audio must contain exactly one audio stream")
            if container.duration is not None:
                return float(container.duration) / 1_000_000.0
            stream = audio_streams[0]
            if stream.duration is not None and stream.time_base is not None:
                return float(stream.duration * stream.time_base)
    except ApiError:
        raise
    except Exception as exc:
        raise ApiError(422, "VALIDATION", "Could not decode audio container") from exc
    return None


def _validate_audio_header(audio_bytes: bytes, mime_type: str) -> str:
    if not audio_bytes:
        raise ApiError(422, "VALIDATION", "Audio file is empty")
    if len(audio_bytes) > VOICE_MAX_BYTES:
        raise ApiError(413, "TOO_LARGE", "Audio file exceeds 10 MB limit")
    base_mime = (mime_type or "").split(";", 1)[0].strip().lower()
    if base_mime not in ALLOWED_VOICE_MIMES:
        raise ApiError(415, "VALIDATION", f"Unsupported audio type: {base_mime or 'unknown'}")
    # Reject URL/playlist inputs disguised as audio
    head = audio_bytes[:64].lstrip().lower()
    if head.startswith((b"http://", b"https://", b"file://", b"#extm3u")):
        raise ApiError(422, "VALIDATION", "Audio URLs and playlists are not allowed")
    probed_s = _probe_audio_duration_s(audio_bytes, base_mime)
    if probed_s is not None and probed_s > (VOICE_MAX_MS / 1000.0):
        raise ApiError(422, "VALIDATION", "Audio duration exceeds 30 seconds")
    return base_mime


def _has_voice_consent(t: Tenant) -> bool:
    """`sarvam_voice` consent is required for EVERYONE, demos included."""
    row = t.db.execute(
        """SELECT EXISTS(
            SELECT 1 FROM consents
            WHERE user_id=%s AND purpose='sarvam_voice' AND revoked_at IS NULL
        )""",
        (t.user_id,),
    ).fetchone()
    return bool(row and row[0])


def _request_hash(meta_raw: str, audio_bytes: bytes) -> bytes:
    h = sha256()
    h.update(b"voice\0")
    h.update(meta_raw.encode("utf-8"))
    h.update(b"\0")
    h.update(sha256(audio_bytes).digest())
    return h.digest()


def _default_voice_processor(
    audio_bytes: bytes,
    mime_type: str,
    meta: m.CaptureVoiceMeta,
    cap_paise: int,
) -> list[dict[str, Any]]:
    """Fail-closed default when no live voice processor is configured."""
    _ = (audio_bytes, mime_type, meta, cap_paise)
    raise ApiError(
        503,
        "SARVAM_UNAVAILABLE",
        "Voice processing is unavailable right now. Please use manual entry.",
    )


_VALID_DRAFT_REASONS: frozenset[str] = frozenset({
    "low_confidence", "possible_duplicate", "conflict",
    "foreign_currency", "missing_field", "untrusted_sender",
})


def _draft_result(draft_id: UUID, capture_id: UUID, proposal: dict[str, Any], meta: m.CaptureVoiceMeta) -> dict[str, Any]:
    """Serialize one spoken spend as a contract-validated Review Draft CaptureResult."""
    direction = proposal.get("direction", "debit")
    txn_type = "spend" if direction == "debit" else "refund"
    reason_raw = str(proposal.get("reason") or "low_confidence")
    draft_reason = reason_raw if reason_raw in _VALID_DRAFT_REASONS else "low_confidence"
    merchant = proposal.get("merchant")
    missing: list[str] = []
    if not merchant:
        missing.append("merchant")

    proposed_model = m.DraftProposal(
        txn_type=txn_type,  # type: ignore[arg-type]
        direction=direction,  # type: ignore[arg-type]
        amount_paise=int(proposal["amount_paise"]),
        original_amount_minor=None,
        original_currency=None,
        merchant=merchant,
        category=proposal.get("category") or "other",
        essential=bool(proposal.get("essential", False)),
        account_last4=None,
        event_time=meta.recorded_at,
    )
    draft_model = m.Draft(
        id=draft_id,
        version=1,
        proposed=proposed_model,
        missing=missing,  # type: ignore[arg-type]
        reason=draft_reason,  # type: ignore[arg-type]
        possible_duplicate_of=None,
        status="open",
    )
    result_model = m.CaptureResult(
        capture_id=capture_id,
        outcome="review",
        reason="needs_review",
        transaction=None,
        draft=draft_model,
        undo_until=None,
    )
    return result_model.model_dump(mode="json")


@voice_router.post("/captures/voice", status_code=202, response_model=m.CaptureStatus)
async def capture_voice(
    request: Request,
    t: Session,
    key: Key,
    file: UploadFile = File(...),
    meta: str = Form(...),
):
    """Accept a <=30s audio clip and return 202 CaptureStatus with Review drafts only."""
    Store(t).lock()

    # 1. Validate metadata JSON against CaptureVoiceMeta contract.
    try:
        meta_obj = m.CaptureVoiceMeta.model_validate(json.loads(meta))
    except (ValueError, ValidationError):
        raise ApiError(422, "VALIDATION", "Invalid voice capture metadata")
    if meta_obj.duration_ms > VOICE_MAX_MS:
        raise ApiError(422, "VALIDATION", "Audio duration exceeds 30 seconds")

    # 2. Read bounded bytes (never exceed 10MB + 1 byte in memory) and check header/type.
    audio_bytes = await file.read(VOICE_MAX_BYTES + 1)
    if len(audio_bytes) > VOICE_MAX_BYTES:
        raise ApiError(413, "TOO_LARGE", "Audio file exceeds 10 MB limit")
    base_mime = _validate_audio_header(audio_bytes, file.content_type or "")

    # 3. Idempotency check BEFORE consent/quota/provider (safe replay of same key).
    req_hash = _request_hash(meta, audio_bytes)
    existing = t.db.execute(
        "SELECT request_hash, status_code, response FROM requests WHERE user_id=%s AND key=%s",
        (t.user_id, key),
    ).fetchone()
    if existing is not None:
        if bytes(existing[0]) != req_hash:
            raise ApiError(409, "IDEMPOTENCY_CONFLICT", "Idempotency-Key reused with different payload")
        return existing[2]

    # 4. Require `sarvam_voice` consent for EVERYONE, demos included.
    if not _has_voice_consent(t):
        raise ApiError(
            403,
            "CONSENT_REQUIRED",
            "Allow voice capture consent first",
            details={"purpose": "sarvam_voice"},
        )

    # 5. Daily spend cap check: cap 0 -> 429 SPEND_CAP_REACHED (matches contracts/models.py HTTP_STATUS).
    cap_paise = int(os.getenv("SARVAM_DAILY_CAP_PAISE", "0"))
    if cap_paise <= 0:
        raise ApiError(
            429,
            "SPEND_CAP_REACHED",
            "Voice is unavailable right now. Please use manual entry.",
        )

    # 6. Per-user and per-network hourly rate limits (outside provider I/O).
    settings = request.app.state.settings
    user_limit = int(os.getenv("VOICE_PER_USER_PER_HOUR", str(VOICE_USER_LIMIT_DEFAULT)))
    ip_limit = int(os.getenv("VOICE_PER_IP_PER_HOUR", str(VOICE_IP_LIMIT_DEFAULT)))
    ip_hash = sha256(visitor(request).encode()).hexdigest()
    with settings.connect() as quota_db:
        if not allow_request(quota_db, f"voice:user:{t.user_id}", user_limit) or not allow_request(
            quota_db, f"voice:ip:{ip_hash}", ip_limit
        ):
            raise ApiError(429, "RATE_LIMITED", "Voice rate limit exceeded", retry_after=3600)

    # 7. Reserve idempotency row BEFORE calling provider so concurrent retries never double-bill.
    t.db.execute(
        "INSERT INTO requests(user_id, key, request_hash) VALUES (%s, %s, %s)",
        (t.user_id, key, req_hash),
    )

    # 8. Process audio via injected handler or fail-closed default (never stores/logs audio).
    processor: VoiceProcessor = getattr(request.app.state, "voice_processor", _default_voice_processor)
    proposals = processor(audio_bytes, base_mime, meta_obj, cap_paise)

    # 9. Persist capture row and Review Drafts ONLY (never auto-save).
    capture_id = uuid4()
    results: list[dict[str, Any]] = []
    t.db.execute(
        "INSERT INTO captures(id, user_id, idempotency_key, fingerprint, result) VALUES (%s, %s, %s, %s, %s)",
        (capture_id, t.user_id, key, sha256(audio_bytes).hexdigest(), Jsonb({"state": "processing"})),
    )

    for prop in proposals:
        amount = prop.get("amount_paise")
        if not isinstance(amount, int) or amount <= 0:
            continue
        draft_id = uuid4()
        result_item = _draft_result(draft_id, capture_id, prop, meta_obj)
        draft_reason = result_item["draft"]["reason"]
        t.db.execute(
            "INSERT INTO drafts(id, user_id, capture_id, proposed, reason, state, version) VALUES (%s, %s, %s, %s, %s, 'open', 1)",
            (draft_id, t.user_id, capture_id, Jsonb(result_item["draft"]["proposed"]), draft_reason),
        )
        results.append(result_item)

    status_payload = {
        "capture_id": str(capture_id),
        "state": "done",
        "results": results,
    }
    t.db.execute(
        "UPDATE captures SET result=%s WHERE id=%s AND user_id=%s",
        (Jsonb(status_payload), capture_id, t.user_id),
    )
    t.db.execute(
        "UPDATE requests SET status_code=202, response=%s WHERE user_id=%s AND key=%s",
        (Jsonb(status_payload), t.user_id, key),
    )
    return status_payload


@voice_router.get("/captures/{capture_id}", response_model=m.CaptureStatus)
def get_capture_status(t: Session, capture_id: UUID):
    """Owner-scoped capture status lookup (404 for missing or another user's capture)."""
    row = t.db.execute(
        "SELECT result FROM captures WHERE id=%s AND user_id=%s",
        (capture_id, t.user_id),
    ).fetchone()
    if row is None or row[0] is None:
        raise ApiError(404, "NOT_FOUND", "Capture not found")
    return row[0]
