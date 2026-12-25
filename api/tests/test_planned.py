import json
import os
from datetime import UTC, date, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from api.db import Settings
from api.main import create_app
from api.planned import IST, _goal, month_after, paydays_until
from contracts import models as m

TODAY = datetime.now(UTC).astimezone(IST).date()


@pytest.fixture(scope="module")
def client():
    app = create_app(Settings(os.environ["TEST_DATABASE_URL"], demo_limit=100000))
    with TestClient(app) as c:
        yield c


class Person:
    """A demo account: Rs 30,000, rent Rs 8,000 in 3 days, goal Rs 2,000, payday in 10 days."""

    def __init__(self, client):
        self.c = client
        token = client.post("/demo/session").json()["token"]
        self.auth = {"Authorization": "Bearer " + token}

    def call(self, method, url, body=None, version=None, key=None, want=200):
        headers = dict(self.auth)
        if method == "POST":
            headers["Idempotency-Key"] = str(key or uuid4())
        if version is not None:
            headers["If-Match"] = str(version)
        res = self.c.request(method, url, headers=headers, json=body)
        assert res.status_code == want, res.text
        return res.json() if res.content else None

    def pool(self):
        return self.call("GET", "/safe-to-spend")["pool_paise"]

    def bills(self):
        return m.BillList.model_validate_json(
            self.c.get("/bills", headers=self.auth).content
        ).items

    def spend(self, amount, **kw):
        body = {
            "txn_type": "spend",
            "direction": "debit",
            "amount_paise": amount,
            "merchant": "Landlord",
            "category": "rent",
            "account_last4": None,
            "essential": False,
            "event_time": datetime.now(UTC).isoformat(),
        }
        return self.call("POST", "/captures/manual", {**body, **kw})["transaction"]


@pytest.fixture
def me(client):
    return Person(client)


def bill(name="Phone", amount=50000, due=TODAY, repeats="once"):
    return {
        "name": name,
        "amount_paise": amount,
        "due_date": due.isoformat(),
        "repeats": repeats,
    }


def goal(name="Trip", target=1200000, day=None, aside=100000, saved=0):
    return {
        "name": name,
        "target_paise": target,
        "target_date": day and day.isoformat(),
        "set_aside_per_cycle_paise": aside,
        "saved_paise": saved,
    }


def test_bill_changes_move_the_money_even_after_the_first_payment(me):
    assert me.pool() == 1900000
    me.spend(10000)  # the ledger now has a saved snapshot of its own
    start = me.pool()
    assert start == 1890000
    b = me.call("POST", "/bills", bill(), want=201)
    m.Bill.model_validate_json(json.dumps(b))
    assert (b["status"], me.pool()) == ("due_today", start - 50000)
    b = me.call("PUT", f"/bills/{b['id']}", bill(amount=70000), b["version"])
    assert (b["version"], me.pool()) == (2, start - 70000)
    # After payday it does not touch today's money.
    late = bill(due=TODAY + timedelta(days=11))
    b = me.call("PUT", f"/bills/{b['id']}", late, b["version"])
    assert (b["status"], me.pool()) == ("upcoming", start)
    overdue = bill(due=TODAY - timedelta(days=1))
    b = me.call("PUT", f"/bills/{b['id']}", overdue, b["version"])
    assert (b["status"], me.pool()) == ("overdue", start - 50000)
    me.call("DELETE", f"/bills/{b['id']}", version=b["version"], want=204)
    assert me.pool() == start
    assert [b.name for b in me.bills()] == ["Rent"]


def test_paid_bill_is_counted_once(me):
    before = me.call("GET", "/safe-to-spend")
    rent = me.bills()[0]
    tx = me.spend(800000)
    assert me.pool() == before["pool_paise"] - 800000  # paid, and still owed
    paid = me.call(
        "POST",
        f"/bills/{rent.id}/paid",
        {"paid": True, "transaction_id": tx["id"]},
        rent.version,
    )
    assert paid["status"] == "paid" and paid["transaction_id"] == tx["id"]
    after = me.call("GET", "/safe-to-spend")
    for key in ("pool_paise", "safe_today_paise", "spent_today_paise"):
        assert after[key] == before[key]
    # The payment turns out to be wrong: the bill is owed again.
    me.call("POST", f"/transactions/{tx['id']}/undo", version=tx["version"])
    assert me.bills()[0].status == "upcoming"
    assert me.pool() == before["pool_paise"]


