"""Shared state, trace events, and injectable protocols for the coach graph."""
from __future__ import annotations

import operator
from typing import Annotated, Any, Literal, Optional, Protocol, TypedDict

VerifyStatus = Literal["pass", "retry_pass", "fallback"]
Intent = Literal[
    "safe_to_spend",
    "affordability",
    "recent_txns",
    "leaks",
    "move_money",
    "clarify",
]


class TraceEvent(TypedDict):
    node: str
    engine: str
    status: str
    detail: str


class CoachState(TypedDict, total=False):
    # Request context
    user_id: str
    thread_id: str
    lang: str
    input_type: str
    user_text: str
    item: Optional[str]
    price_paise: Optional[int]
    essential: bool
    consent_flags: dict[str, bool]

    # Routing & tool outputs
    intent: Intent
    intent_confidence: float
    tool_name: Optional[str]
    tool_result: Optional[dict[str, Any]]
    solver_result: Optional[dict[str, Any]]

    # Reply assembly (plan §4: prewritten verdict line + number-free coach note)
    verdict_line_local: str
    coach_note_en: Optional[str]
    coach_note_local: Optional[str]
    coach_attempts: int
    coach_rejection_reason: Optional[str]
    verify_status: VerifyStatus
    final_reply_local: str

    # Observability for "Under the hood"
    trace: Annotated[list[TraceEvent], operator.add]


class CoachLLMClient(Protocol):
    """Minimal protocol implemented by SarvamClient or a fake client in tests."""

    def decide_intent(self, text: str, options: list[str]) -> dict[str, float]:
        ...

    def generate_coach_note(
        self,
        *,
        verdict: str,
        context_data: str,
        rejection_reason: Optional[str] = None,
    ) -> str:
        ...

    def translate_text(
        self,
        text: str,
        source_language_code: str,
        target_language_code: str,
    ) -> str:
        ...


class ReadOnlyToolBackend(Protocol):
    """Read-only financial queries backed by plain Python ledger/solver."""

    def get_safe_to_spend(self, user_id: str, lang: str) -> dict[str, Any]:
        ...

    def check_affordability(
        self,
        user_id: str,
        *,
        item: str,
        price_paise: int,
        essential: bool,
        lang: str,
    ) -> dict[str, Any]:
        ...

    def list_recent_txns(self, user_id: str, limit: int = 5) -> dict[str, Any]:
        ...

    def list_leaks(self, user_id: str) -> dict[str, Any]:
        ...
