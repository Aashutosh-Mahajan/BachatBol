import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const shell = readFileSync(new URL("../components/Shell.tsx", import.meta.url), "utf8");
const legal = readFileSync(new URL("../components/Legal.tsx", import.meta.url), "utf8");
const settings = readFileSync(new URL("../app/settings/page.tsx", import.meta.url), "utf8");

// Hold the saved language until the browser has read it, so Hindi does not open in English.
assert.match(shell, /useLayoutEffect/);
assert.match(shell, /langReady/);
assert.match(legal, /useLayoutEffect/);
assert.match(legal, /langReady/);

// Demo Settings must not show Delete this account before the session type is known.
assert.match(settings, /sessionKnown/);
assert.match(settings, /sessionKnown && !demo/);

console.log("first-paint test passed");
