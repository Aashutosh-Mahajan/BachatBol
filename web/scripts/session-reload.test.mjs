import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { otherTabAction } from "../lib/otherTab.ts";
import { homeShouldReload } from "../lib/sessionReload.ts";

assert.equal(homeShouldReload("demo-token"), true);
assert.equal(homeShouldReload(null), false, "a cleared session must not reload Home");
assert.equal(homeShouldReload(""), false);

assert.equal(otherTabAction("a", "a"), "stay");
assert.equal(otherTabAction(null, null), "stay");
assert.equal(otherTabAction("a", "b"), "reload", "another account was opened in another tab");
assert.equal(otherTabAction(null, "b"), "reload", "the first sign-in happened in another tab");
assert.equal(otherTabAction("a", null), "start", "signed out, or storage cleared, in another tab");

// Both request helpers check before they read the token, so a stale form cannot reach another account.
const client = readFileSync(new URL("../lib/api.ts", import.meta.url), "utf8");
assert.equal(client.match(/if \(leftToOtherTab\(\)\) return new Promise[\s\S]{0,400}?getTabToken\(\)/g)?.length, 2);

console.log("session-reload test passed");
