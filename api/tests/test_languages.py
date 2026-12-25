"""Exercise the wire languages without needing reviewed copy or paid speech."""
import os
from typing import get_args
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from api.db import Settings
from api.main import create_app
from api.speech import SarvamClient, VOICES
from contracts.models import HTTP_STATUS, Language
from services import money

CODES = get_args(Language)


def test_sample_and_error_labels(monkeypatch):
    assert "laptop" in money.SAMPLES
    keys = {"item_" + name for name in money.SAMPLES}
    keys.update("error_" + code.lower() for code in HTTP_STATUS)
    for key in keys:
        row = money.TEXT[key]
        assert row["fields"] == {}
        assert row["en-IN"] and row["hi-IN"]
        monkeypatch.delitem(row, "ta-IN", raising=False)
        assert money.label(key, "ta-IN", "") == row["en-IN"]
    assert money._say("buy_within_today", "hi-IN", item="laptop", price="₹500").count("लैपटॉप") == 1


@pytest.fixture
def translations(monkeypatch):
    text = {
        key: {lang: lang + " " + row["en-IN"] for lang in CODES}
        for key, row in money.TEXT.items()
    }
    text["item_phone"] = {lang: lang + "-device" for lang in CODES}
    text["error_unauthenticated"] = {lang: lang + "-login" for lang in CODES}
    monkeypatch.setattr(money, "TEXT", text)
    return text


def facts(value):
    if isinstance(value, list):
        return [facts(x) for x in value]
    if isinstance(value, dict):
        return {
            k: facts(v) for k, v in value.items()
            if not k.endswith("_text") and k not in ("verdict_id", "as_of")
        }
    return value


def test_all_languages(translations, monkeypatch):
    calls = []

    def fake(self, text, language, *, speaker):
        calls.append((text, language, speaker))
        return None, "SARVAM_UNAVAILABLE"

    monkeypatch.setattr(SarvamClient, "synthesize_speech_safe", fake)
    monkeypatch.setenv("SARVAM_DAILY_CAP_PAISE", "100")
    monkeypatch.delenv("SARVAM_TTS_SPEAKER", raising=False)
    monkeypatch.delenv("SARVAM_TTS_MODEL", raising=False)
    settings = Settings(os.environ["TEST_DATABASE_URL"], demo_limit=100000,
                        speech_user_limit=100, speech_ip_limit=100000)
    assert set(CODES) == set(VOICES) and len(CODES) == 11
    with TestClient(create_app(settings)) as client:
        token = client.post("/demo/session").json()["token"]
        auth = {"Authorization": "Bearer " + token}

        def post(path, **body):
            response = client.post(path, headers={**auth, "Idempotency-Key": str(uuid4())}, json=body)
            assert response.status_code == 200
            return response.json()

        for lang in CODES:
            error = client.get("/safe-to-spend", headers={"Language": lang})
            assert error.json()["error"]["message"] == lang + "-login"
            safe, forecast, leaks, spending = [
                client.get("/" + path, params={"language": lang}, headers=auth).json()
                for path in ("safe-to-spend", "forecast", "leaks", "spending")
            ]
            assert safe["message_text"].startswith(lang)
            assert forecast["message_text"].startswith(lang)
            assert spending["finding_text"].startswith(lang)
            assert leaks["items"] and all(
                row["finding_text"].startswith(lang) and row["next_step_text"].startswith(lang)
                for row in leaks["items"]
            )
            decision = post("/affordability", item="phone", price_paise=2500000,
                            essential=False, language=lang)
            assert lang + "-device" in decision["reply_text"]
            month = int(decision["wait_until"][5:7])
            assert money.MONTHS[lang][month - 1] in decision["reply_text"]
            result = facts([safe, forecast, leaks, spending, decision])
            if lang == "en-IN":
                baseline = result
            assert result == baseline
            post("/speech", verdict_id=decision["verdict_id"], language=lang)
            assert calls[-1] == (decision["reply_text"], lang, VOICES[lang])


def test_partial_translation(translations, monkeypatch):
    from datetime import date

    key = "forecast_low_with_purchase"
    values = dict(item="phone", purchase_date=date(2027, 1, 1), date=date(2027, 1, 4),
                  price="₹10", low="₹20")
    translations[key].pop("ta-IN")
    assert money._say(key, "ta-IN", **values) == money._say(key, "en-IN", **values)
    monkeypatch.delitem(money.MONTHS, "od-IN")
    assert "January" in money._say(key, "od-IN", **values)
    assert money.label("missing", "od-IN", "English") == "English"
