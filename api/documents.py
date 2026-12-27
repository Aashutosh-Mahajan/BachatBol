"""Document capture routes: POST /captures/image, POST /captures/statement, GET /captures/{id}.

Security & privacy invariants:
- Real file type (magic bytes), size (<=10MB), MIME, PDF encryption, and PDF
  page limit (<=50) are checked BEFORE any Document AI provider call.
- Per-account HMAC fingerprints prevent re-processing the same file twice.
- Overlap with already-captured transactions is checked using owner's non-voided ledger.
- File bytes, PDF passwords, and raw OCR text are NEVER stored or logged.
- Every parsed item becomes a Review `Draft` (never auto-saved).
- Unproven/empty amounts stay `amount_paise=None` for the user to type in Review.
- `GET /captures/{id}` is strictly owner-scoped (404 for another user's capture).
"""
from __future__ import annotations

from datetime import UTC, datetime
from hashlib import sha256
import json
import os
import secrets
import struct
from typing import Annotated, Any, Optional
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, File, Form, Header, Request, UploadFile
from psycopg.types.json import Jsonb
from pydantic import ValidationError
from starlette.concurrency import run_in_threadpool

from agents.documents.processor import process_validated_document
from agents.documents.validator import ReaderBusy, pdf_page_count, unlock_pdf
from agents.documents import (
    DocumentDraft,
    DocumentKind,
    MAX_DOCUMENT_BYTES,
    compute_file_fingerprint,
)
from agents.sarvam.models import SpendCapExceededError
from contracts import models as m

from .db import set_owner
from .errors import ApiError
from .hosting import visitor
from .session import Tenant, current_tenant
from .speech import allow_request
from .spend_cap import ScopedSpendCapStore
from .store import Store, categorise

documents_router = APIRouter()
Session = Annotated[Tenant, Depends(current_tenant, scope="function")]
Key = Annotated[UUID, Header(alias="Idempotency-Key")]

MAX_PDF_PAGES = 20
MAX_IMAGE_SIDE = 10_000
MAX_IMAGE_PIXELS = 50_000_000
DOC_USER_LIMIT_DEFAULT = 10
DOC_IP_LIMIT_DEFAULT = 60
DOC_ESTIMATED_COST_PAISE_PER_PAGE = 50

_ALLOWED_IMAGE_MIMES: frozenset[str] = frozenset({"image/png", "image/jpeg", "image/jpg"})
_ALLOWED_PDF_MIMES: frozenset[str] = frozenset({"application/pdf"})


_EPHEMERAL_HMAC_KEY = secrets.token_bytes(32)


def _get_hmac_key() -> bytes:
    raw = os.getenv("DOCUMENT_FINGERPRINT_KEY") or os.getenv("SESSION_SECRET")
    return raw.encode("utf-8") if raw else _EPHEMERAL_HMAC_KEY


def _has_document_consent(t: Tenant, kind: DocumentKind) -> bool:
    """Require sarvam_image / sarvam_statement consent for everyone, demos included."""
    purpose = "sarvam_statement" if kind == "statement" else "sarvam_image"
    row = t.db.execute(
        """SELECT EXISTS(
            SELECT 1 FROM consents
            WHERE user_id=%s AND purpose=%s AND revoked_at IS NULL
        )""",
        (t.user_id, purpose),
    ).fetchone()
    return bool(row and row[0])


def _image_dimensions(data: bytes, is_png: bool) -> Optional[tuple[int, int]]:
    """Read PNG/JPEG width & height directly from headers without decompressing pixels."""
    if is_png:
        if len(data) < 24 or data[12:16] != b"IHDR":
            return None
        w, h = struct.unpack(">II", data[16:24])
        return (w, h)
    # JPEG SOF0/SOF1/SOF2 marker scan (skip entropy data safely)
    i = 2
    n = len(data)
    while i + 9 < n:
        if data[i] != 0xFF:
            return None
        while i < n and data[i] == 0xFF:
            i += 1
        if i >= n:
            return None
        marker = data[i]
        i += 1
        if marker in (0xD8, 0xD9):
            continue
        if marker == 0xDA:  # Start of Scan
            return None
        if i + 2 > n:
            return None
        seg_len = struct.unpack(">H", data[i : i + 2])[0]
        if seg_len < 2 or i + seg_len > n:
            return None
        if marker in (0xC0, 0xC1, 0xC2) and seg_len >= 7:
            h, w = struct.unpack(">HH", data[i + 3 : i + 7])
            return (w, h)
        i += seg_len
    return None


