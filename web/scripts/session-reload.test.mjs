import assert from "node:assert/strict";
import { homeShouldReload } from "../lib/sessionReload.ts";

assert.equal(homeShouldReload("demo-token"), true);
assert.equal(homeShouldReload(null), false, "a cleared session must not reload Home");
assert.equal(homeShouldReload(""), false);

console.log("session-reload test passed");
