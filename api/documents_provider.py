"""Sarvam Document AI (/doc-ai/v1) reader for receipts, screenshots, and statement PDFs.

Privacy & safety invariants:
- Off by default (DOCUMENTS_DAILY_CAP_PAISE=0 in api/documents.py).
- File bytes, PDF passwords, job payloads, and extracted OCR text are NEVER logged,
  stored, returned, or embedded in exception messages (`raise ... from None`).
- One submit attempt only; polling stops at a hard deadline below Cloud Run's 30 s limit.
- Refund/keep-estimate contract with api/documents.py:
  - 4xx / 429 on job submit -> ApiError(4xx/429) so reservation is released.
  - 5xx, timeout, broken connection, unreadable reply, or ANY failure after a job_id
    is accepted -> ApiError(503, SARVAM_UNAVAILABLE) so the full estimate is kept.
"""
from __future__ import annotations

import os
import time
from typing import Any, Callable, Optional

import httpx

from .errors import ApiError

DEFAULT_BASE_URL = "https://api.sarvam.ai"
DEFAULT_TIMEOUT_S = 20.0
MAX_TIMEOUT_S = 25.0  # Keep strictly below Cloud Run's 30 s request limit.
DEFAULT_POLL_INTERVAL_S = 2.0

_EXT_BY_MIME = {
    "application/pdf": "pdf",
    "image/png": "png",
    "image/jpeg": "jpg",
    "image/webp": "webp",
}

_TERMINAL_OK = {"completed", "partially_completed"}
_TERMINAL_FAIL = {"failed", "rejected"}


def _extract_text_from_results(payload: dict[str, Any]) -> str:
    """Flatten `/doc-ai/v1/job/{id}/results` JSON into reading-order plain text."""
    lines: list[str] = []
    documents = payload.get("documents")
    if isinstance(documents, list):
        for doc in documents:
            if not isinstance(doc, dict):
                continue
            pages = doc.get("pages")
            if not isinstance(pages, list):
                continue
            for page in sorted(pages, key=lambda p: p.get("page_number", 0) if isinstance(p, dict) else 0):
                if not isinstance(page, dict):
                    continue
                blocks = page.get("blocks")
                if isinstance(blocks, list):
                    for block in sorted(
                        blocks,
                        key=lambda b: b.get("reading_order", 0) if isinstance(b, dict) else 0,
                    ):
                        if not isinstance(block, dict):
                            continue
                        text = block.get("text")
                        if isinstance(text, str) and text.strip():
                            lines.append(text.strip())
                elif isinstance(page.get("markdown"), str) and page["markdown"].strip():
                    lines.append(page["markdown"].strip())
                elif isinstance(page.get("text"), str) and page["text"].strip():
                    lines.append(page["text"].strip())
    return "\n".join(lines)