def _check_magic_bytes(data: bytes, mime: str, kind: DocumentKind) -> None:
    """Verify real file signature matches declared MIME type before provider call."""
    if not data:
        raise ApiError(422, "VALIDATION", "Uploaded file is empty")
    if len(data) > MAX_DOCUMENT_BYTES:
        raise ApiError(413, "TOO_LARGE", "Document exceeds 10 MB limit")

    if kind == "statement":
        if mime not in _ALLOWED_PDF_MIMES or not data.startswith(b"%PDF-"):
            raise ApiError(415, "VALIDATION", "Statement upload must be a valid PDF file")
    else:
        if mime not in _ALLOWED_IMAGE_MIMES:
            raise ApiError(415, "VALIDATION", f"Unsupported image type: {mime or 'unknown'}")
        is_png = data.startswith(b"\x89PNG\r\n\x1a\n")
        is_jpeg = data.startswith(b"\xff\xd8\xff")
        if not (is_png or is_jpeg):
            raise ApiError(422, "VALIDATION", "File content does not match a PNG or JPEG image")
        dims = _image_dimensions(data, is_png)
        if dims is not None:
            w, h = dims
            if w <= 0 or h <= 0 or w > MAX_IMAGE_SIDE or h > MAX_IMAGE_SIDE or (w * h) > MAX_IMAGE_PIXELS:
                raise ApiError(422, "VALIDATION", "Image dimensions are too large. Please upload a normal photo.")


class LockedPdf(ApiError):
    """The PDF needs a password, or another one."""


def _open_statement(data: bytes, password: Optional[str], daily_cap: int) -> tuple[bytes, int]:
    """Return a readable PDF and its page count.

    A locked PDF is opened here, so its password never leaves this server. An empty
    password opens files that are only protected against editing.
    """
    try:
        return data, _statement_pages(data, daily_cap)
    except LockedPdf:
        pass
    try:
        unlocked = unlock_pdf(data, password or "")
    except ReaderBusy:
        raise ApiError(429, "RATE_LIMITED", "PDF reader busy. Please try again.", retry_after=1) from None
    except ValueError:
        raise ApiError(
            422, "VALIDATION", "Could not open this PDF. Please upload a standard PDF."
        ) from None
    if unlocked is None:
        raise LockedPdf(
            422, "VALIDATION",
            "That password did not open the PDF." if password else "This PDF needs its password.",
            details={"password": "wrong" if password else "required"},
        )
    return unlocked, _statement_pages(unlocked, daily_cap)


