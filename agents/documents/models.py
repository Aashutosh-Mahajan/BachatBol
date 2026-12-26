"""Typed models and provider protocol for document parsing (agents/documents/).

All extracted transactions are returned as `DocumentDraft` objects for user
Review — nothing is ever saved automatically. No LLM performs money math.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal, Optional, Protocol

DocumentKind = Literal["receipt", "screenshot", "statement"]
ParseStatus = Literal["ok", "review", "rejected"]
Direction = Literal["debit", "credit"]


@dataclass(frozen=True)
class DocumentDraft:
    amount_paise: int
    direction: Direction
    merchant: Optional[str]
    category: str
    ref_id: Optional[str]
    event_time: Optional[str]  # ISO date YYYY-MM-DD when known
    confidence: float
    reason: str
    raw_line: str
    status: Literal["success", "pending", "failed"] = "success"
    txn_type: Optional[str] = None
    ask_duplicate: bool = False
    possible_duplicate_of: Optional[str] = None


@dataclass(frozen=True)
class DocumentParseResult:
    status: ParseStatus
    kind: DocumentKind
    reason: Optional[str]
    drafts: list[DocumentDraft] = field(default_factory=list)
    skipped_duplicates: int = 0
    total_paise: Optional[int] = None
    subtotal_paise: Optional[int] = None
    tax_paise: Optional[int] = None
    file_fingerprint: str = ""
    warnings: list[str] = field(default_factory=list)


class DocumentAIProvider(Protocol):
    """Protocol implemented by Sarvam Document AI (`sarvam-vision-v1`) or test fakes."""

    def extract_text(
        self,
        file_bytes: bytes,
        mime_type: str,
        *,
        password: Optional[str] = None,
    ) -> str:
        ...
