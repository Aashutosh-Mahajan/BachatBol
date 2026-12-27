import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { ASSIST_KEYS, assist } from "../lib/assist.ts";
import { addLine, callProblem, quietKit } from "../lib/call.ts";

const read = (path) => readFileSync(new URL(path, import.meta.url), "utf8");

let lines = addLine([], "user", " Can I buy a phone? ");
lines = addLine(lines, "bot", "What is the price?");
assert.equal(addLine(lines, "bot", "What is the price?"), lines, "a repeated sentence is shown once");
assert.equal(addLine(lines, "bot", "  "), lines);
assert.deepEqual(lines.map((l) => l.who), ["you", "coach"]);
assert.equal(Array.from({ length: 60 }).reduce((all, _, i) => addLine(all, "user", String(i)), []).length, 40);

for (const [err, key] of [
  [{ name: "NotAllowedError" }, "askVoiceBlocked"], [{ name: "NotFoundError" }, "askVoiceNoMic"],
  [{ status: 429 }, "callLimit"], [{ status: 503 }, "callFailed"], [undefined, "callFailed"],
]) {
  assert.equal(callProblem(err), key);
  assert.ok(ASSIST_KEYS.includes(key));
}
assert.equal(assist("en-IN", "callPrice", { n: "₹15,000" }), "Price it heard: ₹15,000");

// The kit prints the private address of the call. It must not reach the console.
const seen = [];
const fake = { log: (...a) => seen.push(a[0]), warn: (...a) => seen.push(a[0]), error: (...a) => seen.push(a[0]) };
const original = fake.log;
const restore = quietKit(fake);
fake.log("[SDK] Got signed URL:", "wss://secret");
fake.error("Raw message:", "private words");
fake.warn("our own warning");
restore();
assert.deepEqual(seen, ["our own warning"]);
assert.equal(fake.log, original);

const panel = read("../components/CallPanel.tsx");
assert.ok(panel.indexOf("getUserMedia") < panel.indexOf('"/calls"'), "the microphone is asked for before a call is paid for");
assert.match(panel, /apiKey: ""/);
assert.match(read("../app/buy/page.tsx"), /NEXT_PUBLIC_CALL_COACH === "1"/, "off unless the build turns it on");
const csp = JSON.parse(read("../vercel.json")).headers[0].headers[0].value;
assert.match(csp, /connect-src [^;]*wss:\/\/\*\.sarvam\.ai/);
assert.match(csp, /script-src [^;]*blob:/, "the kit loads its microphone code from a blob");
console.log("call ok");
