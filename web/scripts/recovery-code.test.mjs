import assert from "node:assert/strict";
import {
  formatRecoveryCode,
  isValidRecoveryCodeFormat,
  normalizeRecoveryCode,
  RECOVERY_COPY,
} from "../lib/recovery.ts";

// 26 Crockford Base32 chars (0-9, A-Z excluding I, L, O, U)
const VALID_26 = "0123456789ABCDEFGHJKMNPQRS";
assert.equal(VALID_26.length, 26);
assert.equal(isValidRecoveryCodeFormat(VALID_26), true);
assert.equal(isValidRecoveryCodeFormat("01234-56789 abcde-fghjk-mnpqrs"), true);
assert.equal(normalizeRecoveryCode("01234-56789 abcde-fghjk-mnpqrs"), VALID_26);
assert.equal(formatRecoveryCode(VALID_26), "01234-56789-ABCDE-FGHJK-MNPQRS");
assert.equal(isValidRecoveryCodeFormat(""), false);
assert.equal(isValidRecoveryCodeFormat("too-short"), false);
assert.equal(isValidRecoveryCodeFormat("ILOU" + "A".repeat(22)), false);

// Every screen language has every text, in its own script, with no digits or Latin letters.
const SCRIPTS = {
  "en-IN": "Latin", "hi-IN": "Devanagari", "mr-IN": "Devanagari", "bn-IN": "Bengali", "ta-IN": "Tamil",
  "te-IN": "Telugu", "kn-IN": "Kannada", "ml-IN": "Malayalam", "gu-IN": "Gujarati", "pa-IN": "Gurmukhi", "od-IN": "Oriya",
};
assert.deepEqual(Object.keys(RECOVERY_COPY).sort(), Object.keys(SCRIPTS).sort());
const enKeys = Object.keys(RECOVERY_COPY["en-IN"]).sort();
for (const [lang, script] of Object.entries(SCRIPTS)) {
  assert.deepEqual(Object.keys(RECOVERY_COPY[lang]).sort(), enKeys, lang);
  const wrong = new RegExp(`\\p{N}|(?!\\p{Script=${script}})\\p{L}`, "u");
  for (const k of enKeys) {
    assert.ok(RECOVERY_COPY[lang][k].trim().length > 0, `missing ${lang} ${k}`);
    assert.doesNotMatch(RECOVERY_COPY[lang][k], wrong, `${lang} ${k}`);
  }
}

console.log(`recovery-code.test.mjs: ${enKeys.length} keys in ${Object.keys(SCRIPTS).length} languages & Crockford Base32 format checks passed`);
