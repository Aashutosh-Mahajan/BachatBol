"""Voice and receipts each have a daily limit, and together they stay inside the shared one."""

import os
from datetime import UTC, datetime, timedelta
from random import randrange
from uuid import uuid4

import pytest

from api.db import Settings, migrate
from api.spend_cap import PostgresSpendCapStore, ScopedSpendCapStore, SpendCapExceededError


@pytest.mark.parametrize("feature", ["voice", "docs"])
def test_network_attempts_share_one_fifth(feature):
    settings = Settings(os.environ["TEST_DATABASE_URL"])
    migrate(settings)
    day = datetime(2100, 1, 1, tzinfo=UTC) + timedelta(days=randrange(300_000))
    scope = feature + ":" + uuid4().hex
    calls = []

    def call(network, amount):
        budget = ScopedSpendCapStore(settings, 500, scope=scope, network=network,
                                     sub_cap_paise=100, clock=lambda: day)
        ticket = budget.reserve(amount, feature)
        calls.append(network)
        budget.release(ticket)

    call("first", 20)
    with pytest.raises(SpendCapExceededError):
        call("first", 1)
    call("second", 20)
    assert calls == ["first", "second"]


def test_voice_and_receipts_share_the_daily_total():
    settings = Settings(os.environ["TEST_DATABASE_URL"])
    migrate(settings)
    # A day nobody else uses, so other tests cannot change the totals.
    day = datetime(2100, 1, 1, tzinfo=UTC) + timedelta(days=randrange(300_000))

    def store(scope, own):
        return ScopedSpendCapStore(settings, 100, scope=scope, sub_cap_paise=own, clock=lambda: day)

    # Own counters: other tests add up the real ones over every day.
    name = uuid4().hex
    voice, receipts = store(name + ":voice", 70), store(name + ":docs", 60)
    voice.reserve(70, purpose="stt")
    with pytest.raises(SpendCapExceededError):
        voice.reserve(1, purpose="stt")  # its own limit
    with pytest.raises(SpendCapExceededError):
        receipts.reserve(31, purpose="document_ai")  # 70 + 31 passes the total
    receipts.reserve(30, purpose="document_ai")  # the refusal above used nothing up
    with pytest.raises(SpendCapExceededError):
        PostgresSpendCapStore(settings, 100, clock=lambda: day).reserve(1, purpose="tts")
