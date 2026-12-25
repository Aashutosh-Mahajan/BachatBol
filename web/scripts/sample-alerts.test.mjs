import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";
import { needs, resultKey, sampleCopy, toNotification } from "../lib/sampleAlerts.ts";

const read = (path) => JSON.parse(readFileSync(new URL(path, import.meta.url), "utf8"));
const { samples } = read("../mocks/SampleAlerts.json");
const byId = Object.fromEntries(samples.map((sample) => [sample.id, sample]));

// The card must use the same samples as the end-to-end test.
const source = "../../evals/demo/samples.json";
if (existsSync(new URL(source, import.meta.url))) assert.deepEqual(read("../mocks/SampleAlerts.json"), read(source));
else console.log("note: evals/demo/samples.json is not in this checkout, so the copy was not compared");

assert.deepEqual(Object.keys(byId), ["payment", "repost", "bank_copy", "identical_pair", "refund", "otp", "scam"]);

// Every upload has exactly the fields of the shared format, so the server accepts it.
const fields = Object.keys(read("../mocks/CaptureNotification.payment.json")).sort();
for (const sample of samples) {
  for (const upload of sample.uploads) {
    const body = toNotification(upload, "2026-12-26T09:15:00.000+05:30", "2026-12-26T09:15:04.000+05:30", "device");
    assert.deepEqual(Object.keys(body).sort(), fields, sample.id);
  }
}

// OTP and scam send nothing. Repeats wait for the payment they repeat.
assert.deepEqual([byId.otp.uploads, byId.scam.uploads], [[], []]);
assert.deepEqual(samples.map(needs), [null, "payment", "payment", null, null, null, null]);

// The message follows the server's answer, not what we hoped for.
assert.equal(resultKey(byId.payment, ["created"]), "created");
assert.equal(resultKey(byId.identical_pair, ["created", "created"]), "created_pair");
assert.equal(resultKey(byId.identical_pair, ["created", "review"]), "review");
assert.equal(resultKey(byId.identical_pair, ["created", "ignored"]), "other");
assert.equal(resultKey(byId.refund, ["created"]), "created_refund");
assert.equal(resultKey(byId.repost, ["created"]), "created");
assert.equal(resultKey(byId.otp, ["blocked"]), "blocked");
assert.equal(resultKey(byId.payment, ["failed"]), "other");

// Both languages have every line, and no line states an amount.
assert.deepEqual(Object.keys(sampleCopy["hi-IN"]).sort(), Object.keys(sampleCopy["en-IN"]).sort());
for (const copy of Object.values(sampleCopy)) for (const line of Object.values(copy)) assert.doesNotMatch(line, /[0-9₹]/);

console.log("sample-alerts test passed");
