"""Voice evaluation runner for evals/files/voice_lines.json through POST /captures/voice.

Default mode uses `api.voice.voice_router` with an in-memory DB shim, silent 1s WAV
clips, and a FAKE processor powered by `agents.voice.parse_spoken_expenses` (zero
Sarvam calls).

Real mode (`--real`) runs recorded clips from `--clips-dir` through the full FastAPI
app (`api.main.create_app()`) on Postgres. Requires `--approve-real-sarvam`,
`--max-paise <int>`, `--clips-dir <dir>`, and `SARVAM_API_KEY`.

Privacy: never prints the API key, audio bytes, or transcript text.
"""
from __future__ import annotations

import argparse
from collections import Counter
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
import io
import json
import os
from pathlib import Path
import sys
from typing import Any, Optional
from uuid import uuid4
import wave

BASE_DIR = Path(__file__).resolve().parent
REPO_ROOT = BASE_DIR.parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient

from agents.voice import parse_spoken_expenses
from api.errors import ApiError
from api.session import Tenant, current_tenant
from api.voice import voice_router

EST_VOICE_COST_PAISE_PER_CLIP = 50  # Conservative ~10s Saaras clip estimate (Rs 0.50)
_CLIP_EXTS = (".wav", ".webm", ".m4a", ".ogg", ".opus", ".mp3", ".flac", ".aac")
_MIME_BY_EXT = {
    ".wav": "audio/wav",
    ".webm": "audio/webm",
    ".m4a": "audio/mp4",
    ".ogg": "audio/ogg",
    ".opus": "audio/opus",
    ".mp3": "audio/mpeg",
    ".flac": "audio/flac",
    ".aac": "audio/aac",
}


def _silent_wav_bytes(duration_ms: int = 1000, sample_rate: int = 16000) -> bytes:
    buf = io.BytesIO()
    n_frames = int(sample_rate * duration_ms / 1000)
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(b"\x00\x00" * n_frames)
    return buf.getvalue()


@dataclass
class _FakeResult:
    row: Any = None
    rows: list[Any] | None = None

    def fetchone(self) -> Any:
        return self.row

    def fetchall(self) -> list[Any]:
        return self.rows if self.rows is not None else []


class _FakeDBCursor:
    def __init__(self, row: dict[str, Any]) -> None:
        self._row = row

    def execute(self, sql: str, params: tuple[Any, ...] = ()) -> _FakeResult:
        _ = (sql, params)
        return _FakeResult(row=self._row)


class _FakeDB:
    def __init__(self) -> None:
        self.requests: dict[tuple[str, str], tuple[bytes, Optional[int], Optional[dict[str, Any]]]] = {}
        self.snapshot: dict[str, Any] = {}

    def execute(self, sql: str, params: tuple[Any, ...] = ()) -> _FakeResult:
        s = " ".join(sql.split()).upper()
        if "SELECT LEDGER_SNAPSHOT FROM ACCOUNTS" in s:
            return _FakeResult(row=(self.snapshot,))
        if "SELECT PG_ADVISORY_XACT_LOCK" in s or "SELECT ID FROM ACCOUNTS WHERE USER_ID" in s:
            return _FakeResult(row=(1,))
        if "INSERT INTO QUOTA" in s:
            return _FakeResult(row=(1,))
        if "SELECT SET_CONFIG" in s:
            return _FakeResult(row=("ok",))
        if "FROM CONSENTS" in s:
            return _FakeResult(row=(True,))
        if "SELECT REQUEST_HASH" in s and "FROM REQUESTS" in s:
            return _FakeResult(row=self.requests.get((str(params[0]), str(params[1]))))
        if "SELECT 1 FROM REQUESTS" in s:
            return _FakeResult(row=(1,))
        if "SELECT ID FROM USERS" in s:
            return _FakeResult(row=(params[0],))
        if s.startswith("INSERT INTO REQUESTS"):
            if len(params) == 3:
                self.requests[(str(params[0]), str(params[1]))] = (bytes(params[2]), None, None)
            elif len(params) == 4:
                raw = params[3].obj if hasattr(params[3], "obj") else params[3]
                self.requests[(str(params[0]), str(params[1]))] = (bytes(params[2]), 202, raw)
            return _FakeResult()
        if s.startswith("UPDATE REQUESTS"):
            raw = params[0].obj if hasattr(params[0], "obj") else params[0]
            key = (str(params[1]), str(params[2]))
            req_hash = self.requests[key][0] if key in self.requests else b""
            self.requests[key] = (req_hash, 202, raw)
            return _FakeResult()
        if s.startswith("DELETE FROM REQUESTS"):
            self.requests.pop((str(params[0]), str(params[1])), None)
            return _FakeResult()
        if s.startswith("UPDATE ACCOUNTS SET LEDGER_SNAPSHOT"):
            self.snapshot = params[0].obj if hasattr(params[0], "obj") else params[0]
            return _FakeResult()
        return _FakeResult()

    def commit(self) -> None:
        return None

    @contextmanager
    def cursor(self, row_factory=None):
        _ = row_factory
        yield _FakeDBCursor({
            "balance_paise": 0,
            "balance_as_of": None,
            "next_income_date": None,
            "next_income_paise": None,
            "income_confirmed": False,
            "daily_essentials_paise": None,
            "buffer_paise": 0,
            "language": "en-IN",
        })


