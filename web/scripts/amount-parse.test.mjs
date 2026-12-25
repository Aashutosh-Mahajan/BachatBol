import assert from "node:assert/strict";
import { parseRupeesToPaise } from "../lib/amount.ts";

assert.equal(parseRupeesToPaise("500"), 50000);
assert.equal(parseRupeesToPaise("1,20,000"), 12000000);
assert.equal(parseRupeesToPaise("₹1,20,000"), 12000000);
assert.equal(parseRupeesToPaise("₹120000"), 12000000);
assert.equal(parseRupeesToPaise("Rs 1,20,000.50"), 12000050);
assert.equal(parseRupeesToPaise("1,200"), 120000);
assert.equal(parseRupeesToPaise("1,200,000"), 120000000);
assert.equal(parseRupeesToPaise("  ₹ 2,000  "), 200000);
assert.equal(parseRupeesToPaise("-500", { allowNegative: true }), -50000);
assert.equal(parseRupeesToPaise("-1,500", { allowNegative: true }), -150000);
assert.equal(parseRupeesToPaise("₹-1,200.25", { allowNegative: true }), -120025);
assert.equal(parseRupeesToPaise("-500"), null, "spend amounts stay non-negative");
assert.equal(parseRupeesToPaise("12.345"), null, "more than 2 decimals is unclear");
assert.equal(parseRupeesToPaise("1.2.3"), null, "a second dot is refused");
assert.equal(parseRupeesToPaise("1,5"), null, "bad grouping");
assert.equal(parseRupeesToPaise("12,50"), null, "bad grouping");
assert.equal(parseRupeesToPaise("1 2"), null, "spaces between digits");
assert.equal(parseRupeesToPaise("12,00,00"), null, "bad grouping");
assert.equal(parseRupeesToPaise("1,20,00.0.1"), null);
assert.equal(parseRupeesToPaise("abc"), null);
assert.equal(parseRupeesToPaise(""), null);
assert.equal(parseRupeesToPaise("1e3"), null);

console.log("amount-parse test passed");
