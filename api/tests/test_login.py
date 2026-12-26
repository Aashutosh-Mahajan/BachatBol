import logging
import os
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from api.db import Settings, migrate
from api.login import hash_password
from api.main import create_app

PASSWORD = "made-up-for-tests"


@pytest.fixture
def emails(monkeypatch):
    names = [f"{uuid4().hex}@example.test" for _ in range(2)]
    monkeypatch.setenv("LOGIN_EMAILS", f" {names[0].upper()} , {names[1]},")
    monkeypatch.setenv("LOGIN_PASSWORD_HASH", hash_password(PASSWORD))
    return names


@pytest.fixture
def settings():
    config = Settings(os.environ["TEST_DATABASE_URL"])
    migrate(config)
    return config


def client(settings):
    return TestClient(create_app(settings), client=(uuid4().hex, 1))


def sign_in(c, email, password=PASSWORD):
    return c.post("/account/login", json={"email": email, "password": password})


def auth(reply):
    return {"Authorization": "Bearer " + reply.json()["token"]}


def goal(c, headers, name):
    body = {"name": name, "target_paise": 100000, "target_date": None, "set_aside_per_cycle_paise": 1000, "saved_paise": 0}
    made = c.post("/goals", json=body, headers={**headers, "Idempotency-Key": str(uuid4())})
    assert made.status_code == 201, made.text


def names(c, headers):
    return [g["name"] for g in c.get("/goals", headers=headers).json()["items"]]


def test_data_is_kept_and_separate(settings, emails):
    with client(settings) as c:
        first = sign_in(c, emails[0])
        assert first.status_code == 200 and first.headers["cache-control"] == "no-store"
        assert first.json()["is_demo"] is False
        goal(c, auth(first), "Cycle")
        again = sign_in(c, " " + emails[0].upper())
        assert again.json()["account_id"] == first.json()["account_id"]
        assert again.json()["token"] != first.json()["token"]
        # Both devices stay signed in and see the same data.
        assert names(c, auth(first)) == names(c, auth(again)) == ["Cycle"]
        other = sign_in(c, emails[1])
        assert other.json()["account_id"] != first.json()["account_id"]
        assert names(c, auth(other)) == []


def test_two_first_sign_ins_make_one_account(settings, emails):
    with client(settings) as c, ThreadPoolExecutor(6) as pool:
        replies = list(pool.map(lambda _: sign_in(c, emails[0]), range(6)))
    assert [r.status_code for r in replies] == [200] * 6
    assert len({r.json()["account_id"] for r in replies}) == 1


def test_wrong_details_look_the_same_and_are_limited(settings, emails, caplog):
    caplog.set_level(logging.INFO)
    with client(settings) as c:
        replies = [sign_in(c, emails[0], "wrong-secret"), sign_in(c, "nobody@example.test")]
        assert [r.status_code for r in replies] == [401, 401]
        assert len({r.json()["error"]["message"] for r in replies}) == 1
        for _ in range(8):
            assert sign_in(c, emails[0], "wrong-secret").status_code == 401
        blocked = sign_in(c, emails[0])
        assert blocked.status_code == 429 and blocked.headers["retry-after"] == "3600"
    with client(settings) as elsewhere:
        assert sign_in(elsewhere, emails[0]).status_code == 200
        bad = elsewhere.post("/account/login", json={"email": emails[0], "password": 5, "x": "leak-me"})
        assert bad.status_code == 422 and "leak-me" not in bad.text
    assert "wrong-secret" not in caplog.text and PASSWORD not in caplog.text


@pytest.mark.parametrize("missing", ["LOGIN_EMAILS", "LOGIN_PASSWORD_HASH"])
def test_off_without_settings(settings, emails, monkeypatch, missing):
    monkeypatch.delenv(missing)
    with client(settings) as c:
        assert sign_in(c, emails[0]).status_code == 404


def test_deleting_the_account_starts_a_new_one(settings, emails):
    with client(settings) as c:
        first = sign_in(c, emails[0])
        assert c.delete("/account", headers=auth(first)).status_code == 204
        assert c.get("/profile", headers=auth(first)).status_code == 401
        second = sign_in(c, emails[0])
        assert second.json()["account_id"] != first.json()["account_id"]


def test_logins_are_hidden_without_the_exact_address(settings, emails):
    with client(settings) as c:
        sign_in(c, emails[0])
    with settings.connect() as db:
        assert db.execute("SELECT * FROM logins").fetchall() == []
