"""Global Sarvam budget. Commit each reservation before leaving the server."""

from dataclasses import replace
from datetime import UTC, datetime
from uuid import uuid4

from agents.sarvam.spend_cap import Reservation, SpendCapExceededError, today_ist

from .db import Settings


def _amount(value):
    if type(value) is not int or value < 0:
        raise ValueError("Expected non-negative integer paise")
    return value


class PostgresSpendCapStore:
    def __init__(
        self, settings: Settings, daily_cap_paise=0, *, clock=None, speech_network=None
    ):
        self.settings = settings
        self.speech_network = speech_network
        self.network_scope = "speech:daily:" + speech_network if speech_network else None
        self.daily_cap_paise = _amount(daily_cap_paise)
        self.network_allowance = self.daily_cap_paise // 5
        self.clock = clock or (lambda: datetime.now(UTC))

    def spent_today_paise(self):
        with self.settings.connect() as db:
            row = db.execute(
                "SELECT used_paise FROM spend_days WHERE day_ist=%s",
                (today_ist(self.clock()),),
            ).fetchone()
            return row[0] if row else 0

    def reserve(self, amount_paise: int, purpose: str) -> Reservation:
        amount = _amount(amount_paise)
        with self.settings.connect() as db:
            day = today_ist(self.clock())
            db.execute(
                "INSERT INTO spend_days(day_ist) VALUES (%s) ON CONFLICT DO NOTHING",
                (day,),
            )
            used = db.execute(
                "SELECT used_paise FROM spend_days WHERE day_ist=%s FOR UPDATE", (day,)
            ).fetchone()[0]
            if self.daily_cap_paise == 0 or used + amount > self.daily_cap_paise:
                raise SpendCapExceededError(
                    "Daily spend cap reached",
                    requested_paise=amount,
                    spent_paise=used,
                    cap_paise=self.daily_cap_paise,
                    day_ist=day,
                )
            if self.network_scope:
                # Charge attempts against a conservative network allowance even
                # if the provider fails. The global counter still settles normally.
                allowance = self.network_allowance
                attempts = db.execute(
                    """INSERT INTO quota(scope,bucket,used)
                    VALUES (%s,%s::date::timestamp AT TIME ZONE 'Asia/Kolkata',%s)
                    ON CONFLICT(scope,bucket) DO UPDATE SET used=quota.used+excluded.used
                    RETURNING used""",
                    (self.network_scope, day, amount),
                ).fetchone()[0]
                if attempts > allowance:
                    raise SpendCapExceededError(
                        "Network daily allowance reached",
                        requested_paise=amount,
                        spent_paise=attempts - amount,
                        cap_paise=allowance,
                        day_ist=day,
                    )
            key = uuid4()
            db.execute(
                "UPDATE spend_days SET used_paise=used_paise+%s WHERE day_ist=%s",
                (amount, day),
            )
            db.execute(
                "INSERT INTO spend_reservations(id,day_ist,reserved_paise) VALUES (%s,%s,%s)",
                (key, day, amount),
            )
            return Reservation(
                id=key.hex, day_ist=day, amount_paise=amount, purpose=purpose
            )

    def settle(self, reservation: Reservation, actual_paise: int) -> bool:
        actual = _amount(actual_paise)
        with self.settings.connect() as db:
            # Resolve against the original day even after midnight. A second
            # settle or release cannot change a completed reservation.
            row = db.execute(
                """UPDATE spend_reservations SET actual_paise=%s
                WHERE id=%s AND actual_paise IS NULL RETURNING day_ist,reserved_paise""",
                (actual, reservation.id),
            ).fetchone()
            if row:
                day, reserved = row
                db.execute(
                    "UPDATE spend_days SET used_paise=used_paise+%s WHERE day_ist=%s",
                    (actual - reserved, day),
                )
                return True
        return False

    def release(self, reservation: Reservation) -> None:
        self.settle(reservation, 0)


class ScopedSpendCapStore(PostgresSpendCapStore):
    """The shared daily budget plus a smaller per-feature budget in the quota table.

    Example scopes: 'voice:paise', 'docs:paise'. Neither is deleted on DELETE /account,
    so deleting an account cannot reset a daily spend limit.
    """

    def __init__(
        self,
        settings: Settings,
        daily_cap_paise=0,
        *,
        scope: str,
        sub_cap_paise: int = 0,
        network: str | None = None,
        clock=None,
    ):
        super().__init__(settings, daily_cap_paise, clock=clock)
        self.scope = scope
        self.sub_cap_paise = _amount(sub_cap_paise)
        if network:
            self.network_scope = f"{scope}:daily:{network}"
            self.network_allowance = self.sub_cap_paise // 5

    def _adjust_scope(self, day_ist: str, change: int, cap: int | None = None) -> bool:
        with self.settings.connect() as db:
            row = db.execute(
                """INSERT INTO quota(scope,bucket,used) VALUES (%s,%s,greatest(%s,0))
                ON CONFLICT(scope,bucket) DO UPDATE SET used=greatest(quota.used+%s,0)
                WHERE %s::int IS NULL OR quota.used+%s <= %s RETURNING used""",
                (
                    self.scope,
                    datetime.fromisoformat(f"{day_ist}T00:00:00+05:30"),
                    change,
                    change,
                    cap,
                    change,
                    cap,
                ),
            ).fetchone()
        return row is not None

    def reserve(self, amount_paise: int, purpose: str) -> Reservation:
        amount = _amount(amount_paise)
        cap, day = self.sub_cap_paise, today_ist(self.clock())
        if amount > cap or not self._adjust_scope(day, amount, cap):
            raise SpendCapExceededError(
                f"Daily {self.scope} cap reached",
                requested_paise=amount,
                spent_paise=cap,
                cap_paise=cap,
                day_ist=day,
            )
        try:
            reservation = super().reserve(amount, purpose)
        except BaseException:
            self._adjust_scope(day, -amount)
            raise
        return replace(reservation, day_ist=day)

    def settle(self, reservation: Reservation, actual_paise: int) -> bool:
        changed = super().settle(reservation, actual_paise)
        if changed and actual_paise != reservation.amount_paise:
            self._adjust_scope(
                reservation.day_ist, actual_paise - reservation.amount_paise
            )
        return changed
