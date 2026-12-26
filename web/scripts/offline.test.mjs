import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";

const read = (path) => readFileSync(new URL(path, import.meta.url), "utf8");

assert.equal(existsSync(new URL("../public/offline.html", import.meta.url)), true, "offline.html is missing");
const offline = read("../public/offline.html");
assert.match(offline, /You are offline/);
assert.match(offline, /आप ऑफ़लाइन हैं/);
assert.match(offline, /Try again|Retry|फिर कोशिश/);
assert.doesNotMatch(offline, /₹|1900|30000|bachatbol\.token|account data/i);

assert.equal(existsSync(new URL("../public/sw.js", import.meta.url)), true, "sw.js is missing");
const sw = read("../public/sw.js");
assert.match(sw, /skipWaiting/);
assert.match(sw, /clients\.claim/);
assert.match(sw, /offline\.html/);
assert.match(sw, /mode !== ["']navigate["']|request\.mode === ["']navigate["']/);
assert.doesNotMatch(sw, /cache\.put\(/);
assert.doesNotMatch(sw, /\/account|\/ledger|\/speech|\/_next\//);

assert.equal(existsSync(new URL("../public/manifest.webmanifest", import.meta.url)), true, "manifest is missing");
const manifest = JSON.parse(read("../public/manifest.webmanifest"));
assert.equal(manifest.name, "BachatBol");
assert.equal(manifest.start_url, "/");
assert.ok(Array.isArray(manifest.icons) && manifest.icons.length > 0);
assert.ok(manifest.icons.some((icon) => String(icon.src).includes("icon")));

const layout = read("../app/layout.tsx");
assert.match(layout, /manifest\.webmanifest/);
assert.match(layout, /RegisterSW/);
const register = read("../components/RegisterSW.tsx");
assert.match(register, /sw\.js/);
assert.match(register, /updateViaCache/);

console.log("offline test passed");