class SarvamDocumentProvider:
    """Async job-based Sarvam Document AI Parse client (`POST /doc-ai/v1/job/parse`)."""

    def __init__(
        self,
        *,
        api_key: Optional[str] = None,
        base_url: str = DEFAULT_BASE_URL,
        timeout_s: Optional[float] = None,
        poll_interval_s: Optional[float] = None,
        transport: Optional[httpx.BaseTransport] = None,
        sleep_fn: Callable[[float], None] = time.sleep,
        clock_fn: Callable[[], float] = time.monotonic,
    ) -> None:
        self._api_key = api_key if api_key is not None else os.getenv("SARVAM_API_KEY", "")
        self._base_url = base_url.rstrip("/")
        raw_timeout = (
            timeout_s
            if timeout_s is not None
            else float(os.getenv("SARVAM_DOC_TIMEOUT_S", str(DEFAULT_TIMEOUT_S)))
        )
        self._timeout_s = max(0.5, min(float(raw_timeout), MAX_TIMEOUT_S))
        raw_poll = (
            poll_interval_s
            if poll_interval_s is not None
            else float(os.getenv("SARVAM_DOC_POLL_INTERVAL_S", str(DEFAULT_POLL_INTERVAL_S)))
        )
        self._poll_interval_s = max(0.0, float(raw_poll))
        self._transport = transport
        self._sleep = sleep_fn
        self._clock = clock_fn

    def ready(self) -> bool:
        return bool(self._api_key)

    def _headers(self, *, idempotency_key: Optional[str] = None) -> dict[str, str]:
        headers = {"api-subscription-key": self._api_key}
        if idempotency_key:
            headers["Idempotency-Key"] = idempotency_key
        return headers

    def _remaining(self, deadline: float) -> float:
        rem = deadline - self._clock()
        if rem <= 0:
            raise ApiError(
                503,
                "SARVAM_UNAVAILABLE",
                "Document reading took too long. Please try again or use manual entry.",
                retry_after=2,
            )
        return rem

    def extract_text(
        self,
        file_bytes: bytes,
        mime_type: str,
        *,
        password: Optional[str] = None,
        idempotency_key: Optional[str] = None,
    ) -> str:
        """Submit one parse job, poll until terminal or deadline, and return extracted text."""
        if not self._api_key:
            raise ApiError(
                503,
                "SARVAM_UNAVAILABLE",
                "Document reading is unavailable right now. Please use manual entry.",
            )

        deadline = self._clock() + self._timeout_s
        ext = _EXT_BY_MIME.get(mime_type, "bin")
        data: dict[str, str] = {"output_format": "json"}
        if password:
            data["password"] = password

        with httpx.Client(
            base_url=self._base_url,
            transport=self._transport,
            timeout=self._timeout_s,
        ) as client:
            # 1. Submit parse job (single attempt, no retries).
            try:
                resp = client.post(
                    "/doc-ai/v1/job/parse",
                    headers=self._headers(idempotency_key=idempotency_key),
                    files={"file": (f"upload.{ext}", file_bytes, mime_type)},
                    data=data,
                    timeout=self._remaining(deadline),
                )
            except httpx.TimeoutException:
                raise ApiError(
                    503,
                    "SARVAM_UNAVAILABLE",
                    "Document reading took too long. Please try again or use manual entry.",
                    retry_after=2,
                ) from None
            except httpx.HTTPError:
                raise ApiError(
                    503,
                    "SARVAM_UNAVAILABLE",
                    "Document reading is unavailable right now. Please try again or use manual entry.",
                ) from None

            if resp.status_code == 429:
                raise ApiError(
                    429,
                    "RATE_LIMITED",
                    "Document reading is busy. Please try again soon.",
                    retry_after=10,
                )
            if 400 <= resp.status_code < 500:
                raise ApiError(
                    422,
                    "VALIDATION",
                    "Could not read this document. Please check the file or use manual entry.",
                )
            if resp.status_code >= 500:
                raise ApiError(
                    503,
                    "SARVAM_UNAVAILABLE",
                    "Document reading is unavailable right now. Please try again or use manual entry.",
                )

            try:
                created = resp.json()
                job_id = created.get("job_id")
            except Exception:
                raise ApiError(
                    503,
                    "SARVAM_UNAVAILABLE",
                    "Document reading returned an unreadable reply. Please use manual entry.",
                ) from None

            if not isinstance(job_id, str) or not job_id.strip():
                raise ApiError(
                    503,
                    "SARVAM_UNAVAILABLE",
                    "Document reading returned an unreadable reply. Please use manual entry.",
                )

            # From here on, a job_id was accepted: ANY failure raises 503 so api/documents.py keeps the estimate.
            status = str(created.get("status") or "pending").lower()

            # 2. Poll job status until terminal or deadline.
            while status not in _TERMINAL_OK:
                if status in _TERMINAL_FAIL:
                    raise ApiError(
                        503,
                        "SARVAM_UNAVAILABLE",
                        "Document reading could not complete. Please try again or use manual entry.",
                    )
                rem = self._remaining(deadline)
                if self._poll_interval_s > 0:
                    self._sleep(min(self._poll_interval_s, rem))
                try:
                    st_resp = client.get(
                        f"/doc-ai/v1/job/{job_id}/status",
                        headers=self._headers(),
                        timeout=self._remaining(deadline),
                    )
                except (httpx.TimeoutException, httpx.HTTPError):
                    raise ApiError(
                        503,
                        "SARVAM_UNAVAILABLE",
                        "Document reading took too long. Please try again or use manual entry.",
                        retry_after=2,
                    ) from None

                if st_resp.status_code != 200:
                    raise ApiError(
                        503,
                        "SARVAM_UNAVAILABLE",
                        "Document reading is unavailable right now. Please try again or use manual entry.",
                    )
                try:
                    st_body = st_resp.json()
                except Exception:
                    raise ApiError(
                        503,
                        "SARVAM_UNAVAILABLE",
                        "Document reading returned an unreadable reply. Please use manual entry.",
                    ) from None
                status = str(st_body.get("status") or "").lower()

            # 3. Fetch parsed JSON results.
            try:
                res_resp = client.get(
                    f"/doc-ai/v1/job/{job_id}/results",
                    headers=self._headers(),
                    timeout=self._remaining(deadline),
                )
            except (httpx.TimeoutException, httpx.HTTPError):
                raise ApiError(
                    503,
                    "SARVAM_UNAVAILABLE",
                    "Document reading took too long. Please try again or use manual entry.",
                    retry_after=2,
                ) from None

            if res_resp.status_code != 200:
                raise ApiError(
                    503,
                    "SARVAM_UNAVAILABLE",
                    "Document reading is unavailable right now. Please try again or use manual entry.",
                )
            try:
                res_body = res_resp.json()
            except Exception:
                raise ApiError(
                    503,
                    "SARVAM_UNAVAILABLE",
                    "Document reading returned an unreadable reply. Please use manual entry.",
                ) from None
            if not isinstance(res_body, dict):
                raise ApiError(
                    503,
                    "SARVAM_UNAVAILABLE",
                    "Document reading returned an unreadable reply. Please use manual entry.",
                )
            return _extract_text_from_results(res_body)


def sarvam_document_provider(
    *,
    transport: Optional[httpx.BaseTransport] = None,
    timeout_s: Optional[float] = None,
    poll_interval_s: Optional[float] = None,
) -> SarvamDocumentProvider:
    """Factory used by api/main.py when wired up (kept off by DOCUMENTS_DAILY_CAP_PAISE=0)."""
    return SarvamDocumentProvider(
        transport=transport,
        timeout_s=timeout_s,
        poll_interval_s=poll_interval_s,
    )