class _FakeQuotaSettings:
    @contextmanager
    def connect(self):
        yield _FakeDB()


def _filter_lines(lines: list[dict[str, Any]], only_args: list[str]) -> list[dict[str, Any]]:
    if not only_args:
        return lines
    wanted = [tok.strip() for raw in only_args for tok in raw.split(",") if tok.strip()]
    by_id = {x["id"]: x for x in lines}
    unknown = [wid for wid in wanted if wid not in by_id]
    if unknown:
        raise ValueError(f"Unknown voice line id(s): {', '.join(unknown)}")
    return [by_id[wid] for wid in wanted]


def _find_clip(clips_dir: Path, line_id: str) -> Optional[Path]:
    for ext in _CLIP_EXTS:
        p = clips_dir / f"{line_id}{ext}"
        if p.exists():
            return p
    return None


def main() -> int:
    parser = argparse.ArgumentParser(description="Run BachatBol voice eval lines via POST /captures/voice.")
    parser.add_argument("--lines", default=str(BASE_DIR / "voice_lines.json"))
    parser.add_argument("--clips-dir", default="", help="Directory of recorded <id>.<ext> audio clips.")
    parser.add_argument("--only", action="append", default=[], help="Comma-separated voice line IDs.")
    parser.add_argument("--max-paise", type=int, default=None, help="Hard spend cap in paise (required with --real).")
    parser.add_argument("--real", action="store_true", help="Use real Sarvam Saaras via full app.")
    parser.add_argument("--approve-real-sarvam", action="store_true", help="Confirm both people approved the budget.")
    args = parser.parse_args()

    spec = json.loads(Path(args.lines).read_text(encoding="utf-8"))
    try:
        lines = _filter_lines(spec["lines"], args.only)
    except ValueError as exc:
        print(f"ERROR: {exc}")
        return 2

    est_total = len(lines) * EST_VOICE_COST_PAISE_PER_CLIP
    print("=== Estimated Real Sarvam Saaras Cost ===")
    print(f"  Lines selected: {len(lines)} x {EST_VOICE_COST_PAISE_PER_CLIP} paise = {est_total} paise (Rs {est_total / 100:.2f})")
    if args.max_paise is not None:
        print(f"  ENFORCED --max-paise LIMIT: {args.max_paise} paise (Rs {args.max_paise / 100:.2f})")
    print()

    if args.real:
        if args.max_paise is None or args.max_paise <= 0:
            print("REFUSED: --max-paise <positive int> is required with --real.")
            return 2
        if not args.approve_real_sarvam or not os.getenv("SARVAM_API_KEY"):
            print("REFUSED: --real requires both --approve-real-sarvam and SARVAM_API_KEY after human budget approval.")
            return 2
        if not args.clips_dir or not Path(args.clips_dir).is_dir():
            print("REFUSED: --clips-dir with recorded audio clips is required with --real.")
            return 2

    os.environ.setdefault("SARVAM_DAILY_CAP_PAISE", "2000")
    os.environ.setdefault("VOICE_DAILY_CAP_PAISE", "2000")

    current_line: dict[str, Any] = {}
    calls = 0

    def _fake_processor(audio_bytes: bytes, mime_type: str, meta: Any, cap_paise: int) -> list[dict[str, Any]]:
        nonlocal calls
        _ = (audio_bytes, mime_type, meta, cap_paise)
        calls += 1
        return [
            {
                "amount_paise": None if sp.amount_unclear else sp.amount_paise,
                "direction": "debit",
                "merchant": sp.merchant,
                "category": sp.category,
                "confidence": sp.confidence,
                "reason": "low_confidence",
            }
            for sp in parse_spoken_expenses(current_line["text"], current_line["lang"])
        ]

    if args.real:
        from api.main import create_app

        app = create_app()
    else:
        app = FastAPI()
        app.state.voice_processor = _fake_processor
        app.state.settings = _FakeQuotaSettings()

        @app.exception_handler(ApiError)
        async def _api_err(_, exc: ApiError):
            return JSONResponse(status_code=exc.status, content={"code": exc.code, "message": str(exc)})

        uid = uuid4()
        app.dependency_overrides[current_tenant] = lambda: Tenant(db=_FakeDB(), user_id=uid)
        app.include_router(voice_router)

    totals = Counter()
    committed = 0
    clips_dir = Path(args.clips_dir) if args.clips_dir else None
    mode_label = "REAL Saaras" if args.real else "fake processor"
    print(f"=== Running Voice Eval ({mode_label}) ===")

    with TestClient(app) as client:
        headers_base: dict[str, str] = {}
        if args.real:
            sess = client.post("/demo/session")
            sess.raise_for_status()
            headers_base = {"Authorization": f"Bearer {sess.json()['token']}"}
            client.post(
                "/consents",
                headers={**headers_base, "Idempotency-Key": str(uuid4())},
                json={"purpose": "sarvam_voice", "granted": True, "policy_version": "1", "language": "en-IN"},
            ).raise_for_status()

        for line in lines:
            if args.max_paise is not None and (committed + EST_VOICE_COST_PAISE_PER_CLIP) > args.max_paise:
                print(f"  [STOP] {line['id']:8s} would exceed --max-paise={args.max_paise}; stopping before call.")
                break

            clip_path = _find_clip(clips_dir, line["id"]) if clips_dir else None
            if clip_path is not None:
                audio = clip_path.read_bytes()
                mime = _MIME_BY_EXT[clip_path.suffix.lower()]
                fname = clip_path.name
            else:
                audio = _silent_wav_bytes(1000)
                mime = "audio/wav"
                fname = f"{line['id']}.wav"

            current_line.clear()
            current_line.update(line)
            meta = json.dumps({
                "duration_ms": 1000,
                "language_hint": line["lang"],
                "intent_hint": "question" if line["id"] == "hing_04" else "expense",
                "recorded_at": datetime.now(UTC).isoformat(),
            })
            try:
                resp = client.post(
                    "/captures/voice",
                    headers={**headers_base, "Idempotency-Key": str(uuid4())},
                    files={"file": (fname, audio, mime)},
                    data={"meta": meta},
                )
                status_code = resp.status_code
                body_json = resp.json() if status_code == 202 else {}
            except Exception as exc:
                committed += EST_VOICE_COST_PAISE_PER_CLIP
                print(f"  [ERR] {line['id']:8s} error={type(exc).__name__} (kept {EST_VOICE_COST_PAISE_PER_CLIP}p against cap)")
                break

            # Keep full estimate on 202 and on any 5xx / uncertain (non-4xx) response.
            if status_code == 202 or not (400 <= status_code < 500):
                committed += EST_VOICE_COST_PAISE_PER_CLIP
            got_amts = [
                r["draft"]["proposed"]["amount_paise"]
                for r in body_json.get("results", [])
                if r.get("draft")
            ]
            exp_amts = [x["amount_paise"] for x in line["expected"]]
            right = sum((Counter(exp_amts) & Counter(got_amts)).values())
            wrong = max(0, len(got_amts) - right)
            missing = max(0, len(exp_amts) - right)
            totals["right"] += right
            totals["wrong"] += wrong
            totals["missing"] += missing
            print(
                f"  [{'OK' if status_code == 202 else 'ERR'}] {line['id']:8s} http={status_code} "
                f"exp={exp_amts} got={got_amts} (r={right},w={wrong},m={missing})"
            )

    print()
    print("=== Voice Summary ===")
    print(f"  Lines: {len(lines)}  Calls (fake): {calls if not args.real else 'real'}")
    print(f"  Amounts: right={totals['right']}  wrong={totals['wrong']}  missing={totals['missing']}")
    print(f"  Estimated settled: {committed} paise (Rs {committed / 100:.2f})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
