#!/usr/bin/env python3
"""End-to-end check of the main flow, through the public API only.

    python3 evals/e2e/run_e2e.py --base-url http://localhost:8000

Every reply is also checked against contracts/models.py, so install
contracts/requirements.txt first. Exit code 0 means every check passed.
"""
import argparse
import json
import sys
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib import error, request

from pydantic import ValidationError

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from contracts import models  # noqa: E402

IST = timezone(timedelta(hours=5, minutes=30))
SAMPLES = ROOT / "evals" / "demo" / "samples.json"


class Api:
    def __init__(self, base_url, timeout):
        self.base, self.timeout, self.token = base_url.rstrip("/"), timeout, None

    def call(self, method, path, body=None, key=None, token=None):
        headers = {"Accept": "application/json"}
        if body is not None:
            headers["Content-Type"] = "application/json"
        if key:
            headers["Idempotency-Key"] = key
        if token or self.token:
            headers["Authorization"] = f"Bearer {token or self.token}"
        data = None if body is None else json.dumps(body).encode()
        req = request.Request(self.base + path, data=data, headers=headers, method=method)
        try:
            with request.urlopen(req, timeout=self.timeout) as res:
                status, raw = res.status, res.read()
        except error.HTTPError as exc:
            status, raw = exc.code, exc.read()
        except (error.URLError, OSError) as exc:
            return 0, {"unreachable": str(exc)}
        try:
            parsed = json.loads(raw) if raw else {}
        except ValueError:
            parsed = {"not_json": raw[:200].decode("utf-8", "replace")}
        return status, parsed if isinstance(parsed, dict) else {"unexpected": parsed}


def payload(upload, event_time, posted_at, device_id):
    body = {
        "device_id": device_id, "sender": None, "status": "success", "currency": "INR",
        "original_amount_minor": None, "original_currency": None, "account_last4": "0001",
        "balance_paise": None, "balance_as_of": None, "parser_version": "1", "confidence": 0.97,
    }
    body.update({k: v for k, v in upload.items() if k != "same_time_as"})
    body["event_time"], body["posted_at"] = event_time.isoformat(), posted_at.isoformat()
    return body


class Report:
    def __init__(self):
        self.failed = self.passed = 0

    def check(self, name, ok, detail=""):
        self.passed, self.failed = self.passed + bool(ok), self.failed + (not ok)
        print(f"{'PASS' if ok else 'FAIL'}  {name}" + ("" if ok else f"\n      {detail}"))
        return ok


    def shape(self, name, model, status, body):
        """The reply is 2xx and matches the shared format exactly."""
        if not 200 <= status < 300:
            return self.check(f"{name}: reply matches {model.__name__}", False, f"HTTP {status}: {body}")
        try:
            model.model_validate(body)
        except ValidationError as exc:
            problems = "; ".join(f"{'.'.join(map(str, e['loc'])) or 'reply'}: {e['msg']}" for e in exc.errors()[:4])
            return self.check(f"{name}: reply matches {model.__name__}", False, problems)
        return self.check(f"{name}: reply matches {model.__name__}", True)


def avoid_midnight():
    """Today's totals restart at midnight IST, so don't let a run cross it."""
    now = datetime.now(IST)
    left = 86400 - (now - now.replace(hour=0, minute=0, second=0, microsecond=0)).total_seconds()
    if left < 90:
        print("INFO  almost midnight IST, waiting for the new day")
        time.sleep(left + 1)


