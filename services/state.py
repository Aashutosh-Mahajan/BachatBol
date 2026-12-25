"""Per-user snapshot. The API locks, loads and commits it in one transaction."""

from datetime import date
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from contracts.models import (
    CaptureNotification,
    Draft,
    Evidence,
    NonNegativePaise,
    Profile,
    Transaction,
)


class LedgerError(ValueError):
    def __init__(self, code="VALIDATION"):
        self.code = code
        super().__init__(code)


class Bill(BaseModel):
    amount_paise: NonNegativePaise
    due_date: date
    paid: bool = False
    transaction_id: UUID | None = None


class Ledger(BaseModel):
    model_config = ConfigDict(extra="forbid")
    profile: Profile
    is_demo: bool = False
    transactions: list[Transaction] = []
    evidence: list[Evidence] = []
    drafts: list[Draft] = []
    bills: list[Bill] = []
    goal_paise: NonNegativePaise = 0
    version: int = 0
    # Indexed by capture, draft and refund id respectively. No raw message text.
    alerts: dict[UUID, CaptureNotification] = {}
    draft_captures: dict[UUID, UUID] = {}
    refund_links: dict[UUID, UUID] = {}
    # Preserve the original amount and merchant for user-requested splits.
    originals: dict[UUID, Transaction] = {}
