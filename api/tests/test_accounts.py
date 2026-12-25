import os
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from uuid import uuid4

from fastapi.testclient import TestClient
from psycopg import sql

from api.db import Settings, set_owner
from api.main import create_app


def test_accounts():
    settings = Settings(os.environ["TEST_DATABASE_URL"])
    with TestClient(create_app(settings), client=(str(uuid4()), 54321)) as c:

        def create():
            res = c.post("/account")
            assert res.status_code == 200 and res.headers["cache-control"] == "no-store"
            data = res.json()
            assert data["is_demo"] is False and "cannot recover" in data["warning"]
            assert len(data["token"]) >= 43
            return {"Authorization": "Bearer " + data["token"]}

        a, b = create(), create()
        assert a != b

        def post(url, body):
            return c.post(
                url, headers={**a, "Idempotency-Key": str(uuid4())}, json=body
            )

        assert c.delete("/account").status_code == 401
        safe = c.get("/safe-to-spend", headers=a).json()
        assert set(safe["missing"]) == {"balance", "next_income_date"}
        price = {
            "item": "Tea",
            "price_paise": 100,
            "essential": False,
            "language": "en-IN",
        }
        assert post("/affordability", price).json()["verdict"] == "ASK"
        profile = c.get("/profile", headers=a).json()
        now = datetime.now(UTC)
        profile.update(
            balance_paise=100000,
            balance_as_of=(now - timedelta(minutes=2)).isoformat(),
            next_income_date=(now.date() + timedelta(days=10)).isoformat(),
            next_income_paise=200000,
            income_confirmed=True,
            daily_essentials_paise=100,
        )
        assert c.put("/profile", headers=a, json=profile).status_code == 200
        assert c.get("/profile", headers=b).json()["balance_paise"] is None
        assert post("/affordability", price).json()["verdict"] == "BUY"
        tx = post(
            "/captures/manual",
            {
                "txn_type": "spend",
                "direction": "debit",
                "amount_paise": 100,
                "merchant": "Tea",
                "category": None,
                "essential": False,
                "account_last4": None,
                "event_time": now.isoformat(),
            },
        ).json()["transaction"]
        assert not tx["is_demo"]
        assert c.get("/transactions/" + tx["id"], headers=b).status_code == 404
        assert (
            post(
                "/consents",
                {
                    "purpose": "notification_capture",
                    "granted": True,
                    "policy_version": "v1",
                    "language": "en-IN",
                },
            ).status_code
            == 204
        )
        with settings.connect() as db:
            digest = sha256(a["Authorization"].split()[1].encode()).digest()
            db.execute("SELECT set_config('app.token_hash',%s,true)", (digest.hex(),))
            owner, stored = db.execute(
                "SELECT user_id,token_hash FROM sessions"
            ).fetchone()
            assert stored == digest
            scope = "speech:user:" + str(owner)
            db.execute("INSERT INTO quota VALUES (%s,now(),1)", (scope,))
        assert c.delete("/account", headers=a).status_code == 204
        assert c.get("/profile", headers=a).status_code == 401
        assert c.delete("/account", headers=a).status_code == 401
        assert c.get("/profile", headers=b).status_code == 200
        with settings.connect() as db:
            set_owner(db, owner)
            assert not db.execute("SELECT 1 FROM users").fetchone()
            assert not db.execute(
                "SELECT 1 FROM quota WHERE scope=%s", (scope,)
            ).fetchone()
            tables = db.execute(
                "SELECT table_name FROM information_schema.columns WHERE table_schema='public' AND column_name='user_id'"
            ).fetchall()
            assert len(tables) >= 14
            for (name,) in tables:
                assert not db.execute(
                    sql.SQL("SELECT 1 FROM {}").format(sql.Identifier(name))
                ).fetchone(), name
        for _ in range(3):
            create()
        assert c.post("/account").status_code == 429
        assert c.post("/demo/session").json()["is_demo"] is True
