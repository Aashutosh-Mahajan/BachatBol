"""Protocols and helper types for the BachatBol Sarvam multi-agent team."""
from __future__ import annotations

from typing import Any, Literal, Optional, Protocol

from contracts.models import (
    AffordabilityResponse,
    Forecast,
    Language,
    LeakList,
    SafeToSpend,
)

ReducedReason = Literal[
    "SARVAM_UNAVAILABLE",
    "SPEND_CAP_REACHED",
    "RATE_LIMITED",
    "CONSENT_REQUIRED",
    "TIMEOUT",
]


class TeamBackend(Protocol):
    """Read-only code tools backed by plain Python ledger, solver, forecast, leaks."""

    def get_safe_to_spend(self, user_id: str, lang: Language) -> SafeToSpend:
        ...

    def check_affordability(
        self,
        user_id: str,
        *,
        item: str,
        price_paise: int,
        essential: bool,
        lang: Language,
    ) -> AffordabilityResponse:
        ...

    def get_forecast(
        self,
        user_id: str,
        *,
        lang: Language,
        item: Optional[str] = None,
        price_paise: Optional[int] = None,
        purchase_date: Optional[str] = None,
    ) -> Forecast:
        ...

    def get_leaks(self, user_id: str, lang: Language) -> LeakList:
        ...
