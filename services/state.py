"""Per-user snapshot. The API locks, loads and commits it in one transaction."""

from datetime import date
from typing import Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field

from contracts.models import (
    CaptureNotification,
    Category,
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
    id: UUID = Field(default_factory=uuid4)
    name: str = "Bill"
    repeats: Literal["once", "monthly"] = "once"
    # The day a monthly bill started on, so 31 January, 28 February is followed by 31 March.
    day: int | None = None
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
    # The category the person chose for a shop, by its normalised name.
    shop_categories: dict[str, Category] = {}
