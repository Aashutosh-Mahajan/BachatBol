import assert from "node:assert/strict";
import { samplesAllowed } from "../lib/sampleGuard.ts";
import { captureOffConfirmed, disableAllApps } from "../lib/captureOff.ts";

assert.equal(samplesAllowed({ demo: true, token: "demo-token", mock: false }), true);
assert.equal(samplesAllowed({ demo: false, token: "private-token", mock: false }), false, "private session refuses samples");
assert.equal(samplesAllowed({ demo: true, token: null, mock: false }), false);
assert.equal(samplesAllowed({ demo: true, token: "demo-token", mock: true }), false);

assert.equal(captureOffConfirmed({ enabledApps: [] }), true);
assert.equal(captureOffConfirmed({ enabledApps: ["com.google.android.apps.nbu.paisa.user"] }), false);
assert.equal(captureOffConfirmed(null), false, "missing status is not a confirmed off");

const calls = [];
disableAllApps(["a", "b"], (pkg, enabled) => calls.push([pkg, enabled]));
assert.deepEqual(calls, [
  ["a", false],
  ["b", false],
]);

console.log("session-guard test passed");
