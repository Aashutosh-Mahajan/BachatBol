import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import bn from "../lib/i18n/bn-IN.json" with { type: "json" };
import gu from "../lib/i18n/gu-IN.json" with { type: "json" };
import kn from "../lib/i18n/kn-IN.json" with { type: "json" };
import ml from "../lib/i18n/ml-IN.json" with { type: "json" };
import mr from "../lib/i18n/mr-IN.json" with { type: "json" };
import od from "../lib/i18n/od-IN.json" with { type: "json" };
import pa from "../lib/i18n/pa-IN.json" with { type: "json" };
import ta from "../lib/i18n/ta-IN.json" with { type: "json" };
import te from "../lib/i18n/te-IN.json" with { type: "json" };
import { fill, t } from "../lib/copy.ts";
import { deviceLang, isBeta, isLang } from "../lib/langs.ts";

const ALLOWED = ["Restricted settings", "BachatBol", "Android", "Sarvam", "UPI", "OTP"];
const TABLES = { bn, gu, kn, ml, mr, od, pa, ta, te };

for (const [code, table] of Object.entries(TABLES)) {
  for (const [key, value] of Object.entries(table)) {
    let text = String(value).replace(/\{[^}]+\}/g, " ");
    for (const phrase of ALLOWED) text = text.split(phrase).join(" ");
    assert.doesNotMatch(text, /(?![0-9])\p{Nd}/u, `${code} ${key} uses other digits than the amounts: ${value}`);
    const latin = text.match(/[A-Za-z]+/g);
    assert.equal(latin, null, `${code} ${key} still has Latin: ${latin} in ${value}`);
  }
}

assert.equal(isLang("ta-IN"), true);
assert.equal(isLang("fr-FR"), false);
assert.equal(isBeta("hi-IN"), false);
assert.equal(isBeta("ta-IN"), true);
assert.equal(deviceLang(["ta-IN", "en-US"]), "ta-IN");
assert.equal(deviceLang(["or-IN"]), "od-IN");
assert.equal(deviceLang(["fr-FR"]), "en-IN");

assert.equal(t("en-IN", "tryDemo"), "Try demo");
assert.equal(t("hi-IN", "tryDemo"), "डेमो आज़माएँ");
assert.notEqual(t("ta-IN", "tryDemo"), "Try demo");
assert.equal(t("ta-IN", "missing-key-xyz"), "missing-key-xyz");
assert.equal(fill("en-IN", "ageMinutes", { n: 5 }), "5 min ago");
assert.equal(fill("hi-IN", "ageMinutes", { n: 5 }), "5 मिनट पहले");
assert.notEqual(t("bn-IN", "amountInvalid"), "Enter a valid amount.");
assert.equal(fill("en-IN", "amountTo", { from: "₹10", to: "₹4" }), "₹10 → ₹4");
assert.equal(fill("ta-IN", "amountTo", { from: "₹10", to: "₹4" }), "₹10 → ₹4");
assert.equal(t("ta-IN", "hasToLast").includes("₹"), false);
assert.equal(t("ta-IN", "headLowest").includes("₹"), false);

console.log("languages test passed");

// Both request helpers tell the server which language to answer errors in.
const client = readFileSync(new URL("../lib/api.ts", import.meta.url), "utf8");
assert.equal(client.match(/Language: options\.lang,/g)?.length, 2);
