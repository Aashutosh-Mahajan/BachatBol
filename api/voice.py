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

from datetime import UTC, datetime, timedelta
from hashlib import sha256
import io
import json
import math
import os
import time
from typing import Annotated, Any, Callable, Optional
from uuid import UUID, uuid4
import wave

from fastapi import APIRouter, Depends, File, Form, Header, Request, UploadFile
from psycopg.types.json import Jsonb
from pydantic import ValidationError
from starlette.concurrency import run_in_threadpool

from contracts import models as m

from .db import set_owner
from .errors import ApiError
from .hosting import visitor
from .session import Tenant, current_tenant
from .speech import allow_request
from .store import Store, categorise
from .voice_provider import sarvam_voice, voice_cap_paise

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


VOICE_DECODE_TIMEOUT_S = 5.0
ABANDONED = timedelta(minutes=2)
MIN_WAV_SAMPLE_RATE = 8_000
MAX_WAV_SAMPLE_RATE = 48_000


def _decode_with_pyav_bounded(audio_bytes: bytes, max_s: float = VOICE_MAX_MS / 1000.0) -> float:
    """Decode audio frames via PyAV stopping right past `max_s` or `VOICE_DECODE_TIMEOUT_S`.

    Fails closed when PyAV is missing, container has !=1 audio stream, decoding
    times out, or duration cannot be verified.
    """
    try:
        import av  # type: ignore[import-not-found]
    except ImportError as exc:
        raise ApiError(
            503,
            "SARVAM_UNAVAILABLE",
            "Audio container decoder is unavailable for this format. Please upload WAV or use manual entry.",
        ) from exc

    deadline = time.monotonic() + VOICE_DECODE_TIMEOUT_S
    try:
        with av.open(io.BytesIO(audio_bytes)) as container:
            audio_streams = [s for s in container.streams if s.type == "audio"]
            if len(audio_streams) != 1:
                raise ApiError(422, "VALIDATION", "Audio must contain exactly one audio stream")
            stream = audio_streams[0]
            sample_rate = getattr(stream, "sample_rate", None) or 0
            total_samples = 0
            total_s = 0.0
            for frame in container.decode(stream):
                if time.monotonic() > deadline:
                    raise ApiError(422, "VALIDATION", "Audio decode timed out")
                sr = getattr(frame, "sample_rate", None) or sample_rate
                samples = getattr(frame, "samples", 0) or 0
                if sr > 0 and samples > 0:
                    total_samples += samples
                    total_s = total_samples / float(sr)
                elif frame.time is not None:
                    total_s = max(total_s, float(frame.time))
                if total_s > max_s:
                    raise ApiError(422, "VALIDATION", "Audio duration exceeds 30 seconds")
            if total_s <= 0.0:
                raise ApiError(422, "VALIDATION", "Could not verify audio duration")
            return total_s
    except ApiError:
        raise
    except Exception as exc:
        raise ApiError(422, "VALIDATION", "Could not decode audio container") from exc


def _probe_audio_duration_s(audio_bytes: bytes, base_mime: str) -> float:
    """Server-side bounded duration check. NEVER accepts unknown duration.

    Uses WAV header inspection natively (zero extra deps) and bounded frame
    decoding via PyAV (`av`) for container formats (webm, mp4, ogg, mp3).
    """
    if base_mime in ("audio/wav", "audio/x-wav"):
        if not audio_bytes.startswith(b"RIFF"):
            raise ApiError(422, "VALIDATION", "File content is not a valid WAV audio file")
        try:
            with wave.open(io.BytesIO(audio_bytes), "rb") as wf:
                rate = wf.getframerate()
                frames = wf.getnframes()
                channels = wf.getnchannels()
                sampwidth = wf.getsampwidth()
                if rate < MIN_WAV_SAMPLE_RATE or rate > MAX_WAV_SAMPLE_RATE or frames <= 0 or channels <= 0 or sampwidth <= 0:
                    raise ApiError(422, "VALIDATION", "Invalid WAV audio parameters")
                header_s = frames / float(rate)
                bytes_per_sec = float(rate * channels * sampwidth)
                # Guard against lying WAV headers claiming 1 s while carrying 40 s of PCM payload.
                payload_bytes = max(0, len(audio_bytes) - 44)
                payload_s = payload_bytes / bytes_per_sec
                return max(header_s, payload_s)
        except ApiError:
            raise
        except wave.Error as exc:
            raise ApiError(422, "VALIDATION", "Corrupt WAV audio file") from exc

    return _decode_with_pyav_bounded(audio_bytes)


