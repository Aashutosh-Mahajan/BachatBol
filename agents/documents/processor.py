"""Unified document processing pipeline (receipt, screenshot, statement PDF)."""
from __future__ import annotations

from typing import Any, Optional

from .models import DocumentAIProvider, DocumentKind, DocumentParseResult
from .parser import (
    filter_overlapping_drafts,
    parse_receipt_text,
    parse_screenshot_text,
    parse_statement_text,
)
from .statement_summary import summarize_statement
from .validator import compute_file_fingerprint, validate_document_file


def process_document(
    file_bytes: bytes,
    mime_type: str,
    kind: DocumentKind,
    provider: DocumentAIProvider,
    *,
    secret_key: bytes,
    password: Optional[str] = None,
    seen_fingerprints: Optional[set[str]] = None,
    existing_txns: Optional[list[dict[str, Any]]] = None,
) -> DocumentParseResult:
    """Validate, deduplicate, extract via Document AI, parse, and check overlaps.

    Never persists file bytes or passwords. All returned items are Review drafts.
    """
    validation_error = validate_document_file(file_bytes, mime_type, password=password)
    if validation_error is not None:
        return DocumentParseResult(
            status="rejected",
            kind=kind,
            reason=validation_error,
        )

    fingerprint = compute_file_fingerprint(file_bytes, secret_key)
    if seen_fingerprints is not None and fingerprint in seen_fingerprints:
        return DocumentParseResult(
            status="rejected",
            kind=kind,
            reason="duplicate_file",
            file_fingerprint=fingerprint,
        )

    return process_validated_document(
        file_bytes, mime_type, kind, provider, fingerprint=fingerprint,
        password=password, existing_txns=existing_txns,
    )


def process_validated_document(
    file_bytes: bytes, mime_type: str, kind: DocumentKind, provider: DocumentAIProvider,
    *, fingerprint: str, password: Optional[str], existing_txns: Optional[list[dict[str, Any]]],
) -> DocumentParseResult:
    """Extract only after validation and duplicate checks on these same immutable bytes."""
    extracted = provider.extract_text(file_bytes, mime_type, password=password)

    if kind == "receipt":
        result = parse_receipt_text(extracted, file_fingerprint=fingerprint)
    elif kind == "screenshot":
        result = parse_screenshot_text(extracted, file_fingerprint=fingerprint)
    else:
        result = parse_statement_text(extracted, file_fingerprint=fingerprint)

    if not result.drafts:
        return result

    summary = summarize_statement(result.drafts, raw_text=extracted) if kind == "statement" else None
    unclear = sum(w in ("unproven_statement_row", "unparsed_date_row") for w in result.warnings)
    kept, skipped = filter_overlapping_drafts(result.drafts, existing_txns)
    warnings = list(result.warnings)
    if skipped:
        warnings.append(f"skipped_{skipped}_overlapping")
    return DocumentParseResult(
        status="review" if (skipped and not kept) else result.status,
        kind=result.kind,
        reason="all_already_captured" if (skipped and not kept) else result.reason,
        drafts=kept,
        skipped_duplicates=skipped,
        total_paise=result.total_paise,
        subtotal_paise=result.subtotal_paise,
        tax_paise=result.tax_paise,
        file_fingerprint=result.file_fingerprint,
        warnings=warnings,
        rows_read=len(result.drafts) + unclear,
        rows_unclear=unclear,
        summary=summary,
    )
