"""Session-scoped PostgreSQL access. All ledger writers lock the account first."""

from datetime import UTC, datetime

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from contracts import models as m

from .errors import ApiError
from .planned import for_ledger
from .session import Tenant


def required(row):
    if row is None:
        raise ApiError(404, "NOT_FOUND", "Record not found")
    return row


def categorise(snapshot, draft):
    """An uploaded or spoken draft uses the person's own choice for the shop, or a known name."""
    from services.categories import guess, shop_key

    p = draft["proposed"]
    if p["direction"] != "debit" or p["txn_type"] not in ("spend", "unknown"):
        return
    learned = (snapshot.get("shop_categories") or {}).get(shop_key(p["merchant"]))
    if learned:
        p["category"] = learned
    elif p["category"] in (None, "other"):
        p["category"] = guess(p["merchant"]) or p["category"]


class Store:
    def __init__(self, tenant: Tenant):
        self.db = tenant.db
        self.owner = tenant.user_id

    def lock(self):
        return required(
            self.db.execute(
                "SELECT id FROM accounts WHERE user_id=%s FOR UPDATE", (self.owner,)
            ).fetchone()
        )[0]

    def profile(self):
        with self.db.cursor(row_factory=dict_row) as cur:
            return m.Profile(
                **required(
                    cur.execute(
                        """SELECT locale AS language,balance_paise,
                as_of AS balance_as_of,next_income_date,next_income_paise,income_confirmed,
                buffer_paise,daily_essentials_paise FROM accounts a JOIN users u ON u.id=a.user_id
                WHERE a.user_id=%s""",
                        (self.owner,),
                    ).fetchone()
                )
            )

    def update_profile(self, p):
        self.lock()
        self.db.execute(
            "UPDATE users SET locale=%s WHERE id=%s", (p.language, self.owner)
        )
        self.db.execute(
            """UPDATE accounts SET balance_paise=%s,as_of=%s,next_income_date=%s,
            next_income_paise=%s,income_confirmed=%s,buffer_paise=%s,daily_essentials_paise=%s,
            ledger_version=ledger_version+1 WHERE user_id=%s""",
            (
                p.balance_paise,
                p.balance_as_of,
                p.next_income_date,
                p.next_income_paise,
                p.income_confirmed,
                p.buffer_paise,
                p.daily_essentials_paise,
                self.owner,
            ),
        )
        return self.profile()

    def consent(self, body):
        self.lock()
        self.db.execute(
            """UPDATE consents SET revoked_at=now()
            WHERE user_id=%s AND purpose=%s AND revoked_at IS NULL""",
            (self.owner, body.purpose),
        )
        if body.granted:
            self.db.execute(
                """INSERT INTO consents(user_id,purpose,policy_version,language,granted_at)
                VALUES (%s,%s,%s,%s,now())""",
                (self.owner, body.purpose, body.policy_version, body.language),
            )

    def load(self):
        # The full snapshot retains internal matching metadata across restarts.
        # Profile fields and the server's demo flag always override cached values.
        self.lock()
        snapshot, version, demo = self.db.execute(
            """SELECT ledger_snapshot,ledger_version,is_demo
            FROM accounts a JOIN users u ON u.id=a.user_id WHERE a.user_id=%s""",
            (self.owner,),
        ).fetchone()
        snapshot = snapshot or {}
        snapshot.update(for_ledger(self.db, snapshot, datetime.now(UTC)))
        snapshot.update(profile=self.profile(), is_demo=demo, version=version)
        return snapshot

    def call(self, method, *args, read_only=False, at=None, **kwargs):
        try:
            import services
        except ModuleNotFoundError as exc:
            if exc.name != "services":
                raise
            raise ApiError(500, "INTERNAL", "Ledger package is not installed") from exc

        ledger = services.Ledger.model_validate(self.load())
        try:
            result = getattr(services, method)(
                ledger, *args, at or datetime.now(UTC), **kwargs
            )
        except services.LedgerError as exc:
            raise ApiError(
                m.HTTP_STATUS[exc.code], exc.code, "Ledger operation failed"
            ) from exc
        if not read_only:
            p = ledger.profile
            self.db.execute(
                """UPDATE accounts SET ledger_snapshot=%s,ledger_version=%s,
                balance_paise=%s,as_of=%s WHERE user_id=%s""",
                (
                    Jsonb(ledger.model_dump(mode="json")),
                    ledger.version,
                    p.balance_paise,
                    p.balance_as_of,
                    self.owner,
                ),
            )
        return result

    def transactions(self):
        return sorted(
            (
                m.Transaction.model_validate(tx)
                for tx in self.load().get("transactions", [])
                if tx.get("deleted_at") is None
            ),
            key=lambda tx: tx.event_time,
            reverse=True,
        )

    def detail(self, tx_id):
        data = self.load()
        tx = required(
            next(
                (r for r in data.get("transactions", []) if r["id"] == str(tx_id)), None
            )
        )
        ev = [r for r in data.get("evidence", []) if r["transaction_id"] == str(tx_id)]
        return m.TransactionDetail(transaction=tx, evidence=ev)

    def undo(self, tx_id, version):
        return self.call("undo", tx_id, version)

    def edit(self, tx_id, version, body):
        return self.call("edit", tx_id, version, body)

    def split(self, tx_id, version):
        return self.call("split", tx_id, version)

    def drafts(self):
        return m.DraftList(
            items=[d for d in self.load().get("drafts", []) if d["status"] == "open"]
        )

    def resolve(self, draft_id, version, confirm=None):
        if confirm is None:
            return self.call("reject", draft_id, version)
        result = self.call("confirm", draft_id, version, confirm)
        self.db.execute(
            "UPDATE captures SET result=%s WHERE id=%s",
            (Jsonb(result.model_dump(mode="json")), result.capture_id),
        )
        return result

    def confirm_many(self, refs):
        results = self.call("confirm_many", refs)
        with self.db.cursor() as cur:
            cur.executemany(
                "UPDATE captures SET result=%s WHERE id=%s",
                [(Jsonb(r.model_dump(mode="json")), r.capture_id) for r in results],
            )
        return m.CaptureResultList(results=results)

    def capture(self, key, body):
        self.lock()
        capture_id = self.db.execute(
            """INSERT INTO captures(user_id,idempotency_key,fingerprint,parsed)
            VALUES (%s,%s,%s,%s) RETURNING id""",
            (
                self.owner,
                key,
                getattr(body, "fingerprint", None),
                Jsonb(body.model_dump(mode="json")),
            ),
        ).fetchone()[0]
        result = self.call("capture", body, capture_id)
        self.db.execute(
            "UPDATE captures SET result=%s WHERE id=%s",
            (Jsonb(result.model_dump(mode="json")), capture_id),
        )
        return result

    def status(self, capture_id):
        saved = required(
            self.db.execute(
                "SELECT result FROM captures WHERE id=%s", (capture_id,)
            ).fetchone()
        )[0]
        if isinstance(saved, dict) and "results" in saved:
            return m.CaptureStatus.model_validate(saved)
        return m.CaptureStatus(
            capture_id=capture_id,
            state="done" if saved else "processing",
            results=[saved] if saved else [],
        )