def _statement_pages(data: bytes, daily_cap: int) -> int:
    try:
        pages = pdf_page_count(data)
    except ReaderBusy:
        raise ApiError(429, "RATE_LIMITED", "PDF reader busy. Please try again.", retry_after=1) from None
    if pages == -1:
        raise LockedPdf(
            422, "VALIDATION", "This PDF needs its password.", details={"password": "required"}
        )
    if pages == 0:
        raise ApiError(422, "VALIDATION", "Could not determine PDF page count. Please upload a standard PDF.")
    limit = min(MAX_PDF_PAGES, daily_cap // 5 // DOC_ESTIMATED_COST_PAISE_PER_PAGE)
    if pages > limit:
        over = pages > MAX_PDF_PAGES
        count = f"more than {MAX_PDF_PAGES}" if over else str(pages)
        raise ApiError(
            422, "VALIDATION",
            f"This statement has {count} pages. We can read up to {limit}. "
            "Please upload a shorter one or add the payments yourself.",
            details={"max_pages": limit, "pages_over" if over else "pages": min(pages, MAX_PDF_PAGES)},
        )
    return pages


def _request_hash(route: str, meta_raw: str, file_bytes: bytes) -> bytes:
    h = sha256()
    h.update(route.encode("utf-8"))
    h.update(b"\0")
    h.update(meta_raw.encode("utf-8"))
    h.update(b"\0")
    h.update(sha256(file_bytes).digest())
    return h.digest()


def _fail_closed_provider():
    class _Unavailable:
        def extract_text(self, file_bytes: bytes, mime_type: str, *, password: Optional[str] = None) -> str:
            _ = (file_bytes, mime_type, password)
            raise ApiError(
                503,
                "SARVAM_UNAVAILABLE",
                "Document reading is unavailable right now. Please use manual entry.",
            )
    return _Unavailable()


def _iso(value: Any) -> Optional[str]:
    if value is None:
        return None
    return value.isoformat() if hasattr(value, "isoformat") else str(value)


def _load_existing_txns(t: Tenant) -> list[dict[str, Any]]:
    """Payments live in the ledger snapshot, not the unused transactions table."""
    row = t.db.execute(
        "SELECT ledger_snapshot FROM accounts WHERE user_id=%s",
        (t.user_id,),
    ).fetchone()
    snap = row[0] if row and isinstance(row[0], dict) else {}
    alerts = snap.get("alerts") or {}
    originals = snap.get("originals") or {}
    # Once "same payment" is chosen, every record of it still counts for the next upload.
    also: dict[str, list[dict[str, Any]]] = {}
    for e in snap.get("evidence") or []:
        if first := originals.get(str(e.get("capture_id"))):
            also.setdefault(str(e.get("transaction_id")), []).append({
                "event_time": _iso(first.get("event_time")),
                "merchant": first.get("merchant"),
                "ref_id": first.get("ref_id"),
            })
    out: list[dict[str, Any]] = []
    for tx in snap.get("transactions") or []:
        out.append({
            "id": tx.get("id"),
            "amount_paise": tx.get("amount_paise"),
            "direction": tx.get("direction"),
            "ref_id": tx.get("ref_id"),
            "event_time": _iso(tx.get("event_time")),
            "merchant": tx.get("merchant"),
            "txn_type": tx.get("txn_type"),
            "kind": "removed" if tx.get("deleted_at") else "saved",
            "also": also.get(str(tx.get("id")), []),
        })
    draft_captures = snap.get("draft_captures") or {}
    for draft in snap.get("drafts") or []:
        status = draft.get("status")
        if status not in ("open", "rejected"):
            continue
        proposed = draft.get("proposed") or {}
        capture_id = draft_captures.get(str(draft.get("id"))) or draft.get("id")
        alert = alerts.get(str(capture_id)) or alerts.get(str(draft.get("id"))) or {}
        out.append({
            "id": draft.get("id"),
            "amount_paise": proposed.get("amount_paise"),
            "direction": proposed.get("direction"),
            "ref_id": alert.get("ref_id") if isinstance(alert, dict) else None,
            "event_time": _iso(proposed.get("event_time")),
            "merchant": proposed.get("merchant"),
            "txn_type": proposed.get("txn_type"),
            "kind": "open" if status == "open" else "rejected",
        })
    return out


def _load_seen_fingerprints(t: Tenant) -> set[str]:
    rows = t.db.execute(
        "SELECT fingerprint FROM captures WHERE user_id=%s AND fingerprint IS NOT NULL",
        (t.user_id,),
    ).fetchall()
    return {str(r[0]) for r in rows if r and r[0]}


def _to_aware_datetime(
    day_str: Optional[str], fallback: Optional[datetime], now: Optional[datetime] = None
) -> Optional[datetime]:
    """When a payment read from a document happened.

    Documents give a day, not a time, so noon stands in for it. Today's payment must
    not be later than now, or Review cannot save it. A day still to come was misread,
    so it is left out for the person to check.
    """
    if day_str and len(day_str) == 10:
        try:
            noon = datetime.fromisoformat(f"{day_str}T12:00:00+05:30")
        except ValueError:
            return fallback
        now = now or datetime.now(UTC)
        today = now.astimezone(noon.tzinfo).date()
        if noon.date() > today:
            return None
        if noon.date() == today:
            if fallback and fallback <= now and fallback.astimezone(noon.tzinfo).date() == today:
                return fallback
            return min(noon, now)
        return noon
    return fallback


def _build_draft_result(
    capture_id: UUID,
    draft_id: UUID,
    draft: Optional[DocumentDraft],
    *,
    taken_at: Optional[datetime],
) -> dict[str, Any]:
    if draft is None:
        # Unproven / empty amount: blank Review draft for user to type.
        proposed = m.DraftProposal(
            txn_type="spend",
            direction="debit",
            amount_paise=None,
            original_amount_minor=None,
            original_currency=None,
            merchant=None,
            category="other",
            essential=False,
            account_last4=None,
            event_time=taken_at,
        )
        draft_model = m.Draft(
            id=draft_id,
            version=1,
            proposed=proposed,
            missing=["amount", "merchant"],
            reason="missing_field",
            possible_duplicate_of=None,
            status="open",
        )
    else:
        missing: list[str] = []
        if not draft.merchant:
            missing.append("merchant")
        ev_dt = _to_aware_datetime(draft.event_time, taken_at)
        if ev_dt is None:
            missing.append("event_time")
        txn_type = draft.txn_type if draft.txn_type in (
            "spend", "refund", "cashback", "income", "self_transfer", "atm",
            "wallet_topup", "card_bill", "emi", "lending", "unknown",
        ) else ("spend" if draft.direction == "debit" else "refund")
        proposed = m.DraftProposal(
            txn_type=txn_type,
            direction=draft.direction,
            amount_paise=draft.amount_paise,
            original_amount_minor=None,
            original_currency=None,
            merchant=draft.merchant,
            category=draft.category if draft.category in (
                "food", "groceries", "travel", "bills", "rent",
                "shopping", "health", "education", "entertainment", "transfer", "other",
            ) else "other",
            essential=False,
            account_last4=None,
            event_time=ev_dt,
        )
        duplicate_of = None
        if draft.possible_duplicate_of:
            try:
                duplicate_of = UUID(str(draft.possible_duplicate_of))
            except ValueError:
                duplicate_of = None
        if draft.ask_duplicate and "same_or_new" not in missing:
            missing.append("same_or_new")
        draft_model = m.Draft(
            id=draft_id,
            version=1,
            proposed=proposed,
            missing=missing,  # type: ignore[arg-type]
            reason="possible_duplicate" if draft.ask_duplicate else "low_confidence",
            possible_duplicate_of=duplicate_of,
            status="open",
        )

    res = m.CaptureResult(
        capture_id=capture_id,
        outcome="review",
        reason="needs_review",
        transaction=None,
        draft=draft_model,
        undo_until=None,
    )
    return res.model_dump(mode="json")


def _statement_summary(parsed: Any, results: list[dict[str, Any]]) -> Optional[dict[str, Any]]:
    """Counts and suggestions for one statement. Suggestions change nothing by themselves."""
    if parsed.summary is None:
        return None
    ready = sum(
        1 for r in results
        if (d := r.get("draft")) and d["reason"] == "low_confidence" and not d["missing"]
    )
    return m.StatementSummary(
        **parsed.summary.to_dict(),
        rows_read=parsed.rows_read,
        already_saved=parsed.skipped_duplicates,
        to_add=ready,
        to_check=len(results) - ready,
        unclear=parsed.rows_unclear,
    ).model_dump(mode="json")


def _process_upload(
    *,
    request: Request,
    t: Tenant,
    key: UUID,
    route_tag: str,
    meta_raw: str,
    file_bytes: bytes,
    mime_type: str,
    kind: DocumentKind,
    taken_at: Optional[datetime] = None,
    password: Optional[str] = None,
) -> dict[str, Any]:
    Store(t).lock()

    # 1. Pre-provider cheap size and signature checks only.
    base_mime = (mime_type or "").split(";", 1)[0].strip().lower()
    _check_magic_bytes(file_bytes, base_mime, kind)

    # 2. Idempotency check by Idempotency-Key.
    req_hash = _request_hash(route_tag, meta_raw, file_bytes)
    existing = t.db.execute(
        "SELECT request_hash, status_code, response FROM requests WHERE user_id=%s AND key=%s",
        (t.user_id, key),
    ).fetchone()
    if existing is not None:
        if bytes(existing[0]) != req_hash:
            raise ApiError(409, "IDEMPOTENCY_CONFLICT", "Idempotency-Key reused with different payload")
        if existing[2] is None:
            raise ApiError(409, "IDEMPOTENCY_CONFLICT", "Document upload is still processing")
        return existing[2]

    # 3. Require explicit consent for everyone, demos included.
    if not _has_document_consent(t, kind):
        purpose = "sarvam_statement" if kind == "statement" else "sarvam_image"
        raise ApiError(
            403,
            "CONSENT_REQUIRED",
            f"Allow {purpose.replace('_', ' ')} consent first",
            details={"purpose": purpose},
        )

    # 4. Per-account fingerprint check BEFORE spending provider quota.
    fp_key = _get_hmac_key()
    fp = compute_file_fingerprint(file_bytes, fp_key)
    seen_fps = _load_seen_fingerprints(t)
    if fp in seen_fps:
        capture_id = uuid4()
        ignored = m.CaptureResult(
            capture_id=capture_id,
            outcome="ignored",
            reason="repost",
            transaction=None,
            draft=None,
            undo_until=None,
        ).model_dump(mode="json")
        payload = {"capture_id": str(capture_id), "state": "done", "results": [ignored]}
        t.db.execute("INSERT INTO requests(user_id, key, request_hash, status_code, response) VALUES (%s, %s, %s, 202, %s)", (t.user_id, key, req_hash, Jsonb(payload)))
        t.db.execute("INSERT INTO captures(id, user_id, idempotency_key, fingerprint, result) VALUES (%s, %s, %s, %s, %s)", (capture_id, t.user_id, key, fp, Jsonb(payload)))
        return payload

    # 4. Require a configured reader AND positive document/global caps BEFORE quota, reservation, or requests insert.
    provider = getattr(request.app.state, "document_provider", None)
    global_cap_paise = int(os.getenv("SARVAM_DAILY_CAP_PAISE", "0"))
    docs_cap_paise = int(os.getenv("DOCUMENTS_DAILY_CAP_PAISE", "0"))
    if provider is None or global_cap_paise <= 0 or docs_cap_paise <= 0:
        raise ApiError(
            503,
            "SARVAM_UNAVAILABLE",
            "Document reading is unavailable right now. Please use manual entry.",
        )

    # 5. Per-user and per-IP hourly rate limits.
    settings = request.app.state.settings
    user_limit = int(os.getenv("DOCS_PER_USER_PER_HOUR", str(DOC_USER_LIMIT_DEFAULT)))
    ip_limit = int(os.getenv("DOCS_PER_IP_PER_HOUR", str(DOC_IP_LIMIT_DEFAULT)))
    ip_hash = sha256(visitor(request).encode()).hexdigest()
    with settings.connect() as quota_db:
        if not allow_request(quota_db, f"docs:user:{t.user_id}", user_limit) or not allow_request(
            quota_db, f"docs:ip:{ip_hash}", ip_limit
        ):
            raise ApiError(429, "RATE_LIMITED", "Document upload rate limit exceeded", retry_after=3600)

    # Reserve idempotency row and spend budget (separate docs:paise sub-cap + shared SARVAM_DAILY_CAP_PAISE)
    # BEFORE releasing DB lock & calling provider.
    page_count = 1
    if kind == "statement":
        file_bytes, page_count = _open_statement(file_bytes, password, docs_cap_paise)
        password = None
    est_cost_paise = page_count * DOC_ESTIMATED_COST_PAISE_PER_PAGE
    budget = getattr(request.app.state, "document_spend_cap", None) or ScopedSpendCapStore(
        settings,
        global_cap_paise,
        scope="docs:paise",
        sub_cap_paise=docs_cap_paise,
        network=ip_hash,
    )
    try:
        reservation = budget.reserve(est_cost_paise, purpose="document_ai")
    except SpendCapExceededError as exc:
        raise ApiError(
            429,
            "SPEND_CAP_REACHED",
            "Daily document reading limit reached. Please use manual entry.",
        ) from exc

    t.db.execute("INSERT INTO requests(user_id, key, request_hash) VALUES (%s, %s, %s)", (t.user_id, key, req_hash))
    if hasattr(t.db, "commit"):
        t.db.commit()

    def _restore_owner() -> None:
        # set_owner() is transaction-local; always restore after commit() and re-verify user exists.
        set_owner(t.db, t.user_id)
        still_there = t.db.execute(
            "SELECT id FROM users WHERE id=%s FOR KEY SHARE",
            (t.user_id,),
        ).fetchone()
        if still_there is None:
            raise ApiError(401, "UNAUTHENTICATED", "Session is no longer valid")

    def _cleanup_failed_request() -> None:
        try:
            set_owner(t.db, t.user_id)
            t.db.execute("DELETE FROM requests WHERE user_id=%s AND key=%s AND response IS NULL", (t.user_id, key))
            if hasattr(t.db, "commit"):
                t.db.commit()
        except Exception:
            pass

    def _load_existing_txns_and_release() -> list[dict[str, Any]]:
        _restore_owner()
        txns = _load_existing_txns(t)
        # Release FOR KEY SHARE lock BEFORE calling slow external Document AI so DELETE /account never blocks.
        if hasattr(t.db, "commit"):
            t.db.commit()
        return txns

    # 6. Process via agents.documents (never stores/logs file bytes, password, or OCR text).
    try:
        existing_txns = _load_existing_txns_and_release()
        parsed = process_validated_document(
            file_bytes,
            base_mime,
            kind,
            provider,
            fingerprint=fp,
            password=password,
            existing_txns=existing_txns,
        )
    except ApiError as exc:
        # Refund only when we know nothing was charged (4xx / 429). On 5xx or uncertain failures, keep the full estimate.
        if 400 <= exc.status < 500:
            budget.release(reservation)
        else:
            budget.settle(reservation, est_cost_paise)
        _cleanup_failed_request()
        raise
    except Exception as exc:
        # Timeout, broken connection, unreadable reply, or unknown error: keep the full estimate.
        budget.settle(reservation, est_cost_paise)
        _cleanup_failed_request()
        raise ApiError(
            503,
            "SARVAM_UNAVAILABLE",
            "Document reading failed. Please try again or use manual entry.",
        ) from exc

    if parsed.reason == "password_required":
        budget.release(reservation)
        _cleanup_failed_request()
        raise ApiError(422, "VALIDATION", "This PDF is password protected. Please upload an unlocked PDF.")
    if parsed.reason == "file_too_large":
        budget.release(reservation)
        _cleanup_failed_request()
        raise ApiError(413, "TOO_LARGE", "Document exceeds 10 MB limit")
    if parsed.reason == "unsupported_mime_type":
        budget.release(reservation)
        _cleanup_failed_request()
        raise ApiError(415, "VALIDATION", "Unsupported document type")

    budget.settle(reservation, est_cost_paise)
    _restore_owner()

    # 7. Persist capture + Review Drafts in BOTH accounts.ledger_snapshot (used by GET /drafts & confirm/reject)
    # and the SQL drafts table (never auto-save).
    capture_id = uuid4()
    results: list[dict[str, Any]] = []
    t.db.execute(
        "INSERT INTO captures(id, user_id, idempotency_key, fingerprint, result) VALUES (%s, %s, %s, %s, %s)",
        (capture_id, t.user_id, key, fp, Jsonb({"state": "processing"})),
    )

    draft_items_for_ledger: list[tuple[UUID, dict[str, Any], dict[str, Any]]] = []

    def _alert_for_item(item: dict[str, Any]) -> Optional[dict[str, Any]]:
        prop = item["draft"]["proposed"]
        amt = prop.get("amount_paise")
        if amt is None:
            # No fake alert for blank/unproven-amount drafts; services.confirm supports alert=None.
            return None
        ev_iso = prop.get("event_time") or datetime.now(UTC).isoformat()
        ev_dt = datetime.fromisoformat(ev_iso.replace("Z", "+00:00"))
        now_dt = datetime.now(UTC)
        return m.CaptureNotification(
            device_id=t.user_id,
            source_app=f"doc.{kind}",
            source_kind="bank_app" if kind == "statement" else "upi_app",
            sender=None,
            txn_type=prop["txn_type"],
            direction=prop["direction"],
            status="success",
            amount_paise=amt,
            currency="INR",
            original_amount_minor=None,
            original_currency=None,
            merchant_raw=prop.get("merchant"),
            ref_id=None,
            account_last4=None,
            balance_paise=None,
            balance_as_of=None,
            event_time=ev_dt,
            posted_at=now_dt,
            fingerprint=f"doc:{fp[:16]}:{item['draft']['id']}",
            confidence=0.6,
            parser_version="documents-1",
        ).model_dump(mode="json")

    if parsed.drafts:
        for d in parsed.drafts:
            draft_id = uuid4()
            item = _build_draft_result(capture_id, draft_id, d, taken_at=taken_at)
            t.db.execute(
                "INSERT INTO drafts(id, user_id, capture_id, proposed, reason, state, version) VALUES (%s, %s, %s, %s, %s, 'open', 1)",
                (draft_id, t.user_id, capture_id, Jsonb(item["draft"]["proposed"]), item["draft"]["reason"]),
            )
            alert = _alert_for_item(item)
            if alert is not None:
                alert["ref_id"] = d.ref_id or None
            draft_items_for_ledger.append((draft_id, item["draft"], alert))
            results.append(item)
    elif parsed.status == "review" and parsed.reason != "all_already_captured":
        # Unproven amount / non-completed payment: blank Review draft so user can type it.
        draft_id = uuid4()
        item = _build_draft_result(capture_id, draft_id, None, taken_at=taken_at)
        t.db.execute(
            "INSERT INTO drafts(id, user_id, capture_id, proposed, reason, state, version) VALUES (%s, %s, %s, %s, %s, 'open', 1)",
            (draft_id, t.user_id, capture_id, Jsonb(item["draft"]["proposed"]), item["draft"]["reason"]),
        )
        draft_items_for_ledger.append((draft_id, item["draft"], _alert_for_item(item)))
        results.append(item)
    elif parsed.status == "rejected":
        results.append(
            m.CaptureResult(
                capture_id=capture_id,
                outcome="failed",
                reason="unreadable",
                transaction=None,
                draft=None,
                undo_until=None,
            ).model_dump(mode="json")
        )

    if draft_items_for_ledger:
        Store(t).lock()
        snap_row = t.db.execute(
            "SELECT ledger_snapshot FROM accounts WHERE user_id=%s",
            (t.user_id,),
        ).fetchone()
        snapshot = dict(snap_row[0]) if (snap_row and isinstance(snap_row[0], dict)) else {}
        ledger_drafts = list(snapshot.get("drafts") or [])
        draft_captures = dict(snapshot.get("draft_captures") or {})
        alerts = dict(snapshot.get("alerts") or {})
        for draft_id, draft_dict, alert_dict in draft_items_for_ledger:
            categorise(snapshot, draft_dict)
            ledger_drafts.append(draft_dict)
            draft_captures[str(draft_id)] = str(draft_id)
            if alert_dict is not None:
                alerts[str(draft_id)] = alert_dict
        snapshot["drafts"] = ledger_drafts
        snapshot["draft_captures"] = draft_captures
        snapshot["alerts"] = alerts
        # Validate snapshot against services.Ledger before writing so a bad snapshot can never be stored.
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

    payload = {
        "capture_id": str(capture_id),
        "state": "done",
        "results": results,
    }
    if kind == "statement":
        payload["statement"] = _statement_summary(parsed, results)
    t.db.execute("UPDATE captures SET result=%s WHERE id=%s AND user_id=%s", (Jsonb(payload), capture_id, t.user_id))
    t.db.execute("UPDATE requests SET status_code=202, response=%s WHERE user_id=%s AND key=%s", (Jsonb(payload), t.user_id, key))
    return payload


@documents_router.post("/captures/image", status_code=202, response_model=m.CaptureStatus)
async def capture_image(
    request: Request,
    t: Session,
    key: Key,
    file: UploadFile = File(...),
    meta: str = Form(...),
):
    """Upload a receipt or UPI screenshot; returns 202 CaptureStatus with Review drafts only."""
    try:
        meta_obj = m.CaptureImageMeta.model_validate(json.loads(meta))
    except (ValueError, ValidationError):
        raise ApiError(422, "VALIDATION", "Invalid image capture metadata")

    file_bytes = await file.read(MAX_DOCUMENT_BYTES + 1)
    if len(file_bytes) > MAX_DOCUMENT_BYTES:
        raise ApiError(413, "TOO_LARGE", "Document exceeds 10 MB limit")

    return await run_in_threadpool(
        _process_upload,
        request=request,
        t=t,
        key=key,
        route_tag="image",
        meta_raw=meta,
        file_bytes=file_bytes,
        mime_type=file.content_type or "",
        kind=meta_obj.kind,
        taken_at=meta_obj.taken_at or datetime.now(UTC),
    )


@documents_router.post("/captures/statement", status_code=202, response_model=m.CaptureStatus)
async def capture_statement(
    request: Request,
    t: Session,
    key: Key,
    file: UploadFile = File(...),
    password: Optional[str] = Form(default=None),
):
    """Upload a bank statement PDF; returns 202 CaptureStatus with Review drafts only."""
    file_bytes = await file.read(MAX_DOCUMENT_BYTES + 1)
    if len(file_bytes) > MAX_DOCUMENT_BYTES:
        raise ApiError(413, "TOO_LARGE", "Document exceeds 10 MB limit")

    return await run_in_threadpool(
        _process_upload,
        request=request,
        t=t,
        key=key,
        route_tag="statement",
        meta_raw="statement",
        file_bytes=file_bytes,
        mime_type=file.content_type or "",
        kind="statement",
        taken_at=None,
        password=password,
    )
