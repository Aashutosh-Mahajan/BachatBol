"""Speak only a stored, owner-scoped solver line. Never send arbitrary input."""

import json
import os
from datetime import UTC, datetime
from pathlib import Path

from agents.sarvam import SarvamClient
from contracts import models as m

from .spend_cap import PostgresSpendCapStore
from .store import required

ITEM = json.loads(
    Path(m.__file__).with_name("sentences.json").read_text(encoding="utf8")
)["sentences"]["spoken_item"]
SAMPLES = {"headphones", "phone", "groceries", "scooter"}


def render_verdict(store, body):
    now = datetime.now(UTC)

    def render(payload):
        return m.AffordabilityResponse.model_validate(
            store.call("affordability", payload, read_only=True, at=now)
        )

    result = render(body)
    if body.item in SAMPLES:
        return result, result.reply_text
    # Render with a fixed item instead of replacing substrings in formatted money.
    generic = body.model_copy(update={"item": ITEM.get(body.language, ITEM["en-IN"])})
    return result, render(generic).reply_text


def allow_request(db, scope, limit):
    if limit <= 0:
        return False
    return (
        db.execute(
            """INSERT INTO quota(scope,bucket,used)
        VALUES (%s,date_trunc('hour',now() AT TIME ZONE 'UTC') AT TIME ZONE 'UTC',1)
        ON CONFLICT(scope,bucket) DO UPDATE SET used=quota.used+1
        WHERE quota.used < %s RETURNING used""",
            (scope, limit),
        ).fetchone()
        is not None
    )


def speak(request, t, body):
    from hashlib import sha256

    saved, demo, consent = required(
        t.db.execute(
            """SELECT v.result,u.is_demo,
        EXISTS(SELECT 1 FROM consents WHERE user_id=u.id AND purpose='sarvam_text' AND revoked_at IS NULL)
        FROM verdicts v JOIN users u ON v.user_id=u.id WHERE v.id=%s AND v.user_id=%s""",
            (body.verdict_id, t.user_id),
        ).fetchone()
    )
    language = saved.get("language", saved.get("request", {}).get("language", "en-IN"))
    text = saved.get("spoken") or saved["response"]["reply_text"]

    def reply(error, audio=None):
        return m.SpeechResponse(
            text=text,
            language=language,
            audio_url=audio,
            audio_error=error,
            is_recorded=False,
            verify_status=saved["response"]["verify_status"],
        )

    if not demo and not consent:
        return reply("CONSENT_REQUIRED")
    if not saved.get("spoken") or body.language != language or len(text) > 600:
        return reply("SARVAM_UNAVAILABLE")
    cap = int(os.getenv("SARVAM_DAILY_CAP_PAISE", "0"))
    if cap <= 0:
        return reply("SPEND_CAP_REACHED")
    ip = request.client.host if request.client else "unknown"
    # Release shared quota row locks before provider I/O. A failed request
    # still consumes an attempt, independently of its replay transaction.
    settings = request.app.state.settings
    with settings.connect() as quota_db:
        if not allow_request(
            quota_db, "speech:user:" + str(t.user_id), settings.speech_user_limit
        ) or not allow_request(
            quota_db,
            "speech:ip:" + sha256(ip.encode()).hexdigest(),
            settings.speech_ip_limit,
        ):
            return reply("RATE_LIMITED")
    budget = PostgresSpendCapStore(request.app.state.settings, cap)
    with SarvamClient(spend_cap=budget) as client:
        audio, error = client.synthesize_speech_safe(text, language)
    if not audio:
        return reply(error or "SARVAM_UNAVAILABLE")
    mime = "audio/wav" if audio.audio_bytes.startswith(b"RIFF") else "audio/mpeg"
    return reply(None, f"data:{mime};base64,{audio.audio_base64}")
