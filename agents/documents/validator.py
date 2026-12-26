"""Pre-extraction validation and privacy-safe fingerprinting for uploaded files."""
from __future__ import annotations

import hashlib
import hmac
import os
import subprocess
import sys
from pathlib import Path
from threading import BoundedSemaphore
from typing import Optional

MAX_DOCUMENT_BYTES = 10_000_000  # 10 MB
MAX_PDF_PAGES = 20
ALLOWED_DOCUMENT_MIME_TYPES: frozenset[str] = frozenset({
    "image/png",
    "image/jpeg",
    "image/webp",
    "application/pdf",
})


_reader = BoundedSemaphore(1)


class ReaderBusy(Exception):
    """Another upload is already being inspected."""


def pdf_page_count(data: bytes) -> int:
    """Return -1 for encrypted, 0 for unreadable, or a count capped at 21."""
    if len(data) > MAX_DOCUMENT_BYTES or not data.startswith(b"%PDF-"):
        return 0
    if not _reader.acquire(timeout=0.1):
        raise ReaderBusy
    try:
        result = subprocess.run(
            [sys.executable, "-P", str(Path(__file__).with_name("pdf_probe.py"))],
            env={k: os.environ[k] for k in ("SYSTEMROOT", "PATH", "PYTHONPATH", "LD_LIBRARY_PATH")
                 if k in os.environ},
            input=data, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            timeout=3, check=True,
        )
        return int(result.stdout)
    except (OSError, ValueError, subprocess.SubprocessError):
        return 0
    finally:
        _reader.release()


def unlock_pdf(data: bytes, password: str) -> Optional[bytes]:
    """Return the PDF without its password, or None when the password is wrong.

    Raises ValueError when the file cannot be read. Nothing is stored or logged.
    """
    secret = password.encode("utf-8")
    if len(data) > MAX_DOCUMENT_BYTES or not data.startswith(b"%PDF-"):
        raise ValueError("unreadable")
    if len(secret) > 128:
        return None
    if not _reader.acquire(timeout=0.1):
        raise ReaderBusy
    try:
        result = subprocess.run(
            [sys.executable, "-P", str(Path(__file__).with_name("pdf_unlock.py"))],
            env={k: os.environ[k] for k in ("SYSTEMROOT", "PATH", "PYTHONPATH", "LD_LIBRARY_PATH")
                 if k in os.environ},
            input=len(secret).to_bytes(2, "big") + secret + data,
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=6,
        )
    except (OSError, subprocess.SubprocessError):
        # "from None": the original error would carry the password in its input.
        raise ValueError("unreadable") from None
    finally:
        _reader.release()
    if result.returncode == 3:
        return None
    if result.returncode or not result.stdout.startswith(b"%PDF-"):
        raise ValueError("unreadable")
    return result.stdout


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
        pages = pdf_page_count(file_bytes)
        if pages == -1:
            return "password_required"
        if pages <= 0:
            return "invalid_pdf"
        if pages > min(max_pages, MAX_PDF_PAGES):
            return "too_many_pages"
    return None
