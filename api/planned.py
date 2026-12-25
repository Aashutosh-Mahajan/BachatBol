"""Bills and goals. The tables are the truth; the ledger snapshot gets a fresh copy on every load."""

from calendar import monthrange
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from psycopg.rows import dict_row

from contracts import models as m

from .errors import ApiError

IST = ZoneInfo("Asia/Kolkata")
MAX_ROWS = 200  # per account, for bills and for goals


def month_after(day: date, keep: int) -> date:
    year, month = (day.year + 1, 1) if day.month == 12 else (day.year, day.month + 1)
    return date(year, month, min(keep, monthrange(year, month)[1]))


def _live(tx, now):
    """The same payments that services.money counts: an undone or failed one pays nothing."""
    return (
        tx.get("deleted_at") is None
        and tx["status"] in ("success", "pending")
        and datetime.fromisoformat(tx["event_time"]) <= now
    )


def _rows(db, sql, args=()):
    with db.cursor(row_factory=dict_row) as cur:
        return cur.execute(sql, args).fetchall()


def bill_rows(db, snapshot, now):
    """Bills with `paid` worked out. A bill whose linked payment was undone is owed again."""
    live = {t["id"] for t in snapshot.get("transactions", []) if _live(t, now)}
    rows = _rows(db, "SELECT * FROM bills ORDER BY due_date,name,id")
    for r in rows:
        tx = r["paid_transaction_id"]
        r["paid"] = r["paid_at"] is not None and (tx is None or str(tx) in live)
    return rows


def for_ledger(db, snapshot, now):
    return {
        "bills": [
            {
                "id": str(r["id"]),
                "name": r["name"],
                # Once next month's bill is a row of its own, this one no longer repeats.
                "repeats": "once" if r["next_added"] else r["repeats"],
                "day": r["anchor_day"],
                "amount_paise": r["amount_paise"],
                "due_date": r["due_date"],
                "paid": r["paid"],
                "transaction_id": r["paid_transaction_id"],
            }
            for r in bill_rows(db, snapshot, now)
        ],
        "goal_paise": int(
            db.execute(
                # A goal that is saved in full needs no more money. Old goals have no target.
                """SELECT coalesce(sum(allocation_per_cycle_paise),0) FROM goals
                WHERE target_paise IS NULL OR saved_paise < target_paise"""
            ).fetchone()[0]
        ),
    }


def _bill(r, today):
    due = r["due_date"]
    status = (
        "paid"
        if r["paid"]
        else "overdue"
        if due < today
        else "due_today"
        if due == today
        else "upcoming"
    )
    return m.Bill(
        id=r["id"],
        version=r["version"],
        name=r["name"],
        amount_paise=r["amount_paise"],
        due_date=due,
        repeats=r["repeats"],
        status=status,
        paid_at=r["paid_at"] if r["paid"] else None,
        transaction_id=r["paid_transaction_id"] if r["paid"] else None,
    )


def paydays_until(first: date | None, today: date, target: date) -> int:
    """Paydays after today, up to and including the target date."""
    keep = first.day if first else today.day
    if first is None or first <= today:
        first = today.replace(day=min(keep, monthrange(today.year, today.month)[1]))
        if first <= today:
            first = month_after(today, keep)
    months = (target.year - first.year) * 12 + target.month - first.month
    last = min(keep, monthrange(target.year, target.month)[1])
    return max(0, months + (last <= target.day))


