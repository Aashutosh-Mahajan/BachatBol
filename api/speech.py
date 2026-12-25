"""Speak only a stored, owner-scoped solver line. Never send arbitrary input."""

import os
from datetime import UTC, datetime

from agents.sarvam import SarvamClient
from contracts import models as m
from services.money import SAMPLES, label

from .hosting import visitor
from .spend_cap import PostgresSpendCapStore
from .store import required

# Bulbul v4 Flash personas. Odia uses od-IN on REST but _or_ in the voice ID.
# https://docs.sarvam.ai/api/api-guides-tutorials/text-to-speech/voices
VOICES = {
    # Preserve the deployed client default for English and Hindi.
    "bn-IN": "arnab_bn_conversation", "ta-IN": "gokul_ta_narration",
    "te-IN": "kavitha_te_conversation", "kn-IN": "sahana_kn_customer",
    "ml-IN": "sreejith_ml_customer", "mr-IN": "neha_mr_narration",
    "gu-IN": "pooja_gu_customer", "pa-IN": "anand_pa_customer",
    "od-IN": "ipsita_or_customer",
}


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
    generic = body.model_copy(update={"item": label("spoken_item", body.language, "This item")})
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


def say(
    request,
    t,
    *,
    shown,
    spoken,
    language,
    verify_status,
    demo_needs_consent=False,
):
    """Speak a stored line, sharing consent, hourly limits and the daily cap. Never raises for audio."""
    from hashlib import sha256

    demo, consent = t.db.execute(
        """SELECT is_demo,
        EXISTS(SELECT 1 FROM consents WHERE user_id=u.id AND purpose='sarvam_text' AND revoked_at IS NULL)
        FROM users u WHERE id=%s""",
        (t.user_id,),
    ).fetchone()

    def reply(error, audio=None):
        return m.SpeechResponse(
            text=shown,
            language=language,
            audio_url=audio,
            audio_error=error,
            is_recorded=False,
            verify_status=verify_status,
        )

    if not consent and (not demo or demo_needs_consent):
        return reply("CONSENT_REQUIRED")
    if not spoken or len(spoken) > 600:
        return reply("SARVAM_UNAVAILABLE")
    cap = int(os.getenv("SARVAM_DAILY_CAP_PAISE", "0"))
    if cap <= 0:
        return reply("SPEND_CAP_REACHED")
    ip = visitor(request)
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
    budget = PostgresSpendCapStore(
        settings, cap, speech_network=sha256(ip.encode()).hexdigest()
    )
    with SarvamClient(spend_cap=budget) as client:
        speaker = None
        if (
            os.getenv("SARVAM_TTS_MODEL", "bulbul:v4-flash") == "bulbul:v4-flash"
            and not os.getenv("SARVAM_TTS_SPEAKER")
        ):
            speaker = VOICES.get(language)
        audio, error = client.synthesize_speech_safe(spoken, language, speaker=speaker)
    if not audio:
        return reply(error or "SARVAM_UNAVAILABLE")
    mime = "audio/wav" if audio.audio_bytes.startswith(b"RIFF") else "audio/mpeg"
    return reply(None, f"data:{mime};base64,{audio.audio_base64}")


def speak(request, t, body):
    saved = required(
        t.db.execute(
            "SELECT result FROM verdicts WHERE id=%s AND user_id=%s",
            (body.verdict_id, t.user_id),
        ).fetchone()
    )[0]
    language = saved.get("language", saved.get("request", {}).get("language", "en-IN"))
    spoken = saved.get("spoken") if body.language == language else None
    return say(
        request,
        t,
        # Same text as before this was shared: the spoken line when there is one.
        shown=saved.get("spoken") or saved["response"]["reply_text"],
        spoken=spoken,
        language=language,
        verify_status=saved["response"]["verify_status"],
    )