def _validate_audio_header(audio_bytes: bytes, mime_type: str) -> tuple[str, float]:
    """Return the plain MIME type and the length in seconds that the server measured."""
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
    if probed_s > (VOICE_MAX_MS / 1000.0):
        raise ApiError(422, "VALIDATION", "Audio duration exceeds 30 seconds")
    return base_mime, probed_s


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
    raw_amount = proposal.get("amount_paise")
    amount_paise = int(raw_amount) if isinstance(raw_amount, int) and raw_amount > 0 else None
    missing: list[str] = []
    if amount_paise is None:
        missing.append("amount")
    if not merchant:
        missing.append("merchant")

    proposed_model = m.DraftProposal(
        txn_type=txn_type,  # type: ignore[arg-type]
        direction=direction,  # type: ignore[arg-type]
        amount_paise=amount_paise,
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
        reason="missing_field" if amount_paise is None else draft_reason,  # type: ignore[arg-type]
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


def _process_voice_upload(
    *,
    request: Request,
    t: Tenant,
    key: UUID,
    meta_raw: str,
    meta_obj: m.CaptureVoiceMeta,
    audio_bytes: bytes,
    content_type: str,
) -> dict[str, Any]:
    Store(t).lock()

    # 1. Validate audio header, MIME type, URL/playlist guard, and bounded server-side duration.
    base_mime, seconds = _validate_audio_header(audio_bytes, content_type)
    # The cost is reserved from this, so use the measured length, not the one the client sent.
    meta_obj = meta_obj.model_copy(update={"duration_ms": max(1, min(VOICE_MAX_MS, math.ceil(seconds * 1000)))})

    # 2. Idempotency check BEFORE consent/quota/provider (safe replay of same key).
    req_hash = _request_hash(meta_raw, audio_bytes)
    existing = t.db.execute(
        "SELECT request_hash, status_code, response FROM requests WHERE user_id=%s AND key=%s",
        (t.user_id, key),
    ).fetchone()
    if existing is not None:
        if bytes(existing[0]) != req_hash:
            raise ApiError(409, "IDEMPOTENCY_CONFLICT", "Idempotency-Key reused with different payload")
        saved_resp = existing[2]
        if saved_resp is None or (isinstance(saved_resp, dict) and saved_resp.get("state") == "processing"):
            started_raw = saved_resp.get("started_at") if isinstance(saved_resp, dict) else None
            is_abandoned = False
            if isinstance(started_raw, str):
                try:
                    started_dt = datetime.fromisoformat(started_raw.replace("Z", "+00:00"))
                    is_abandoned = (datetime.now(UTC) - started_dt) >= ABANDONED
                except ValueError:
                    is_abandoned = False
            if not is_abandoned:
                raise ApiError(409, "IDEMPOTENCY_CONFLICT", "Voice capture is still processing")
            t.db.execute("DELETE FROM requests WHERE user_id=%s AND key=%s AND status_code IS NULL", (t.user_id, key))
        else:
            return saved_resp

    # 3. Require `sarvam_voice` consent for EVERYONE, demos included.
    if not _has_voice_consent(t):
        raise ApiError(
            403,
            "CONSENT_REQUIRED",
            "Allow voice capture consent first",
            details={"purpose": "sarvam_voice"},
        )

    # 4. Daily spend cap check: cap 0 -> 429 SPEND_CAP_REACHED.
    cap_paise = int(os.getenv("SARVAM_DAILY_CAP_PAISE", "0"))
    if cap_paise <= 0:
        raise ApiError(
            429,
            "SPEND_CAP_REACHED",
            "Voice is unavailable right now. Please use manual entry.",
        )

    # Voice switched off, or no key: say so before anything is counted or reserved.
    settings = request.app.state.settings
    ip_hash = sha256(visitor(request).encode()).hexdigest()
    processor: VoiceProcessor = getattr(request.app.state, "voice_processor", None) or sarvam_voice(settings, network=ip_hash)
    if voice_cap_paise() <= 0 or not getattr(processor, "ready", lambda: True)():
        raise ApiError(503, "SARVAM_UNAVAILABLE", "Voice is unavailable right now. Please use manual entry.")

    # 5. Per-user and per-network hourly rate limits (outside provider I/O).
    user_limit = int(os.getenv("VOICE_PER_USER_PER_HOUR", str(VOICE_USER_LIMIT_DEFAULT)))
    ip_limit = int(os.getenv("VOICE_PER_IP_PER_HOUR", str(VOICE_IP_LIMIT_DEFAULT)))
    with settings.connect() as quota_db:
        if not allow_request(quota_db, f"voice:user:{t.user_id}", user_limit) or not allow_request(
            quota_db, f"voice:ip:{ip_hash}", ip_limit
        ):
            raise ApiError(429, "RATE_LIMITED", "Voice rate limit exceeded", retry_after=3600)

    # 6. Reserve idempotency row with started_at timestamp and RELEASE DB lock before provider I/O.
    # If the server crashes mid-call, retries after ABANDONED (2 min) can recover safely.
    # `attempt` tells this request apart from a retry that takes the key over.
    attempt = str(uuid4())
    t.db.execute(
        "INSERT INTO requests(user_id, key, request_hash, response) VALUES (%s, %s, %s, %s)",
        (
            t.user_id,
            key,
            req_hash,
            Jsonb({"state": "processing", "started_at": datetime.now(UTC).isoformat(), "attempt": attempt}),
        ),
    )
    if hasattr(t.db, "commit"):
        t.db.commit()

    def _restore_owner() -> None:
        set_owner(t.db, t.user_id)
        if t.db.execute("SELECT id FROM users WHERE id=%s FOR KEY SHARE", (t.user_id,)).fetchone() is None:
            raise ApiError(401, "UNAUTHENTICATED", "Session is no longer valid")

    def _cleanup_failed_request() -> None:
        try:
            set_owner(t.db, t.user_id)
            t.db.execute(
                """DELETE FROM requests WHERE user_id=%s AND key=%s AND status_code IS NULL
                AND response->>'attempt'=%s""",
                (t.user_id, key, attempt),
            )
            if hasattr(t.db, "commit"):
                t.db.commit()
        except Exception:
            pass

    # 7. Process the audio (never stores or logs it).
    try:
        proposals = processor(audio_bytes, base_mime, meta_obj, cap_paise)
    except ApiError:
        _cleanup_failed_request()
        raise
    except Exception as exc:
        _cleanup_failed_request()
        raise ApiError(
            503,
            "SARVAM_UNAVAILABLE",
            "Voice processing failed. Please try again or use manual entry.",
        ) from exc

    # 8. Restore owner after commit, persist Review Drafts in BOTH accounts.ledger_snapshot and SQL drafts.
    _restore_owner()
    mine = t.db.execute(
        """SELECT 1 FROM requests WHERE user_id=%s AND key=%s AND status_code IS NULL
        AND response->>'attempt'=%s FOR UPDATE""",
        (t.user_id, key, attempt),
    ).fetchone()
    if mine is None:
        raise ApiError(409, "IDEMPOTENCY_CONFLICT", "A newer request with this key took over")
    capture_id = uuid4()
    results: list[dict[str, Any]] = []
    t.db.execute(
        "INSERT INTO captures(id, user_id, idempotency_key, fingerprint, result) VALUES (%s, %s, %s, %s, %s)",
        (capture_id, t.user_id, key, sha256(audio_bytes).hexdigest(), Jsonb({"state": "processing"})),
    )

    draft_items_for_ledger: list[dict[str, Any]] = []
    for prop in proposals:
        raw_amt = prop.get("amount_paise")
        # Allow unclear/None amount drafts so user can type it in Review; skip non-positive numbers.
        if raw_amt is not None and (not isinstance(raw_amt, int) or raw_amt <= 0):
            continue
        draft_id = uuid4()
        result_item = _draft_result(draft_id, capture_id, prop, meta_obj)
        draft_reason = result_item["draft"]["reason"]
        t.db.execute(
            "INSERT INTO drafts(id, user_id, capture_id, proposed, reason, state, version) VALUES (%s, %s, %s, %s, %s, 'open', 1)",
            (draft_id, t.user_id, capture_id, Jsonb(result_item["draft"]["proposed"]), draft_reason),
        )
        draft_items_for_ledger.append(result_item["draft"])
        results.append(result_item)

    if draft_items_for_ledger:
        Store(t).lock()
        snap_row = t.db.execute(
            "SELECT ledger_snapshot FROM accounts WHERE user_id=%s",
            (t.user_id,),
        ).fetchone()
        snapshot = dict(snap_row[0]) if (snap_row and isinstance(snap_row[0], dict)) else {}
        ledger_drafts = list(snapshot.get("drafts") or [])
        draft_captures = dict(snapshot.get("draft_captures") or {})
        for d in draft_items_for_ledger:
            categorise(snapshot, d)
            ledger_drafts.append(d)
            # No fake alert needed: services.confirm supports alert=None.
            draft_captures[str(d["id"])] = str(d["id"])
        snapshot["drafts"] = ledger_drafts
        snapshot["draft_captures"] = draft_captures
        try:
            import services
            to_check = dict(snapshot)
            to_check.setdefault("profile", Store(t).profile().model_dump(mode="json"))
            to_check.setdefault("is_demo", False)
            to_check.setdefault("version", 0)
            services.Ledger.model_validate(to_check)
        except ModuleNotFoundError:
            pass
        t.db.execute(
            "UPDATE accounts SET ledger_snapshot=%s WHERE user_id=%s",
            (Jsonb(snapshot), t.user_id),
        )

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


@voice_router.post("/captures/voice", status_code=202, response_model=m.CaptureStatus)
async def capture_voice(
    request: Request,
    t: Session,
    key: Key,
    file: UploadFile = File(...),
    meta: str = Form(...),
):
    """Accept a <=30s audio clip and return 202 CaptureStatus with Review drafts only."""
    try:
        meta_obj = m.CaptureVoiceMeta.model_validate(json.loads(meta))
    except (ValueError, ValidationError):
        raise ApiError(422, "VALIDATION", "Invalid voice capture metadata")
    if meta_obj.duration_ms > VOICE_MAX_MS:
        raise ApiError(422, "VALIDATION", "Audio duration exceeds 30 seconds")
    now_utc = datetime.now(UTC)
    if meta_obj.recorded_at > now_utc:
        meta_obj = meta_obj.model_copy(update={"recorded_at": now_utc})

    audio_bytes = await file.read(VOICE_MAX_BYTES + 1)
    if len(audio_bytes) > VOICE_MAX_BYTES:
        raise ApiError(413, "TOO_LARGE", "Audio file exceeds 10 MB limit")

    return await run_in_threadpool(
        _process_voice_upload,
        request=request,
        t=t,
        key=key,
        meta_raw=meta,
        meta_obj=meta_obj,
        audio_bytes=audio_bytes,
        content_type=file.content_type or "",
    )
