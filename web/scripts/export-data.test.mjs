import assert from "node:assert/strict";
import { paymentsCsv } from "../lib/exportData.ts";

const tx = {
  event_time: "2026-12-26T09:15:00+05:30", merchant: 'राजू "Tea", Corner', amount_paise: 123405, direction: "debit",
  txn_type: "spend", status: "success", category: "food", essential: false, source: "manual", ref_id: null, account_last4: null,
};
const csv = paymentsCsv({ transactions: [tx, { ...tx, merchant: '=HYPERLINK("http://bad")', amount_paise: 5 }] });
const lines = csv.split("\r\n");
assert.ok(csv.startsWith("\ufeffevent_time,merchant,amount_rupees"));
assert.equal(lines.length, 4);
assert.ok(lines[1].includes('"राजू ""Tea"", Corner",1234.05,'));
assert.ok(lines[2].includes(`"'=HYPERLINK(""http://bad"")",0.05,`), "a shop name must not run as a formula");
console.log("export-data test passed");
