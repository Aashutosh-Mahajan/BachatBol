import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const payments = readFileSync(new URL("../components/Payments.tsx", import.meta.url), "utf8");
const spending = readFileSync(new URL("../app/spending/page.tsx", import.meta.url), "utf8");

assert.match(payments, /onChanged\?: \(\) => void/);
assert.match(payments, /state\.retry\(\);\s*onChanged\?\.\(\);/);
assert.match(spending, /onChanged=\{\(\) => state\.retry\(\)\}/);

console.log("spending-undo test passed");
