import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { chartBars, chartScale, labelledDays } from "../lib/chart.ts";

const all = JSON.parse(readFileSync(new URL("../lib/samples/insights.json", import.meta.url), "utf8")).forecast;
const bars = (key) => chartBars(all[key].base, all[key].with_purchase, all[key].purchase?.buy_on ?? null);

// Headphones, Rs 2,000: only Rs 2,000 is used, once.
const headphones = bars("headphones:today");
assert.equal(headphones.length, 10);
assert.ok(headphones.every((bar) => bar.used === 200000 && bar.short === 0));
assert.equal(headphones.at(-1).left, 1600000);

// The phone runs out on rent day. What is left and used always adds up to the balance.
const phone = bars("phone:today");
assert.equal(phone[3].short, 460000);
assert.equal(phone[2].short, 0);
for (const bar of [...phone, ...headphones, ...bars("scooter:today")]) assert.equal(bar.left + bar.used, bar.total);

// Buying on payday shows payday, and no purchase shows no striped part.
assert.equal(bars("phone:payday").length, 11);
assert.ok(bars("none").every((bar) => bar.used === 0 && bar.short === 0));

assert.deepEqual(labelledDays(all["phone:today"].base, phone), [0, 3, 9]);
for (const key of Object.keys(all)) {
  const rows = bars(key);
  const scale = chartScale(rows);
  for (const bar of rows) {
    assert.ok(scale.zero + scale.height(bar.total) <= 100.001, key);
    assert.ok(scale.short(bar.short) <= scale.zero + 0.001, key);
  }
}
assert.deepEqual(chartBars(null, null, null), []);
console.log("forecast chart: ok");
