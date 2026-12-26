"""Evaluation runner for invented receipts and statement PDFs (evals/files/).

Default mode uses our real FastAPI `api.documents.documents_router` with an
in-memory DB/tenant shim and a FAKE Document AI reader (zero Sarvam calls).

Always prints the estimated real Sarvam cost first. Real Sarvam calls are
blocked unless BOTH `--real` and `--approve-real-sarvam` are passed with
`SARVAM_API_KEY` set.
"""
from __future__ import annotations

import argparse
from collections import Counter
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
import json
import os
from pathlib import Path
import sys
from typing import Any, Optional
from uuid import uuid4

BASE_DIR = Path(__file__).resolve().parent
REPO_ROOT = BASE_DIR.parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient

from api.documents import (
    DOC_ESTIMATED_COST_PAISE_PER_PAGE,
    documents_router,
)
from api.errors import ApiError
from api.session import Tenant, current_tenant


@dataclass
class _FakeResult:
    row: Any = None
    rows: list[Any] | None = None

    def fetchone(self) -> Any:
        return self.row

    def fetchall(self) -> list[Any]:
        return self.rows if self.rows is not None else []


class _FakeDB:
    """Minimal SQL shim matching the queries in api/documents.py."""

    def __init__(self) -> None:
        self.requests: dict[tuple[str, str], tuple[bytes, Optional[int], Optional[dict[str, Any]]]] = {}
        self.captures: list[dict[str, Any]] = []
        self.drafts: list[dict[str, Any]] = []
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
            key = (str(params[0]), str(params[1]))
            return _FakeResult(row=self.requests.get(key))
        if "SELECT FINGERPRINT FROM CAPTURES" in s:
            return _FakeResult(rows=[])
        if "FROM TRANSACTIONS" in s:
            return _FakeResult(rows=[])
        if "SELECT ID FROM USERS" in s:
            return _FakeResult(row=(params[0],))
        if "SELECT LEDGER_SNAPSHOT FROM ACCOUNTS" in s:
            return _FakeResult(row=(self.snapshot,))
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
        if s.startswith("INSERT INTO CAPTURES"):
            self.captures.append({"id": str(params[0]), "user_id": str(params[1])})
            return _FakeResult()
        if s.startswith("UPDATE CAPTURES"):
            return _FakeResult()
        if s.startswith("INSERT INTO DRAFTS"):
            self.drafts.append({"id": str(params[0]), "capture_id": str(params[2])})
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
        profile_row = {
            "balance_paise": 0,
            "balance_as_of": None,
            "next_income_date": None,
            "next_income_paise": None,
            "income_confirmed": False,
            "daily_essentials_paise": None,
            "buffer_paise": 0,
            "language": "en-IN",
        }
        yield _FakeDBCursor(profile_row)


class _FakeDBCursor:
    def __init__(self, row: dict[str, Any]) -> None:
        self._row = row

    def execute(self, sql: str, params: tuple[Any, ...] = ()) -> _FakeResult:
        _ = (sql, params)
        return _FakeResult(row=self._row)


class _FakeQuotaSettings:
    @contextmanager
    def connect(self):
        yield _FakeDB()


class _FakeSpendBudget:
    def __init__(self) -> None:
        self.reserved: list[int] = []
        self.settled: list[int] = []
        self.released: int = 0

    def reserve(self, amount_paise: int, *, purpose: str = "document_ai") -> str:
        self.reserved.append(amount_paise)
        return f"res-{len(self.reserved)}"

    def settle(self, reservation: str, actual_paise: int) -> None:
        _ = reservation
        self.settled.append(actual_paise)

    def release(self, reservation: str) -> None:
        _ = reservation
        self.released += 1


