"""Pre-extraction validation and privacy-safe fingerprinting for uploaded files."""
from __future__ import annotations

import hashlib
import hmac
import re
from typing import Optional

MAX_DOCUMENT_BYTES = 10_000_000  # 10 MB
MAX_PDF_PAGES = 50
ALLOWED_DOCUMENT_MIME_TYPES: frozenset[str] = frozenset({
    "image/png",
    "image/jpeg",
    "image/webp",
    "application/pdf",
})

_PDF_ENCRYPT_RE = re.compile(rb"/Encrypt\b")
_PDF_COUNT_RE = re.compile(rb"/Count\s+(\d+)")


def compute_file_fingerprint(file_bytes: bytes, secret_key: bytes) -> str:
    """Compute a keyed HMAC-SHA256 fingerprint (never stores file content)."""
    digest = hmac.new(secret_key, file_bytes, hashlib.sha256).hexdigest()
    return f"hmac-sha256:{digest[:32]}"


def validate_document_file(
    file_bytes: bytes,
    mime_type: str,
    *,
    password: Optional[str] = None,
    max_bytes: int = MAX_DOCUMENT_BYTES,
    max_pages: int = MAX_PDF_PAGES,
) -> Optional[str]:
    """Validate file before sending to Document AI. Returns rejection reason or None."""
    if not file_bytes:
        return "empty_file"
    base_mime = (mime_type or "").split(";", 1)[0].strip().lower()
    if base_mime not in ALLOWED_DOCUMENT_MIME_TYPES:
        return "unsupported_mime_type"
    if len(file_bytes) > max_bytes:
        return "file_too_large"
    if base_mime == "application/pdf":
        # Encrypted PDF without a password -> ask user instead of wasting Document AI call
        if _PDF_ENCRYPT_RE.search(file_bytes) and not password:
            return "password_required"
        counts = [int(m.group(1)) for m in _PDF_COUNT_RE.finditer(file_bytes)]
        if counts and max(counts) > max_pages:
            return "too_many_pages"
    return None