def _goal(r, profile, today):
    aside, saved = r["allocation_per_cycle_paise"], r["saved_paise"]
    # Demo goals made before this version had no target.
    target = r["target_paise"] or max(aside * 12, 1)
    day, needed = r["target_date"], None
    if saved >= target:
        status = "done"
    elif day is None:
        status = "no_date"
    elif day <= today:
        status = "date_passed"
    else:
        # With no payday left before the date, this cycle has to cover all of it.
        cycles = max(1, paydays_until(profile.next_income_date, today, day))
        needed = -(-(target - saved) // cycles)
        income = profile.next_income_paise
        if income is not None and needed > income:
            status = "not_possible"
        else:
            status = "on_track" if aside >= needed else "behind"
    return m.Goal(
        id=r["id"],
        version=r["version"],
        name=r["name"],
        target_paise=target,
        target_date=day,
        set_aside_per_cycle_paise=aside,
        saved_paise=saved,
        status=status,
        needed_per_cycle_paise=needed,
    )


class Planned:
    def __init__(self, store, now=None):
        self.store, self.db, self.owner = store, store.db, store.owner
        self.now = now or datetime.now(UTC)
        self.today = self.now.astimezone(IST).date()

    # ---------- shared ----------

    def _find(self, table, item_id, version):
        """Lock the account, then the row. table is one of our two names, never user input."""
        self.store.lock()
        row = _rows(self.db, f"SELECT * FROM {table} WHERE id=%s", (item_id,))
        if not row:
            raise ApiError(404, "NOT_FOUND", "Record not found")
        if row[0]["version"] != version:
            raise ApiError(409, "VERSION_CONFLICT", "This changed since you opened it")
        return row[0]

    def _room(self, table):
        self.store.lock()
        if (
            self.db.execute(f"SELECT count(*) FROM {table}").fetchone()[0]  # noqa: S608
            >= MAX_ROWS
        ):
            raise ApiError(422, "VALIDATION", "Too many entries")

    def _changed(self):
        """Every write moves the ledger version. Totals too large to count undo the write."""
        self.db.execute(
            "UPDATE accounts SET ledger_version=ledger_version+1 WHERE user_id=%s",
            (self.owner,),
        )
        for table, column in (
            ("bills", "amount_paise"),
            ("goals", "allocation_per_cycle_paise"),
        ):
            total = self.db.execute(
                f"SELECT coalesce(sum({column}),0) FROM {table}"
            ).fetchone()[0]
            if total > m.MAX_PAISE:
                raise ApiError(422, "VALIDATION", "The total is too large")
        self.store.call("safe", read_only=True, at=self.now)

    def _delete(self, table, item_id, version):
        self._find(table, item_id, version)
        self.db.execute(f"DELETE FROM {table} WHERE id=%s", (item_id,))
        self._changed()

    # ---------- bills ----------

    def _bill_rows(self):
        return bill_rows(self.db, self.store.load(), self.now)

    def bills(self):
        return m.BillList(items=[_bill(r, self.today) for r in self._bill_rows()])

    def bill(self, bill_id):
        return next(
            _bill(r, self.today) for r in self._bill_rows() if r["id"] == bill_id
        )

    def _due(self, day):
        if not self.today - timedelta(days=366) <= day <= self.today + timedelta(
            days=3660
        ):
            raise ApiError(422, "VALIDATION", "Due date is too far away")

    def _insert_bill(self, name, amount, due, repeats, anchor):
        return self.db.execute(
            """INSERT INTO bills(user_id,name,amount_paise,due_date,repeats,anchor_day)
            VALUES (%s,%s,%s,%s,%s,%s) RETURNING id""",
            (self.owner, name, amount, due, repeats, anchor),
        ).fetchone()[0]

    def _add_next(self, bill_id):
        """A paid monthly bill adds next month's, once, even if it is un-paid and paid again."""
        r = _rows(
            self.db,
            """UPDATE bills SET next_added=true WHERE id=%s AND repeats='monthly'
            AND paid_at IS NOT NULL AND NOT next_added RETURNING *""",
            (bill_id,),
        )
        if r:
            r = r[0]
            keep = r["anchor_day"] or r["due_date"].day
            self._insert_bill(
                r["name"],
                r["amount_paise"],
                month_after(r["due_date"], keep),
                "monthly",
                keep,
            )

    def add_bill(self, body):
        self._room("bills")
        self._due(body.due_date)
        new = self._insert_bill(
            body.name,
            body.amount_paise,
            body.due_date,
            body.repeats,
            body.due_date.day,
        )
        self._changed()
        return self.bill(new)

    def edit_bill(self, bill_id, version, body):
        old = self._find("bills", bill_id, version)
        moved = body.due_date != old["due_date"]
        if moved:
            self._due(body.due_date)
        self.db.execute(
            """UPDATE bills SET name=%s,amount_paise=%s,due_date=%s,repeats=%s,
            anchor_day=%s,version=version+1 WHERE id=%s""",
            (
                body.name,
                body.amount_paise,
                body.due_date,
                body.repeats,
                # Changing only the amount must not turn the 31st into the 28th.
                body.due_date.day if moved else old["anchor_day"],
                bill_id,
            ),
        )
        self._add_next(bill_id)
        self._changed()
        return self.bill(bill_id)

    def delete_bill(self, bill_id, version):
        self._delete("bills", bill_id, version)

    def pay_bill(self, bill_id, version, body):
        self._find("bills", bill_id, version)
        if body.transaction_id:
            self._check_payment(bill_id, body.transaction_id)
        self.db.execute(
            """UPDATE bills SET paid_at=%s,paid_transaction_id=%s,version=version+1
            WHERE id=%s""",
            (self.now if body.paid else None, body.transaction_id, bill_id),
        )
        self._add_next(bill_id)
        self._changed()
        return self.bill(bill_id)

    def _check_payment(self, bill_id, tx_id):
        tx = next(
            (
                t
                for t in self.store.load().get("transactions", [])
                if t["id"] == str(tx_id) and t.get("deleted_at") is None
            ),
            None,
        )
        if tx is None:
            raise ApiError(404, "NOT_FOUND", "Record not found")
        if tx["direction"] != "debit" or not _live(tx, self.now):
            raise ApiError(422, "VALIDATION", "That payment cannot pay a bill")
        if self.db.execute(
            "SELECT 1 FROM bills WHERE paid_transaction_id=%s AND id<>%s",
            (tx_id, bill_id),
        ).fetchone():
            raise ApiError(422, "VALIDATION", "That payment already paid another bill")

    # ---------- goals ----------

    def goals(self):
        self.store.lock()
        profile = self.store.profile()
        rows = _rows(
            self.db, "SELECT * FROM goals ORDER BY target_date NULLS LAST,name,id"
        )
        return m.GoalList(items=[_goal(r, profile, self.today) for r in rows])

    def goal(self, goal_id):
        return next(g for g in self.goals().items if g.id == goal_id)

    def add_goal(self, body):
        self._room("goals")
        new = self.db.execute(
            """INSERT INTO goals(user_id,name,target_paise,target_date,
            allocation_per_cycle_paise,saved_paise) VALUES (%s,%s,%s,%s,%s,%s) RETURNING id""",
            (self.owner, *self._goal_values(body)),
        ).fetchone()[0]
        self._changed()
        return self.goal(new)

    def edit_goal(self, goal_id, version, body):
        self._find("goals", goal_id, version)
        self.db.execute(
            """UPDATE goals SET name=%s,target_paise=%s,target_date=%s,
            allocation_per_cycle_paise=%s,saved_paise=%s,version=version+1 WHERE id=%s""",
            (*self._goal_values(body), goal_id),
        )
        self._changed()
        return self.goal(goal_id)

    @staticmethod
    def _goal_values(body):
        return (
            body.name,
            body.target_paise,
            body.target_date,
            body.set_aside_per_cycle_paise,
            body.saved_paise,
        )

    def delete_goal(self, goal_id, version):
        self._delete("goals", goal_id, version)
