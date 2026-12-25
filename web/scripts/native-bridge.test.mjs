import assert from "node:assert/strict";
import { appsOffByDefault, PAYMENT_APPS } from "../lib/apps.ts";
import { getNativeBridge, parseNativeStatus, showAndroidAlerts } from "../lib/native.ts";

assert.equal(PAYMENT_APPS.length, 13, "one switch per allowlisted payment app");
assert.equal(appsOffByDefault([]), true, "apps start off");
assert.equal(appsOffByDefault(null), true, "missing status is treated as off");
assert.equal(appsOffByDefault(["com.phonepe.app"]), false, "an enabled app is not the default");

assert.equal(getNativeBridge(null), null, "a normal browser has no bridge");
assert.equal(getNativeBridge({}), null, "missing BachatBolNative stays hidden");
assert.equal(showAndroidAlerts(false, null), false, "hide Android settings in a browser");
assert.equal(showAndroidAlerts(true, { postMessage() {}, onmessage: null }), false, "hide Android settings in a demo");
assert.equal(
  showAndroidAlerts(false, { postMessage() {}, onmessage: null }),
  true,
  "show Android settings only with the bridge and a private account",
);

assert.equal(parseNativeStatus({}), null, "empty status is not usable");
assert.equal(parseNativeStatus({ enabledApps: "none" }), null, "malformed enabledApps is not usable");
assert.deepEqual(parseNativeStatus({ enabledApps: [] })?.enabledApps, []);

console.log("native-bridge test passed");
