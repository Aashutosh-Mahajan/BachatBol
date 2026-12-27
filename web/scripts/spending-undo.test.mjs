import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const payments = readFileSync(new URL("../components/Payments.tsx", import.meta.url), "utf8");
const spending = readFileSync(new URL("../app/spending/page.tsx", import.meta.url), "utf8");

assert.match(payments, /onChanged\?: \(\) => void/);
assert.match(payments, /state\.retry\(\);\s*onChanged\?\.\(\);/);
// Edit, split and delete all refresh the totals above the list.
assert.match(payments, /onSaved=\{changed\}/);
assert.equal(payments.match(/^ {6}changed\(\);$/gm)?.length, 2);
assert.match(spending, /onChanged=\{\(\) => state\.retry\(\)\}/);

console.log("spending-undo test passed");
