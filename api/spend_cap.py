"""Global Sarvam budget. Commit each reservation before leaving the server."""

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
        self.daily_cap_paise = _amount(daily_cap_paise)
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
            if self.speech_network:
                # Charge attempts against a conservative network allowance even
                # if the provider fails. The global counter still settles normally.
                allowance = self.daily_cap_paise // 5
                attempts = db.execute(
                    """INSERT INTO quota(scope,bucket,used)
                    VALUES (%s,%s::date::timestamp AT TIME ZONE 'Asia/Kolkata',%s)
                    ON CONFLICT(scope,bucket) DO UPDATE SET used=quota.used+excluded.used
                    RETURNING used""",
                    ("speech:daily:" + self.speech_network, day, amount),
                ).fetchone()[0]
                if attempts > allowance:
                    raise SpendCapExceededError(
                        "Network speech allowance reached",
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

    def settle(self, reservation: Reservation, actual_paise: int) -> None:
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

    def release(self, reservation: Reservation) -> None:
        self.settle(reservation, 0)