def test_monthly_bill_adds_next_month_once(me):
    b = me.call("POST", "/bills", bill("Gym", repeats="monthly"), want=201)
    url, start = f"/bills/{b['id']}/paid", me.pool()

    def gym():
        return [x for x in me.bills() if x.name == "Gym"]

    yes, no = (
        {"paid": True, "transaction_id": None},
        {"paid": False, "transaction_id": None},
    )
    b = me.call("POST", url, yes, b["version"])
    assert [x.due_date for x in gym()] == [TODAY, month_after(TODAY, TODAY.day)]
    assert me.pool() == start + 50000
    b = me.call("POST", url, no, b["version"])
    assert (b["status"], me.pool()) == ("due_today", start)
    b = me.call("POST", url, yes, b["version"])
    assert len(gym()) == 2


def test_month_ends_and_leap_years():
    assert month_after(date(2027, 1, 31), 31) == date(2027, 2, 28)
    assert month_after(date(2028, 1, 31), 31) == date(2028, 2, 29)
    assert month_after(date(2027, 2, 28), 31) == date(2027, 3, 31)
    assert month_after(date(2027, 12, 31), 31) == date(2028, 1, 31)
    now, first = date(2026, 12, 26), date(2027, 1, 5)
    assert paydays_until(first, now, date(2027, 1, 4)) == 0
    assert paydays_until(first, now, date(2027, 1, 5)) == 1
    assert paydays_until(first, now, date(2027, 12, 26)) == 12
    # Paid on the 31st: February's payday is its last day.
    assert paydays_until(date(2027, 1, 31), now, date(2027, 2, 27)) == 1
    assert paydays_until(date(2027, 1, 31), now, date(2027, 2, 28)) == 2
    # An old payday moves on to the next one, and no payday means monthly from today.
    assert paydays_until(date(2026, 11, 5), now, date(2027, 1, 5)) == 1
    assert paydays_until(None, now, date(2027, 1, 26)) == 1


def test_editing_the_amount_keeps_the_31st(me):
    end = date(TODAY.year + 1, 1, 31)
    b = me.call("POST", "/bills", bill("Loan", due=end, repeats="monthly"), want=201)
    yes = {"paid": True, "transaction_id": None}

    def pay(x):
        me.call("POST", f"/bills/{x.id}/paid", yes, x.version)
        return [y for y in me.bills() if y.name == "Loan"][-1]

    feb = pay(m.Bill.model_validate_json(json.dumps(b)))
    assert feb.due_date == month_after(end, 31)
    body = bill("Loan", 60000, feb.due_date, "monthly")
    me.call("PUT", f"/bills/{feb.id}", body, feb.version)
    feb = [y for y in me.bills() if y.id == feb.id][0]
    assert pay(feb).due_date == date(end.year, 3, 31)


def test_goal_money_and_status(me):
    start = me.pool()
    year = TODAY + timedelta(days=366)
    g = me.call("POST", "/goals", goal(day=year), want=201)
    assert (g["status"], me.pool()) == ("on_track", start - 100000)
    url = f"/goals/{g['id']}"
    cases = [
        (goal(day=year, aside=1000), "behind"),
        (goal(day=year, aside=1000, target=10**12), "not_possible"),
        (goal(day=TODAY), "date_passed"),
        (goal(), "no_date"),
        (goal(day=year, saved=1200000), "done"),
    ]
    for body, status in cases:
        g = me.call("PUT", url, body, g["version"])
        m.Goal.model_validate_json(json.dumps(g))
        assert g["status"] == status
        # Money already saved is outside the balance. A finished goal holds nothing back.
        held = 0 if status == "done" else body["set_aside_per_cycle_paise"]
        assert me.pool() == start - held
        flow = me.call("GET", "/forecast")["base"]["days"][0]
        assert (
            flow["safe_paise"] == me.call("GET", "/safe-to-spend")["safe_today_paise"]
        )
    # One paisa short is not finished, and lowering "saved" holds the money again.
    g = me.call("PUT", url, goal(saved=1199999), g["version"])
    assert (g["status"], me.pool()) == ("no_date", start - 100000)
    me.call("DELETE", url, version=g["version"], want=204)
    assert me.pool() == start


