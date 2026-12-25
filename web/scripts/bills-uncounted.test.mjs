import assert from "node:assert/strict";
import { billsStillUncounted, rememberNoBills } from "../lib/billsNote.ts";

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
localStorage.setItem("bachatbol.account", "acct-1");

const none = { data: { items: [] }, sample: false, missing: false };
const one = { data: { items: [{ id: "bill-1" }] }, sample: false, missing: false };

assert.equal(billsStillUncounted(null), false);
assert.equal(billsStillUncounted(none), true);
rememberNoBills();
assert.equal(billsStillUncounted(none), false);
assert.equal(billsStillUncounted(one), false);

console.log("bills-uncounted test passed");
