import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { t } from "../lib/copy.ts";
import { amountField, heardIncome, heardNothing, setupVoiceKey } from "../lib/spokenSetup.ts";
import { voiceErrorKey } from "../lib/voice.ts";

assert.equal(amountField(null), "", "an unclear amount stays empty, never 0");
assert.equal(amountField(undefined), "");
assert.equal(amountField(5000000), "50000");
assert.equal(amountField(123450), "1234.50");

const empty = { income: null, bills: [], goals: [] };
assert.equal(heardNothing(empty), true);
assert.equal(heardNothing({ ...empty, income: { next_income_paise: null, next_income_date: "2027-01-01" } }), false);
assert.equal(heardNothing({ ...empty, income: { next_income_paise: null, next_income_date: null } }), true);
assert.equal(heardIncome({ ...empty, income: { next_income_paise: 5000000, next_income_date: null } }), true);
assert.equal(heardNothing({ ...empty, bills: [{ name: "Rent", amount_paise: null, due_date: null, repeats: null }] }), false);

// Every message the recorder can show has its own setup words, in English and in Hindi.
const recorder = readFileSync(new URL("../lib/useVoiceClip.ts", import.meta.url), "utf8");
const keys = new Set([...recorder.matchAll(/"(voice[A-Z]\w+)"/g)].map((m) => m[1]));
for (const err of [{ offline: true }, { silence: true }, { name: "NotAllowedError" }, { name: "NotFoundError" }, { status: 403 }, { code: "SPEND_CAP_REACHED" }, { status: 429 }, { status: 503 }, {}]) {
  keys.add(voiceErrorKey(err));
}
for (const key of [...keys, "voiceFailed", "voiceNoAmount", "voiceTitle", "voiceHint", "voiceConsent", "voiceSending", "voiceIncome", "voiceCheck"]) {
  const own = setupVoiceKey(key);
  const english = t("en-IN", own);
  assert.notEqual(english, own, `${own} has no English text`);
  assert.notEqual(t("hi-IN", own), english, `${own} has no Hindi text`);
  assert.doesNotMatch(english, /spend/i, `${own} talks about a spend`);
}

assert.match(recorder, /next\.onerror = \(\) => \{\s*abortCapture\(\);/, "a broken recording is dropped");

// Every newer language has all of these texts, with the same amounts and the same promise.
const source = Object.fromEntries([...keys].map((key) => [setupVoiceKey(key), t("en-IN", setupVoiceKey(key))]));
for (const code of ["bn", "ta", "te", "kn", "ml", "mr", "gu", "pa", "od"]) {
  const table = JSON.parse(readFileSync(new URL(`../lib/i18n/${code}-IN.json`, import.meta.url), "utf8"));
  for (const key of [...Object.keys(source), "setupVoiceHint", "setupVoiceConsent", "repeatsNeeded", "chooseRepeats"]) assert.ok(table[key], `${code} misses ${key}`);
  for (const amount of ["50,000", "8,000", "20,000", "29"]) assert.ok(table.setupVoiceHint.includes(amount), `${code} hint misses ${amount}`);
  assert.match(table.setupVoiceConsent, /Sarvam.*BachatBol/, `${code} consent`);
}

const page = readFileSync(new URL("../app/setup/page.tsx", import.meta.url), "utf8");
assert.match(page, /process\.env\.NEXT_PUBLIC_VOICE_SETUP === "1"/, "off unless the build turns it on");
const panel = readFileSync(new URL("../components/SetupVoice.tsx", import.meta.url), "utf8");
assert.doesNotMatch(panel, /saveBill|saveGoal|"\/profile"/, "the recording itself saves nothing");

console.log("setup-voice test passed");