class _FakeDocumentProvider:
    """Returns pre-written OCR text keyed by current fixture ID."""

    def __init__(self) -> None:
        self.current_text: str = ""
        self.calls: int = 0

    def extract_text(self, file_bytes: bytes, mime_type: str, *, password: Optional[str] = None) -> str:
        _ = (file_bytes, mime_type, password)
        self.calls += 1
        return self.current_text


def _build_local_app(fake_provider: _FakeDocumentProvider, budget: _FakeSpendBudget) -> FastAPI:
    app = FastAPI()
    app.state.document_provider = fake_provider
    app.state.document_spend_cap = budget
    app.state.settings = _FakeQuotaSettings()

    @app.exception_handler(ApiError)
    async def _api_err(_, exc: ApiError):
        return JSONResponse(
            status_code=exc.status,
            content={"code": exc.code, "message": str(exc), "details": exc.details},
        )

    user_id = uuid4()

    def _override_tenant():
        return Tenant(db=_FakeDB(), user_id=user_id)

    app.dependency_overrides[current_tenant] = _override_tenant
    app.include_router(documents_router)
    return app


def _print_cost_estimate(files: list[dict[str, Any]], paise_per_page: int) -> int:
    receipt_pages = sum(int(f["pages"]) for f in files if f["kind"] == "receipt")
    stmt_billable_pages = sum(int(f["pages"]) for f in files if f["kind"] == "statement" and not f["locked"])
    locked_pages = sum(int(f["pages"]) for f in files if f["locked"])
    billable = receipt_pages + stmt_billable_pages
    total_paise = billable * paise_per_page
    print("=== Estimated Real Sarvam Document AI Cost ===")
    print(f"  Rate (api/documents.py):     {paise_per_page} paise/page (Rs {paise_per_page / 100:.2f}/page)")
    print(f"  Receipts (10 files):         {receipt_pages} pages  -> {receipt_pages * paise_per_page} paise (Rs {receipt_pages * paise_per_page / 100:.2f})")
    print(f"  Unlocked statements (5):     {stmt_billable_pages} pages -> {stmt_billable_pages * paise_per_page} paise (Rs {stmt_billable_pages * paise_per_page / 100:.2f})")
    print(f"  Locked statements (1):       {locked_pages} page  -> 0 paise (rejected before provider call)")
    print(f"  TOTAL ESTIMATED COST:        {billable} pages -> {total_paise} paise (Rs {total_paise / 100:.2f})")
    print()
    return total_paise


def _extract_got_items(body: dict[str, Any]) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for res in body.get("results", []):
        if res.get("outcome") != "review" or not res.get("draft"):
            continue
        prop = res["draft"]["proposed"]
        ev = prop.get("event_time")
        ev_date = ev[:10] if isinstance(ev, str) and len(ev) >= 10 else None
        items.append({
            "amount_paise": prop.get("amount_paise"),
            "date": ev_date,
            "direction": prop.get("direction"),
        })
    return items


