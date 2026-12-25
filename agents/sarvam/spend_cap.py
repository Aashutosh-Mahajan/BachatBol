"""Daily spending cap store (integer paise, IST day boundaries).

The cap defaults to 0 paise so no billable Sarvam call can leave the server
until an operator explicitly configures a positive daily cap.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import threading
from typing import Callable, Optional, Protocol
from uuid import uuid4

from .models import SpendCapExceededError

IST = timezone(timedelta(hours=5, minutes=30))


def today_ist(now: Optional[datetime] = None) -> str:
    current = now if now is not None else datetime.now(IST)
    return current.astimezone(IST).date().isoformat()


@dataclass(frozen=True)
class Reservation:
    id: str
    day_ist: str
    amount_paise: int
    purpose: str


class SpendCapStore(Protocol):
    """Interface so Postgres or Redis can replace the in-memory store later."""

    def reserve(self, amount_paise: int, purpose: str) -> Reservation:
        ...

    def settle(self, reservation: Reservation, actual_paise: int) -> None:
        ...

    def release(self, reservation: Reservation) -> None:
        ...

    def spent_today_paise(self) -> int:
        ...


class InMemorySpendCapStore:
    """Thread-safe in-memory daily spend cap keyed by IST date."""

    def __init__(
        self,
        daily_cap_paise: int = 0,
        *,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        if not isinstance(daily_cap_paise, int) or isinstance(daily_cap_paise, bool) or daily_cap_paise < 0:
            raise ValueError("daily_cap_paise must be a non-negative integer")
        self._daily_cap_paise = daily_cap_paise
        self._clock = clock or (lambda: datetime.now(IST))
        self._lock = threading.Lock()
        self._totals: dict[str, int] = {}
        self._active: dict[str, Reservation] = {}

    @property
    def daily_cap_paise(self) -> int:
        return self._daily_cap_paise

    def _current_day(self) -> str:
        return today_ist(self._clock())

    def spent_today_paise(self) -> int:
        with self._lock:
            return self._totals.get(self._current_day(), 0)

    def reserve(self, amount_paise: int, purpose: str) -> Reservation:
        if not isinstance(amount_paise, int) or isinstance(amount_paise, bool) or amount_paise < 0:
            raise ValueError("amount_paise must be a non-negative integer")
        with self._lock:
            day = self._current_day()
            used = self._totals.get(day, 0)
            if used + amount_paise > self._daily_cap_paise:
                raise SpendCapExceededError(
                    f"Daily spend cap reached ({used}/{self._daily_cap_paise} paise on {day})",
                    requested_paise=amount_paise,
                    spent_paise=used,
                    cap_paise=self._daily_cap_paise,
                    day_ist=day,
                )
            self._totals[day] = used + amount_paise
            reservation = Reservation(
                id=uuid4().hex,
                day_ist=day,
                amount_paise=amount_paise,
                purpose=purpose,
            )
            self._active[reservation.id] = reservation
            return reservation

    def settle(self, reservation: Reservation, actual_paise: int) -> None:
        if not isinstance(actual_paise, int) or isinstance(actual_paise, bool) or actual_paise < 0:
            raise ValueError("actual_paise must be a non-negative integer")
        with self._lock:
            existing = self._active.pop(reservation.id, None)
            if existing is None:
                return
            delta = actual_paise - existing.amount_paise
            current = self._totals.get(existing.day_ist, 0)
            self._totals[existing.day_ist] = max(0, current + delta)

    def release(self, reservation: Reservation) -> None:
        with self._lock:
            existing = self._active.pop(reservation.id, None)
            if existing is None:
                return
            current = self._totals.get(existing.day_ist, 0)
            self._totals[existing.day_ist] = max(0, current - existing.amount_paise)
