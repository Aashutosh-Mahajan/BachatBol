"""The read-only questions the coach may ask the ledger."""
from __future__ import annotations

from typing import Any, Protocol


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