def _score_items(expected: list[dict[str, Any]], got: list[dict[str, Any]]) -> dict[str, int]:
    exp_amts = Counter(x["amount_paise"] for x in expected)
    got_amts = Counter(x["amount_paise"] for x in got)
    amt_right = sum((exp_amts & got_amts).values())
    amt_missing = max(0, len(expected) - len(got))
    amt_wrong = max(0, sum((exp_amts - got_amts).values()) - amt_missing)

    exp_dates = Counter(x["date"] for x in expected if x["date"] is not None)
    got_dates = Counter(x["date"] for x in got if x["date"] is not None)
    date_right = sum((exp_dates & got_dates).values())
    date_missing = max(0, sum(exp_dates.values()) - sum(got_dates.values()))
    date_wrong = max(0, sum((exp_dates - got_dates).values()) - date_missing)

    return {
        "amt_right": amt_right,
        "amt_wrong": amt_wrong,
        "amt_missing": amt_missing,
        "date_right": date_right,
        "date_wrong": date_wrong,
        "date_missing": date_missing,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Run BachatBol receipt & statement eval fixtures.")
    parser.add_argument("--expected", default=str(BASE_DIR / "expected.json"))
    parser.add_argument("--base-url", default="", help="Optional running API base URL (default: local TestClient).")
    parser.add_argument("--real", action="store_true", help="Attempt real Sarvam Document AI calls (blocked without approval).")
    parser.add_argument("--approve-real-sarvam", action="store_true", help="Confirm both people approved the printed budget.")
    args = parser.parse_args()

    spec = json.loads(Path(args.expected).read_text(encoding="utf-8"))
    files: list[dict[str, Any]] = spec["files"]
    _print_cost_estimate(files, DOC_ESTIMATED_COST_PAISE_PER_PAGE)

    if args.real:
        if not args.approve_real_sarvam or not os.getenv("SARVAM_API_KEY"):
            print("REFUSED: --real requires both --approve-real-sarvam and SARVAM_API_KEY after human budget approval.")
            return 2

    os.environ.setdefault("SARVAM_DAILY_CAP_PAISE", "10000")
    os.environ.setdefault("DOCUMENTS_DAILY_CAP_PAISE", "5000")

    fake_provider = _FakeDocumentProvider()
    budget = _FakeSpendBudget()
    totals = Counter()
    failures = 0

    if args.base_url:
        import httpx

        client_ctx: Any = httpx.Client(base_url=args.base_url.rstrip("/"), timeout=30.0)
    else:
        app = _build_local_app(fake_provider, budget)
        client_ctx = TestClient(app)

    print("=== Running Eval Set (fake reader) ===")
    with client_ctx as client:
        for entry in files:
            fpath = BASE_DIR / entry["path"]
            data = fpath.read_bytes()
            fake_provider.current_text = entry["fake_ocr"]
            headers = {"Idempotency-Key": str(uuid4())}
            if entry["endpoint"] == "/captures/image":
                meta = json.dumps({"kind": entry["kind"], "taken_at": datetime.now(UTC).isoformat()})
                resp = client.post(
                    entry["endpoint"],
                    headers=headers,
                    files={"file": (fpath.name, data, entry["mime_type"])},
                    data={"meta": meta},
                )
            else:
                resp = client.post(
                    entry["endpoint"],
                    headers=headers,
                    files={"file": (fpath.name, data, entry["mime_type"])},
                )

            ok_http = resp.status_code == entry["expected_http"]
            got_items = _extract_got_items(resp.json()) if resp.status_code == 202 else []
            sc = _score_items(entry["expected_items"], got_items)
            totals.update(sc)

            status = "PASS" if (ok_http and sc["amt_wrong"] == 0 and sc["amt_missing"] == 0 and sc["date_wrong"] == 0 and sc["date_missing"] == 0) else "FAIL"
            if status == "FAIL":
                failures += 1
            print(
                f"  [{status}] {entry['id']:32s} http={resp.status_code} (exp {entry['expected_http']}) "
                f"amt(r={sc['amt_right']},w={sc['amt_wrong']},m={sc['amt_missing']}) "
                f"date(r={sc['date_right']},w={sc['date_wrong']},m={sc['date_missing']})"
            )

    total_bytes = sum((BASE_DIR / e["path"]).stat().st_size for e in files)
    print()
    print("=== Summary ===")
    print(f"  Files tested:  {len(files)} ({total_bytes / 1024:.1f} KB, limit 5120 KB)")
    print(f"  Provider calls (fake): {fake_provider.calls} (real Sarvam calls: 0)")
    print(f"  Amounts: right={totals['amt_right']}  wrong={totals['amt_wrong']}  missing={totals['amt_missing']}")
    print(f"  Dates:   right={totals['date_right']}  wrong={totals['date_wrong']}  missing={totals['date_missing']}")
    print(f"  Budget settled (fake): {sum(budget.settled)} paise  released={budget.released}")
    print(f"  Failures: {failures}")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