def test_goal_needs_exactly_enough():
    row = {
        "id": uuid4(),
        "version": 1,
        "name": "Fund",
        "target_paise": 1000,
        "target_date": date(2027, 3, 10),
        "allocation_per_cycle_paise": 334,
        "saved_paise": 0,
    }
    p = m.Profile.model_construct(
        next_income_date=date(2027, 1, 5), next_income_paise=None
    )
    g = _goal(row, p, date(2026, 12, 26))
    assert (g.needed_per_cycle_paise, g.status) == (334, "on_track")
    g = _goal({**row, "allocation_per_cycle_paise": 333}, p, date(2026, 12, 26))
    assert g.status == "behind"


def test_other_people_old_versions_and_repeats(client, me):
    other = Person(client)
    b, g = me.bills()[0], me.call("GET", "/goals")["items"][0]
    yes = {"paid": True, "transaction_id": None}
    for args in (
        ("PUT", f"/bills/{b.id}", bill()),
        ("DELETE", f"/bills/{b.id}", None),
        ("POST", f"/bills/{b.id}/paid", yes),
        ("PUT", f"/goals/{g['id']}", goal()),
        ("DELETE", f"/goals/{g['id']}", None),
    ):
        other.call(*args, version=1, want=404)
        me.call(*args, version=9, want=409)
        me.call(*args, want=422)
    assert client.get("/bills").status_code == 401
    tx = other.spend(800000)
    linked = {"paid": True, "transaction_id": tx["id"]}
    me.call("POST", f"/bills/{b.id}/paid", linked, 1, want=404)

    key = uuid4()
    first = me.call("POST", "/bills", bill(), key=key, want=201)
    assert me.call("POST", "/bills", bill(), key=key, want=201) == first
    me.call("POST", "/bills", bill(amount=1), key=key, want=409)
    assert len(me.bills()) == 2
    key = uuid4()
    url = f"/bills/{b.id}/paid"
    assert me.call("POST", url, yes, 1, key) == me.call("POST", url, yes, 1, key)


def test_wrong_payments_and_absurd_values(me):
    rent = me.bills()[0]
    url = f"/bills/{rent.id}/paid"
    income = me.spend(5000, direction="credit", txn_type="income")
    me.call("POST", url, {"paid": True, "transaction_id": income["id"]}, 1, want=422)
    tx = me.spend(800000)
    link = {"paid": True, "transaction_id": tx["id"]}
    me.call("POST", url, link, 1)
    second = me.call("POST", "/bills", bill(), want=201)
    me.call("POST", f"/bills/{second['id']}/paid", link, 1, want=422)
    me.call("POST", url, {"paid": False, "transaction_id": tx["id"]}, 2, want=422)

    start = me.pool()
    for day in (date(1900, 1, 1), date(9999, 12, 31)):
        me.call("POST", "/bills", bill(due=day, repeats="monthly"), want=422)
    # Numbers too large to add up are refused, so the account still opens.
    huge = goal(target=m.MAX_PAISE, aside=m.MAX_PAISE, day=date(9999, 12, 31))
    me.call("POST", "/goals", huge, want=422)
    me.call("POST", "/bills", bill(amount=m.MAX_PAISE), want=422)
    assert me.pool() == start
    assert len(me.call("GET", "/goals")["items"]) == 1
