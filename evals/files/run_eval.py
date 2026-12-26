"""Evaluation runner for invented receipts and statement PDFs (evals/files/).

Default mode uses `api.documents.documents_router` with an in-memory DB shim and
a FAKE Document AI reader (zero Sarvam calls).

Real mode (`--real`) runs through the FULL FastAPI app (`api.main.create_app()`)
on Postgres with the real `sarvam_document_provider()` and real spend counter,
never the fake text. It requires `--approve-real-sarvam`, `--max-paise <int>`,
and `SARVAM_API_KEY`. It stops BEFORE any call that would exceed `--max-paise`.

Privacy: never prints the API key, raw file bytes, or extracted OCR text.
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

from api.documents import DOC_ESTIMATED_COST_PAISE_PER_PAGE, documents_router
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


class _FakeDBCursor:
    def __init__(self, row: dict[str, Any]) -> None:
        self._row = row

    def execute(self, sql: str, params: tuple[Any, ...] = ()) -> _FakeResult:
        _ = (sql, params)
        return _FakeResult(row=self._row)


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
        _ = purpose
        self.reserved.append(amount_paise)
        return f"res-{len(self.reserved)}"

    def settle(self, reservation: str, actual_paise: int) -> None:
        _ = reservation
        self.settled.append(actual_paise)

    def release(self, reservation: str) -> None:
        _ = reservation
        self.released += 1


class _FakeDocumentProvider:
    """Returns pre-written OCR text keyed by current fixture ID (fake mode only)."""

    def __init__(self) -> None:
        self.current_text: str = ""
        self.calls: int = 0

    def extract_text(self, file_bytes: bytes, mime_type: str, *, password: Optional[str] = None) -> str:
        _ = (file_bytes, mime_type, password)
        self.calls += 1
        return self.current_text


def _build_local_fake_app(fake_provider: _FakeDocumentProvider, budget: _FakeSpendBudget) -> FastAPI:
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


def _filter_files(files: list[dict[str, Any]], only_args: list[str]) -> list[dict[str, Any]]:
    if not only_args:
        return files
    wanted: list[str] = []
    for raw in only_args:
        for part in raw.split(","):
            tok = part.strip()
            if tok:
                wanted.append(tok)
    by_id = {f["id"]: f for f in files}
    unknown = [fid for fid in wanted if fid not in by_id]
    if unknown:
        raise ValueError(f"Unknown fixture id(s): {', '.join(unknown)}")
    return [by_id[fid] for fid in wanted]


def _estimate_paise(entry: dict[str, Any], paise_per_page: int) -> int:
    if entry.get("locked"):
        return 0
    return int(entry["pages"]) * paise_per_page


def _print_cost_estimate(files: list[dict[str, Any]], paise_per_page: int, max_paise: Optional[int] = None) -> int:
    receipt_pages = sum(int(f["pages"]) for f in files if f["kind"] == "receipt")
    stmt_billable_pages = sum(int(f["pages"]) for f in files if f["kind"] == "statement" and not f["locked"])
    locked_pages = sum(int(f["pages"]) for f in files if f["locked"])
    billable = receipt_pages + stmt_billable_pages
    total_paise = billable * paise_per_page
    print("=== Estimated Real Sarvam Document AI Cost ===")
    print(f"  Rate (api/documents.py):     {paise_per_page} paise/page (Rs {paise_per_page / 100:.2f}/page)")
    print(f"  Receipts selected:           {receipt_pages} pages  -> {receipt_pages * paise_per_page} paise (Rs {receipt_pages * paise_per_page / 100:.2f})")
    print(f"  Unlocked statements:         {stmt_billable_pages} pages -> {stmt_billable_pages * paise_per_page} paise (Rs {stmt_billable_pages * paise_per_page / 100:.2f})")
    print(f"  Locked statements:           {locked_pages} page(s) -> 0 paise (rejected before provider call)")
    print(f"  TOTAL ESTIMATED COST:        {billable} pages -> {total_paise} paise (Rs {total_paise / 100:.2f})")
    if max_paise is not None:
        print(f"  ENFORCED --max-paise LIMIT:  {max_paise} paise (Rs {max_paise / 100:.2f})")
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
            "outcome": res.get("outcome"),
            "amount_paise": prop.get("amount_paise"),
            "date": ev_date,
            "direction": prop.get("direction"),
        })
    return items


def _score_items(entry: dict[str, Any], got: list[dict[str, Any]]) -> tuple[dict[str, int], bool]:
    expected: list[dict[str, Any]] = entry["expected_items"]
    review_or_exact = entry.get("score_mode") == "review_or_exact"
    must_be_review = bool(entry.get("must_be_review", False))

    exp_amts = Counter(x["amount_paise"] for x in expected)
    got_amts = Counter(x["amount_paise"] for x in got)
    amt_right = sum((exp_amts & got_amts).values())
    # In review_or_exact mode, blank drafts (amount_paise=None) sent for human review are not wrong amounts.
    non_blank_wrong = Counter(x["amount_paise"] for x in got if x["amount_paise"] is not None) - exp_amts
    if review_or_exact:
        amt_wrong = sum(non_blank_wrong.values())
        amt_missing = max(0, len(expected) - amt_right - amt_wrong)
    else:
        amt_missing = max(0, len(expected) - len(got))
        amt_wrong = max(0, sum((exp_amts - got_amts).values()) - amt_missing)

    exp_dates = Counter(x["date"] for x in expected if x["date"] is not None)
    got_dates = Counter(x["date"] for x in got if x["date"] is not None)
    date_right = sum((exp_dates & got_dates).values())
    date_missing = max(0, sum(exp_dates.values()) - sum(got_dates.values()))
    date_wrong = max(0, sum((exp_dates - got_dates).values()) - date_missing)

    all_review = all(x.get("outcome") == "review" for x in got) if got else False
    if must_be_review and not all_review:
        ok = False
    elif review_or_exact:
        # Every entry shown must be right or marked for review; wrong certain amount fails.
        ok = amt_wrong == 0 and date_wrong == 0
    else:
        ok = amt_wrong == 0 and amt_missing == 0 and date_wrong == 0 and date_missing == 0

    return {
        "amt_right": amt_right,
        "amt_wrong": amt_wrong,
        "amt_missing": amt_missing,
        "date_right": date_right,
        "date_wrong": date_wrong,
        "date_missing": date_missing,
    }, ok


def _auth_and_consent(client: Any) -> dict[str, str]:
    sess = client.post("/demo/session")
    sess.raise_for_status()
    token = sess.json()["token"]
    headers = {"Authorization": f"Bearer {token}"}
    for purpose in ("sarvam_image", "sarvam_statement"):
        r = client.post(
            "/consents",
            headers={**headers, "Idempotency-Key": str(uuid4())},
            json={"purpose": purpose, "granted": True, "policy_version": "1", "language": "en-IN"},
        )
        r.raise_for_status()
    return headers


def run_suite(
    files: list[dict[str, Any]],
    *,
    real: bool,
    max_paise: Optional[int],
    base_url: str = "",
    client_override: Any = None,
    auth_headers: Optional[dict[str, str]] = None,
    settled_reader: Optional[Any] = None,
) -> tuple[int, int, int]:
    """Run selected fixtures; returns (failures, settled_paise, stopped_early)."""
    os.environ.setdefault("SARVAM_DAILY_CAP_PAISE", "2000")
    os.environ.setdefault("DOCUMENTS_DAILY_CAP_PAISE", "2000")

    fake_provider = _FakeDocumentProvider()
    fake_budget = _FakeSpendBudget()
    totals = Counter()
    failures = 0
    estimated_committed = 0
    stopped_early = 0

    if client_override is not None:
        client_ctx: Any = client_override
    elif base_url:
        import httpx

        client_ctx = httpx.Client(base_url=base_url.rstrip("/"), timeout=30.0)
    elif real:
        from api.main import create_app

        app = create_app()
        if getattr(app.state, "document_provider", None) is None:
            print("REFUSED: app.state.document_provider is None. Set SARVAM_API_KEY and positive caps.")
            return 2, 0, 0
        client_ctx = TestClient(app)
    else:
        app = _build_local_fake_app(fake_provider, fake_budget)
        client_ctx = TestClient(app)

    mode_label = "REAL Document AI" if real else "fake reader"
    print(f"=== Running Eval Set ({mode_label}) ===")
    with client_ctx as client:
        headers_base = dict(auth_headers or {})
        if real and not headers_base:
            headers_base = _auth_and_consent(client)

        for entry in files:
            est = _estimate_paise(entry, DOC_ESTIMATED_COST_PAISE_PER_PAGE)
            if max_paise is not None and (estimated_committed + est) > max_paise:
                print(
                    f"  [STOP] {entry['id']:32s} would exceed --max-paise={max_paise} "
                    f"(committed={estimated_committed}, next={est}); stopping before call."
                )
                stopped_early = 1
                break

            fpath = BASE_DIR / entry["path"]
            data = fpath.read_bytes()
            if not real:
                fake_provider.current_text = entry["fake_ocr"]
            headers = {**headers_base, "Idempotency-Key": str(uuid4())}
            try:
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
                status_code = resp.status_code
                body_json = resp.json() if status_code == 202 else {}
            except Exception as exc:
                # Uncertain outcome (timeout / network drop): keep full estimate and stop safely.
                estimated_committed += est
                failures += 1
                print(
                    f"  [FAIL] {entry['id']:32s} error={type(exc).__name__} est={est:3d}p (kept against cap)"
                )
                stopped_early = 1
                break

            # Per Task 39: keep full estimate on 202 and on any 5xx / uncertain (non-4xx) response.
            # Only definite 4xx (including 422 / 429) are known uncharged.
            if status_code == 202 or not (400 <= status_code < 500):
                estimated_committed += est
            ok_http = status_code == entry["expected_http"]
            got_items = _extract_got_items(body_json) if status_code == 202 else []
            sc, ok_score = _score_items(entry, got_items)
            totals.update(sc)

            ok = ok_http and ok_score
            status = "PASS" if ok else "FAIL"
            if not ok:
                failures += 1
            mode_tag = " [review_or_exact]" if entry.get("score_mode") == "review_or_exact" else ""
            print(
                f"  [{status}] {entry['id']:32s} http={status_code} (exp {entry['expected_http']}) "
                f"est={est:3d}p amt(r={sc['amt_right']},w={sc['amt_wrong']},m={sc['amt_missing']}) "
                f"date(r={sc['date_right']},w={sc['date_wrong']},m={sc['date_missing']}){mode_tag}"
            )

    cost_label = "Settled cost" if callable(settled_reader) else (
        "Settled cost (fake)" if not real else "Estimated committed (server counter not queried)"
    )
    settled_paise = (
        int(settled_reader())
        if callable(settled_reader)
        else (sum(fake_budget.settled) if not real else estimated_committed)
    )
    total_bytes = sum((BASE_DIR / e["path"]).stat().st_size for e in files)
    print()
    print("=== Summary ===")
    print(f"  Files selected: {len(files)} ({total_bytes / 1024:.1f} KB, limit 5120 KB)")
    if not real:
        print(f"  Provider calls (fake): {fake_provider.calls} (real Sarvam calls: 0)")
    print(f"  Amounts: right={totals['amt_right']}  wrong={totals['amt_wrong']}  missing={totals['amt_missing']}")
    print(f"  Dates:   right={totals['date_right']}  wrong={totals['date_wrong']}  missing={totals['date_missing']}")
    print(f"  {cost_label}: {settled_paise} paise (Rs {settled_paise / 100:.2f})")
    if stopped_early:
        print("  Stopped early: --max-paise limit or uncertain error reached before next call.")
    print(f"  Failures: {failures}")
    return failures, settled_paise, stopped_early


def main() -> int:
    parser = argparse.ArgumentParser(description="Run BachatBol receipt & statement eval fixtures.")
    parser.add_argument("--expected", default=str(BASE_DIR / "expected.json"))
    parser.add_argument("--only", action="append", default=[], help="Comma-separated fixture IDs to run.")
    parser.add_argument("--max-paise", type=int, default=None, help="Hard spend cap in paise (required with --real).")
    parser.add_argument("--base-url", default="", help="Optional running API base URL.")
    parser.add_argument("--real", action="store_true", help="Use real Sarvam Document AI through full app.")
    parser.add_argument("--approve-real-sarvam", action="store_true", help="Confirm both people approved the budget.")
    args = parser.parse_args()

    spec = json.loads(Path(args.expected).read_text(encoding="utf-8"))
    try:
        files = _filter_files(spec["files"], args.only)
    except ValueError as exc:
        print(f"ERROR: {exc}")
        return 2

    _print_cost_estimate(files, DOC_ESTIMATED_COST_PAISE_PER_PAGE, max_paise=args.max_paise)

    if args.real:
        if args.max_paise is None or args.max_paise <= 0:
            print("REFUSED: --max-paise <positive int> is required with --real.")
            return 2
        if not args.approve_real_sarvam or not os.getenv("SARVAM_API_KEY"):
            print("REFUSED: --real requires both --approve-real-sarvam and SARVAM_API_KEY after human budget approval.")
            return 2

    failures, _, _ = run_suite(files, real=args.real, max_paise=args.max_paise, base_url=args.base_url)
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
