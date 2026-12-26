import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { ASSIST_KEYS, assist } from "../lib/assist.ts";
import { engineName, finishedSteps, readEvents } from "../lib/coach.ts";
import { scanErrorKey, scanKind, scanOutcome } from "../lib/scan.ts";
import { t } from "../lib/copy.ts";

for (const key of ASSIST_KEYS) assert.notEqual(assist("hi-IN", key), assist("en-IN", key), `${key} has no Hindi text`);
assert.equal(assist("en-IN", "scanFound", { n: 3 }), "Payments to check: 3");
for (const lang of ["en-IN", "hi-IN"]) assert.ok(assist(lang, "scanMissing").length > 20);

assert.equal(scanKind({ type: "image/jpeg", name: "a.jpg" }), "image");
assert.equal(scanKind({ type: "", name: "IMG_1.HEIC" }), "image");
assert.equal(scanKind({ type: "application/pdf", name: "x" }), "statement");
assert.equal(scanKind({ type: "text/plain", name: "a.txt" }), null);

assert.equal(scanErrorKey({ status: 429, message: "SPEND_CAP_REACHED" }), "scanDayLimit");
assert.equal(scanErrorKey({ status: 429, message: "RATE_LIMITED" }), "scanTooMany");
assert.equal(scanErrorKey({ status: 429, message: "RATE_LIMITED", retryAfter: 1 }), "scanBusy");
assert.equal(scanErrorKey({ status: 429, message: "RATE_LIMITED", retryAfter: 3600 }), "scanTooMany");
assert.equal(scanErrorKey({ status: 422, maxPages: 8 }), "scanPages");
assert.match(assist("en-IN", "scanPages", { n: 8 }), /up to 8\./);
assert.equal(scanErrorKey({ status: 413 }), "scanTooLarge");
assert.equal(scanErrorKey({ status: 422 }), "scanLocked");
assert.equal(scanErrorKey({ status: 503 }), "scanUnavailable");
assert.equal(scanErrorKey({ offline: true }), "scanOffline");

const status = (state, results) => ({ capture_id: "c", state, results });
assert.deepEqual(scanOutcome(status("done", [{ outcome: "review", draft: {} }, { outcome: "review", draft: {} }])), { found: 2, message: null });
assert.equal(scanOutcome(status("done", [{ outcome: "ignored", draft: null }])).message, "scanRepeat");
assert.equal(scanOutcome(status("done", [{ outcome: "failed", draft: null }])).message, "scanUnreadable");
assert.equal(scanOutcome(status("done", [])).message, "scanNothing");

// Events may arrive cut in the middle, with keep-alive comments between them.
const seen = [];
let rest = "";
for (const part of [': working\n\nevent: step\nda', 'ta: {"type":"step","seq":1,"status":"done"}\n\nevent: answer\ndata: {"type":"answer"', ',"reply_text":"₹5"}\n\n']) {
  rest = readEvents(rest + part, (item) => seen.push(item));
}
assert.deepEqual(seen.map((item) => item.type), ["step", "answer"]);
assert.equal(seen[1].reply_text, "₹5");
assert.equal(rest, "");
assert.equal(finishedSteps([{ status: "started" }, { status: "done" }, { status: "failed" }]).length, 1);

// Each step says who did it, and a screenshot is not offered: the reader has only been tested on receipts and statements.
assert.deepEqual(["code", "sarvam-105b", "sarvam-prism", "deepseekv4.1-flash-1214"].map(engineName), ["BachatBol", "Sarvam 105B", "Sarvam Prism", "Token Factory"]);
assert.doesNotMatch(assist("en-IN", "scanHint") + assist("hi-IN", "scanHint"), /screenshot|स्क्रीनशॉट/i);

// Review can explain every reason and gap a receipt draft can have.
for (const key of ["reviewReason_missing_field", "reviewReason_low_confidence", "missingField_amount", "missingField_merchant", "missingField_event_time"]) {
  assert.notEqual(t("en-IN", key), key, `${key} has no text`);
  assert.notEqual(t("hi-IN", key), key);
}

// A statement can only be checked in Review if each card shows the day and whether money came in.
const review = readFileSync(new URL("../app/review/page.tsx", import.meta.url), "utf8");
assert.match(review, /direction === "credit" \? "\+"/);
assert.match(review, /formatWaitDate\(istYmd\(new Date\(draft\.proposed\.event_time\)\), lang\)/);

// Both features stay hidden unless the build switches them on.
assert.match(readFileSync(new URL("../app/add/page.tsx", import.meta.url), "utf8"), /NEXT_PUBLIC_RECEIPTS === "1"/);
assert.match(readFileSync(new URL("../app/buy/page.tsx", import.meta.url), "utf8"), /NEXT_PUBLIC_COACH === "1"/);
console.log("assist test passed");