def run(api, report):
    spec = json.loads(SAMPLES.read_text(encoding="utf-8"))
    avoid_midnight()
    status, session = api.call("POST", "/demo/session")
    if not report.check("demo session starts", status in (200, 201) and session.get("token") and session.get("is_demo") is True, f"HTTP {status}: {session}"):
        print("STOP  every later step needs a session")
        return
    api.token = session["token"]
    report.shape("demo session", models.DemoSession, status, session)
    # A demo account may start with invented older payments; only payments made here are compared.
    _, start = api.call("GET", "/transactions")
    history = {t["id"] for t in start.get("items", [])}
    device, times = str(uuid.uuid4()), {}
    first = None

    for sample in spec["samples"]:
        want = sample["expected"]
        for number, (upload, allowed) in enumerate(zip(sample["uploads"], want["outcomes"]), 1):
            now = datetime.now(IST)
            happened = times[upload["same_time_as"]] if "same_time_as" in upload else now
            times[sample["id"]] = happened
            key, body = str(uuid.uuid4()), payload(upload, happened, now, device)
            status, result = api.call("POST", "/captures/notification", body, key)
            report.check(f"{sample['id']} #{number}: outcome is {' or '.join(allowed)}", status in (200, 201) and result.get("outcome") in allowed, f"HTTP {status}: {result}")
            report.shape(f"{sample['id']} #{number}", models.CaptureResult, status, result)
            first = first or (key, body, result)
        status, safe = api.call("GET", "/safe-to-spend?language=hi-IN")
        report.shape(f"{sample['id']}: safe-to-spend", models.SafeToSpend, status, safe)
        for field in ("spent_today_paise", "safe_today_paise"):
            report.check(f"{sample['id']}: {field} is {want[field]}", status == 200 and safe.get(field) == want[field], f"HTTP {status}: got {safe.get(field, safe)}")

    pick = lambda t: ((t.get("merchant") or "").casefold(), t.get("amount_paise"), t.get("direction"), t.get("evidence_count"))
    status, listed = api.call("GET", "/transactions")
    report.shape("transactions", models.TransactionList, status, listed)
    got = sorted(pick(t) for t in listed.get("items", []) if t.get("deleted_at") is None and t.get("id") not in history)
    want = sorted(pick(t) for t in spec["final_transactions"])  # shop names may differ in capitals
    report.check(f"exactly {len(want)} payments are listed, with the right evidence", got == want, f"HTTP {status}: got {got}")

    if first:
        key, body, result = first
        status, again = api.call("POST", "/captures/notification", body, key)
        report.check("retry with the same key returns the saved result", status in (200, 201) and again == result and "outcome" in again, f"HTTP {status}: {again}")
        status, clash = api.call("POST", "/captures/notification", {**body, "amount_paise": 1}, key)
        report.check("same key with a changed body is refused (409)", status == 409, f"HTTP {status}: {clash}")
        status, leak = api.call("POST", "/captures/notification", {**body, "raw_text": "x"}, str(uuid.uuid4()))
        report.check("raw message text is refused (422)", status == 422, f"HTTP {status}: {leak}")

    verdict_id = None
    for buy in spec["purchases"]:
        status, answer = api.call("POST", "/affordability", {"item": buy["item"], "price_paise": buy["price_paise"], "essential": buy["essential"], "language": "hi-IN"}, str(uuid.uuid4()))
        report.shape(buy["item"], models.AffordabilityResponse, status, answer)
        for field, value in buy["exact"].items():
            report.check(f"{buy['item']}: {field} is {value}", answer.get(field) == value, f"HTTP {status}: got {answer.get(field)}")
        if buy.get("wait_until_next_income"):
            payday = (datetime.now(IST).date() + timedelta(days=spec["seed"]["next_income_in_days"])).isoformat()
            report.check(f"{buy['item']}: wait until the next income date, {payday}", answer.get("wait_until") == payday, f"HTTP {status}: got {answer.get('wait_until')}")
        verdict_id = verdict_id or answer.get("verdict_id")

    status, speech = api.call("POST", "/speech", {"verdict_id": verdict_id, "language": "hi-IN"}, str(uuid.uuid4()))
    speech_works = report.shape("speech, or its text fallback", models.SpeechResponse, status, speech)
    if status == 200:
        print(f"INFO  audio: {'yes' if speech.get('audio_url') else 'text only, ' + str(speech.get('audio_error'))}")

    # A visitor may type something private, so the typed name stays on screen and is never spoken.
    typed = "zebra lamp"
    status, answer = api.call("POST", "/affordability", {"item": typed, "price_paise": 200000, "essential": False, "language": "hi-IN"}, str(uuid.uuid4()))
    report.shape("typed item", models.AffordabilityResponse, status, answer)
    report.check("typed item: the screen keeps its name", typed in str(answer.get("reply_text", "")).lower(), f"HTTP {status}: {answer.get('reply_text')}")
    status, spoken = api.call("POST", "/speech", {"verdict_id": answer.get("verdict_id"), "language": "hi-IN"}, str(uuid.uuid4()))
    report.shape("typed item: speech", models.SpeechResponse, status, spoken)
    report.check("typed item: its name is not in the spoken line", status == 200 and bool(spoken.get("text")) and typed not in spoken["text"].lower(), f"HTTP {status}: {spoken.get('text')}")

    status, other = api.call("POST", "/demo/session")
    status, leak = api.call("POST", "/speech", {"verdict_id": verdict_id, "language": "hi-IN"}, str(uuid.uuid4()), other.get("token"))
    report.check("another visitor cannot use this verdict (404)", speech_works and bool(other.get("token")) and other.get("token") != session["token"] and status == 404, f"HTTP {status}: {leak}")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--base-url", default="http://localhost:8000")
    parser.add_argument("--timeout", type=float, default=30)
    args = parser.parse_args()
    report = Report()
    run(Api(args.base_url, args.timeout), report)
    print(f"\n{report.passed} passed, {report.failed} failed")
    return 1 if report.failed else 0


if __name__ == "__main__":
    sys.exit(main())
