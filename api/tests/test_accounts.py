import os
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from psycopg import sql

from api.db import Settings, set_owner
from api.main import create_app


def test_accounts():
    settings = Settings(os.environ["TEST_DATABASE_URL"], account_limit=5)
    with TestClient(create_app(settings), client=(str(uuid4()), 54321)) as c:
        ids = []

        def create():
            res = c.post("/account")
            assert res.status_code == 200 and res.headers["cache-control"] == "no-store"
            data = res.json()
            assert data["is_demo"] is False and "cannot recover" in data["warning"]
            assert set(data) == {"token", "account_id", "warning", "is_demo"}
            identifier = UUID(data["account_id"])
            assert identifier.version == 4 and identifier not in ids
            ids.append(identifier)
            assert len(data["token"]) >= 43
            return {"Authorization": "Bearer " + data["token"]}

        a, b = create(), create()
        assert a != b
        assert c.post("/account/recovery-code", headers=a).status_code == 200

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
            set_owner(db, owner)
            assert db.execute("SELECT id FROM accounts").fetchone()[0] == ids[0]
            # Populate relational tables alongside the active JSON ledger snapshot.
            db.execute("""INSERT INTO transactions(user_id,account_id,amount_paise,txn_type,direction,status,event_time)
                SELECT user_id,id,100,'spend','debit','success',now() FROM accounts""")
            db.execute("""INSERT INTO evidence(user_id,capture_id,transaction_id,source,event_time)
                SELECT c.user_id,c.id,t.id,'manual',now() FROM captures c CROSS JOIN transactions t""")
            db.execute(
                "INSERT INTO audit(user_id,transaction_id,version,before_json) SELECT user_id,id,1,'{}' FROM transactions"
            )
            db.execute(
                "INSERT INTO drafts(user_id,capture_id,proposed,reason) SELECT user_id,id,'{}','test' FROM captures"
            )
            db.execute(
                "INSERT INTO jobs(user_id,capture_id,state) SELECT user_id,id,'queued' FROM captures"
            )
            db.execute(
                "INSERT INTO bills(user_id,amount_paise,due_date) VALUES (%s,100,current_date)",
                (owner,),
            )
            db.execute(
                "INSERT INTO goals(user_id,allocation_per_cycle_paise) VALUES (%s,100)",
                (owner,),
            )
            db.execute(
                "INSERT INTO merchant_rules(user_id,match_key,category) VALUES (%s,'tea','food')",
                (owner,),
            )
            db.execute(
                "INSERT INTO agent_answers(id,user_id,key,request_hash) VALUES (gen_random_uuid(),%s,gen_random_uuid(),'')",
                (owner,),
            )
            db.execute(
                "INSERT INTO logins(email,user_id) VALUES (gen_random_uuid()::text,%s)",
                (owner,),
            )
            db.execute(
                """INSERT INTO calls(id,user_id,pass_hash,language,reservation,reserved_day,reserved_paise)
                VALUES (gen_random_uuid(),%s,sha256(gen_random_uuid()::text::bytea),'en-IN','r','2026-12-27',0)""",
                (owner,),
            )
            thread = f"{owner}:paused"
            db.execute(
                "INSERT INTO checkpoints(thread_id,checkpoint_id,checkpoint) VALUES (%s,'1','{}')", (thread,)
            )
            db.execute(
                "INSERT INTO checkpoint_blobs(thread_id,channel,version,type) VALUES (%s,'c','1','empty')", (thread,)
            )
            db.execute(
                """INSERT INTO checkpoint_writes(thread_id,checkpoint_id,task_id,idx,channel,blob)
                VALUES (%s,'1','t',0,'c','')""",
                (thread,),
            )
            tables = db.execute(
                "SELECT table_name FROM information_schema.columns WHERE table_schema='public' AND column_name='user_id'"
            ).fetchall()
            for (name,) in tables:
                assert db.execute(
                    sql.SQL("SELECT 1 FROM {}").format(sql.Identifier(name))
                ).fetchone(), name
            scopes = [
                f"{name}:user:{owner}"
                for name in ("speech", "agents", "recovery", "voice", "docs")
            ]
            for scope in scopes:
                db.execute("INSERT INTO quota VALUES (%s,now(),1)", (scope,))
        assert c.delete(f"/account?account_id={ids[1]}", headers=a).status_code == 204
        assert c.get("/profile", headers=a).status_code == 401
        assert c.delete("/account", headers=a).status_code == 401
        assert c.get("/profile", headers=b).status_code == 200
        with settings.connect() as db:
            set_owner(db, owner)
            assert not db.execute("SELECT 1 FROM users").fetchone()
            assert not db.execute(
                "SELECT 1 FROM quota WHERE scope=ANY(%s)", (scopes,)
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
        demo = c.post("/demo/session").json()
        assert demo["is_demo"] is True
        auth = {"Authorization": "Bearer " + demo["token"]}
        assert c.delete("/account", headers=auth).status_code == 204
        assert c.get("/profile", headers=auth).status_code == 401
        assert c.get("/profile", headers=b).status_code == 200


def test_delete_blocks_late_write(monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event
    from time import monotonic, sleep

    import psycopg

    settings = Settings(os.environ["TEST_DATABASE_URL"])
    deleted, release = Event(), Event()
    execute = psycopg.Connection.execute
    deleting = []

    def hold_delete(db, query, *args, **kwargs):
        result = execute(db, query, *args, **kwargs)
        if isinstance(query, str) and query.startswith("DELETE FROM users"):
            deleting.append((db.info.backend_pid, args[0][0]))
            deleted.set()
            assert release.wait(10)
        return result

    with (
        TestClient(
            create_app(settings),
            client=(str(uuid4()), 54321),
            raise_server_exceptions=False,
        ) as c,
        ThreadPoolExecutor(2) as pool,
    ):
        auth = {"Authorization": "Bearer " + c.post("/account").json()["token"]}
        monkeypatch.setattr(psycopg.Connection, "execute", hold_delete)
        removal = pool.submit(c.delete, "/account", headers=auth)
        try:
            assert deleted.wait(5)
            pid, owner = deleting[0]
            write = pool.submit(
                c.post,
                "/consents",
                headers={**auth, "Idempotency-Key": str(uuid4())},
                json={
                    "purpose": "notification_capture",
                    "granted": True,
                    "policy_version": "1",
                    "language": "en-IN",
                },
            )
            with settings.connect() as db:
                db.autocommit = True  # Refresh pg_stat_activity on each poll.
                deadline = monotonic() + 5
                while not db.execute(
                    "SELECT 1 FROM pg_stat_activity WHERE %s = ANY(pg_blocking_pids(pid))",
                    (pid,),
                ).fetchone():
                    assert monotonic() < deadline
                    sleep(0.02)
        finally:
            release.set()
        assert removal.result().status_code == 204
        assert write.result().status_code == 401
        with settings.connect() as db:
            set_owner(db, owner)
            assert not db.execute("SELECT 1 FROM requests").fetchone()
            assert not db.execute("SELECT 1 FROM consents").fetchone()
