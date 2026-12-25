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

// Ensure EN and HI have identical keys and no empty values.
const enKeys = Object.keys(RECOVERY_COPY["en-IN"]).sort();
const hiKeys = Object.keys(RECOVERY_COPY["hi-IN"]).sort();
assert.deepEqual(hiKeys, enKeys);
for (const k of enKeys) {
  assert.ok(RECOVERY_COPY["en-IN"][k].length > 0, `missing en-IN ${k}`);
  assert.ok(RECOVERY_COPY["hi-IN"][k].length > 0, `missing hi-IN ${k}`);
}

console.log(`recovery-code.test.mjs: ${enKeys.length} keys & Crockford Base32 format checks passed`);
