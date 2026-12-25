"""Two months of invented payments for a new demo account. No real person or payment.

Every payment is before today, so the balance, today's spending and safe-to-spend stay the same."""

from datetime import datetime, time, timedelta
from uuid import uuid4

from contracts.models import Transaction

from .money import IST

# (days ago, rupees, merchant, category, essential)
PAYMENTS = [
    # Rent is due 3 days after the demo starts, so the last ones were 27 and 57 days ago.
    *((d, 8000, "Rent share", "rent", True) for d in (57, 27)),
    # A subscription that went up, another that did not, small daily spends and a fee.
    (65, 199, "Sample Stream", "entertainment", False),
    (35, 199, "Sample Stream", "entertainment", False),
    (5, 299, "Sample Stream", "entertainment", False),
    *((d, 119, "Sample Music", "entertainment", False) for d in (62, 32, 2)),
    *((d, 40, "Sample Chai", "food", False) for d in range(1, 65, 3)),
    (12, 118, "Sample Bank late fee", "other", False),
    # Ordinary spending.
    *(
        (4 + 7 * n, rupees, "Sample Kirana", "groceries", True)
        for n, rupees in enumerate((1240, 980, 1310, 1120, 1050, 1290, 940, 1180, 1070))
    ),
    *(
        (3 + 9 * n, rupees, "Sample Metro", "travel", False)
        for n, rupees in enumerate((300, 250, 300, 200, 300, 250, 300))
    ),
    (6, 860, "Sample Biryani House", "food", False),
    (16, 540, "Sample Dosa Corner", "food", False),
    (24, 720, "Sample Thali", "food", False),
    (41, 460, "Sample Pizza", "food", False),
    (53, 380, "Sample Juice Bar", "food", False),
    (19, 1499, "Sample Shoes", "shopping", False),
    (47, 899, "Sample Books", "shopping", False),
    (30, 410, "Sample Pharmacy", "health", True),
]
INCOME = [(50, 60000), (20, 60000)]


def demo_history(now: datetime) -> list[Transaction]:
    today = now.astimezone(IST).date()

    def row(days_ago, rupees, merchant, category, essential, **kind):
        when = datetime.combine(today - timedelta(days=days_ago), time(12), IST)
        return Transaction(
            id=uuid4(),
            version=1,
            txn_type=kind.get("txn_type", "spend"),
            direction=kind.get("direction", "debit"),
            status="success",
            amount_paise=rupees * 100,
            merchant=merchant,
            category=category,
            essential=essential,
            ref_id=None,
            account_last4=None,
            event_time=when,
            source="manual",
            confidence=1.0,
            evidence_count=1,
            is_demo=True,
            deleted_at=None,
        )

    rows = [row(*p) for p in PAYMENTS] + [
        row(d, r, "Sample Salary", None, False, txn_type="income", direction="credit")
        for d, r in INCOME
    ]
    return sorted(rows, key=lambda t: t.event_time)
