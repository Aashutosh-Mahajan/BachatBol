"""Reclaim expired data in small transactions on active instances."""

import logging

import psycopg

from .db import set_owner


def cleanup(settings, batch=10):
    with settings.connect() as db:
        db.execute("SET LOCAL idle_in_transaction_session_timeout = '5s'")
        if not db.execute("SELECT pg_try_advisory_xact_lock(480024)").fetchone()[0]:
            return
        db.execute("SET LOCAL lock_timeout = '250ms'")
        db.execute("SET LOCAL app.cleanup = 'on'")
        # Even the longest quota window (an IST day) has ended after 48h.
        db.execute(
            """WITH stale AS (
                SELECT scope,bucket FROM quota
                WHERE bucket < now() - interval '48 hours'
                ORDER BY bucket LIMIT 100 FOR UPDATE SKIP LOCKED
            )
            DELETE FROM quota q USING stale s
            WHERE q.scope=s.scope AND q.bucket=s.bucket"""
        )
        for table in ("checkpoints", "checkpoint_blobs", "checkpoint_writes", "calls"):
            db.execute(
                f"DELETE FROM {table} WHERE created_at <= now() - interval '24 hours'"
            )
        expired = db.execute(
            """SELECT id FROM users WHERE is_demo AND expires_at <= now()
            ORDER BY expires_at LIMIT %s""",
            (batch,),
        ).fetchall()
        for (owner,) in expired:
            set_owner(db, owner)
            if db.execute(
                """DELETE FROM users WHERE id=%s AND is_demo AND expires_at <= now()
                RETURNING id""",
                (owner,),
            ).fetchone():
                db.execute(
                    "DELETE FROM quota WHERE scope=ANY(%s)",
                    ([f"{kind}:user:{owner}" for kind in ("agents", "speech", "calls")],),
                )
        clips = db.execute(
            """SELECT user_id,key FROM requests WHERE saved_at <= now() - interval '24 hours'
            AND response->>'audio_url' IS NOT NULL ORDER BY saved_at LIMIT %s""",
            (batch,),
        ).fetchall()
        for owner, key in clips:
            set_owner(db, owner)
            # Preserve replay identity and text so retries cannot trigger a second charge.
            db.execute(
                """UPDATE requests SET response=response ||
                '{"audio_url":null,"audio_error":"SARVAM_UNAVAILABLE","is_recorded":false}'::jsonb
                WHERE user_id=%s AND key=%s AND saved_at <= now() - interval '24 hours'
                AND response->>'audio_url' IS NOT NULL""",
                (owner, key),
            )


def best_effort_cleanup(settings):
    try:
        cleanup(settings)
    except psycopg.Error:
        logging.getLogger("uvicorn.error").warning("Deferred database cleanup")
