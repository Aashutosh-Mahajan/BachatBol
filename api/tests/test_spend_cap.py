import os
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier

import pytest

from api.db import Settings, migrate

pytest.importorskip("agents.sarvam.spend_cap")


def test_persistent_cap():
    from api.spend_cap import PostgresSpendCapStore, SpendCapExceededError

    settings = Settings(os.environ["TEST_DATABASE_URL"])
    migrate(settings)
    before = datetime(2040, 2, 29, 18, 29, 59, tzinfo=UTC)

    def store(cap=0, now=before):
        return PostgresSpendCapStore(settings, cap, clock=lambda: now)

    with pytest.raises(SpendCapExceededError):
        store().reserve(1, "speech")
    with pytest.raises(ValueError):
        store(10).reserve(True, "speech")
    base = store().spent_today_paise()
    barrier = Barrier(2)

    def compete(_):
        worker = store(base + 10)
        barrier.wait(timeout=5)
        try:
            return worker.reserve(10, "speech")
        except SpendCapExceededError:
            return None

    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(compete, range(2)))
    assert results.count(None) == 1
    winner = next(r for r in results if r)
    assert winner.day_ist == "2040-02-29"
    assert store().spent_today_paise() == base + 10
    tomorrow = store(10, before + timedelta(seconds=1))
    assert tomorrow.spent_today_paise() == 0
    tomorrow.settle(winner, 4)
    tomorrow.release(winner)
    assert store().spent_today_paise() == base + 4
    assert tomorrow.spent_today_paise() == 0
    other = tomorrow.reserve(10, "speech")
    tomorrow.release(other)
    tomorrow.release(other)
    assert tomorrow.spent_today_paise() == 0
