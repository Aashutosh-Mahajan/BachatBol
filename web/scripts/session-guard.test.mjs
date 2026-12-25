import assert from "node:assert/strict";
import { samplesAllowed } from "../lib/sampleGuard.ts";
import {
  captureOffConfirmed,
  clearPendingOff,
  disableAllApps,
  consentPostAllowed,
  pendingOff,
  pendingRetryAllowed,
  rememberPendingOff,
} from "../lib/captureOff.ts";

const store = new Map();
globalThis.localStorage = {
  getItem: (key) => (store.has(key) ? store.get(key) : null),
  setItem: (key, value) => {
    store.set(key, String(value));
  },
  removeItem: (key) => {
    store.delete(key);
  },
};
globalThis.window = globalThis;

assert.equal(samplesAllowed({ demo: true, token: "demo-token", mock: false }), true);
assert.equal(samplesAllowed({ demo: false, token: "private-token", mock: false }), false, "private session refuses samples");
assert.equal(samplesAllowed({ demo: true, token: null, mock: false }), false);
assert.equal(samplesAllowed({ demo: true, token: "demo-token", mock: true }), false);

assert.equal(captureOffConfirmed({ enabledApps: [] }), true);
assert.equal(captureOffConfirmed({ enabledApps: ["com.google.android.apps.nbu.paisa.user"] }), false);
assert.equal(captureOffConfirmed(null), false, "missing status is not a confirmed off");
assert.equal(captureOffConfirmed({}), false, "missing enabledApps is not a confirmed off");
assert.equal(captureOffConfirmed({ enabledApps: "none" }), false, "malformed enabledApps is not a confirmed off");

const calls = [];
disableAllApps(["a", "b"], (pkg, enabled) => calls.push([pkg, enabled]));
assert.deepEqual(calls, [
  ["a", false],
  ["b", false],
]);

assert.equal(
  pendingRetryAllowed({ demo: false, accountId: "acct-1", pendingPurposes: ["notification_capture"] }),
  true,
);
assert.equal(
  pendingRetryAllowed({ demo: true, accountId: "acct-1", pendingPurposes: ["notification_capture"] }),
  false,
  "demo must not consume a private pending retry",
);
assert.equal(
  pendingRetryAllowed({ demo: false, accountId: "acct-2", pendingPurposes: [] }),
  false,
  "another account must not consume the pending retry",
);

rememberPendingOff("notification_capture", "acct-A");
rememberPendingOff("sarvam_text", "acct-B");
assert.deepEqual(pendingOff("acct-A"), ["notification_capture"], "B's failed revoke must not drop A's pending retry");
assert.deepEqual(pendingOff("acct-B"), ["sarvam_text"]);
clearPendingOff("sarvam_text", "acct-B");
assert.deepEqual(pendingOff("acct-A"), ["notification_capture"], "clearing B must leave A's pending retry");
assert.deepEqual(pendingOff("acct-B"), []);

assert.equal(
  consentPostAllowed({ demo: false, capturedAccountId: "acct-A", activeAccountId: "acct-A" }),
  true,
);
assert.equal(
  consentPostAllowed({ demo: true, capturedAccountId: "acct-A", activeAccountId: null }),
  false,
  "demo must not POST a private consent turn-off",
);
assert.equal(
  consentPostAllowed({ demo: false, capturedAccountId: "acct-A", activeAccountId: "acct-B" }),
  false,
  "another private account must not POST A's consent turn-off",
);

const capturedAccountId = "acct-A";
let demo = false;
let activeAccountId = "acct-A";
await new Promise((resolve) => setTimeout(resolve, 20));
demo = true;
activeAccountId = null;
assert.equal(
  consentPostAllowed({ demo, capturedAccountId, activeAccountId }),
  false,
  "switching session during the bridge wait must block the POST",
);
rememberPendingOff("notification_capture", capturedAccountId);
assert.deepEqual(pendingOff("acct-A"), ["notification_capture"], "A's pending entry stays after a session switch");

console.log("session-guard test passed");
