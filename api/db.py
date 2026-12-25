import os
from dataclasses import dataclass, field
from hashlib import sha256
from pathlib import Path
from uuid import UUID

import psycopg


@dataclass(frozen=True)
class Settings:
    database_url: str = field(repr=False)
    static_dir: Path | None = None
    demo_limit: int = 100
    speech_ip_limit: int = 60
    speech_user_limit: int = 5
    account_limit: int = 30
    agent_user_limit: int = 20
    agent_ip_limit: int = 300
    accounts_daily: int = 1000

    @classmethod
    def from_env(cls):
        static = os.getenv("STATIC_DIR")
        return cls(
            os.environ["DATABASE_URL"],
            Path(static) if static else None,
            int(os.getenv("DEMO_SESSIONS_PER_HOUR", cls.demo_limit)),
            int(os.getenv("SPEECH_PER_IP_PER_HOUR", cls.speech_ip_limit)),
            int(os.getenv("SPEECH_PER_USER_PER_HOUR", cls.speech_user_limit)),
            int(os.getenv("ACCOUNTS_PER_HOUR", cls.account_limit)),
            int(os.getenv("AGENTS_PER_USER_PER_HOUR", cls.agent_user_limit)),
            int(os.getenv("AGENTS_PER_IP_PER_HOUR", cls.agent_ip_limit)),
            int(os.getenv("ACCOUNTS_PER_DAY", cls.accounts_daily)),
        )

    def connect(self):
        # Bound connection setup and SQL (including waits for row locks).
        options = psycopg.conninfo.conninfo_to_dict(self.database_url).get("options", "")
        return psycopg.connect(
            self.database_url,
            connect_timeout=3,
            options=f"{options} -c statement_timeout=5000".strip(),
        )


def migrate(settings: Settings):
    with settings.connect() as db:
        db.execute("SELECT pg_advisory_xact_lock(372011427)")
        if db.execute(
            "SELECT rolsuper OR rolbypassrls FROM pg_roles WHERE rolname=current_user"
        ).fetchone()[0]:
            raise RuntimeError("Use a non-superuser database role without BYPASSRLS")
        db.execute("""CREATE TABLE IF NOT EXISTS api_migrations (
            name text PRIMARY KEY, checksum text NOT NULL, applied_at timestamptz DEFAULT now()
        )""")
        for path in sorted(Path(__file__).with_name("migrations").glob("*.sql")):
            script = path.read_text(encoding="utf8")
            checksum = sha256(script.encode()).hexdigest()
            row = db.execute(
                "SELECT checksum FROM api_migrations WHERE name=%s", (path.name,)
            ).fetchone()
            if row is None:
                db.execute(script)
                db.execute(
                    "INSERT INTO api_migrations(name,checksum) VALUES (%s,%s)",
                    (path.name, checksum),
                )
            elif row[0] != checksum:
                raise RuntimeError(f"Migration changed after application: {path.name}")


def set_owner(db: psycopg.Connection, owner: UUID):
    db.execute("SELECT set_config('app.user_id',%s,true)", (str(owner),))
