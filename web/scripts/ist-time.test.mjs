import assert from "node:assert/strict";
import { toIstIso } from "../lib/ist.ts";

const twoAmIst = new Date("2026-12-24T20:30:00.000Z");
assert.equal(toIstIso(twoAmIst), "2026-12-25T02:00:00.000+05:30");

const buggy = twoAmIst.toISOString().replace("Z", "+05:30");
assert.equal(buggy, "2026-12-24T20:30:00.000+05:30");
assert.notEqual(toIstIso(twoAmIst), buggy);

const afternoon = new Date("2026-12-25T09:15:00.000Z");
assert.equal(toIstIso(afternoon), "2026-12-25T14:45:00.000+05:30");

console.log("ist-time test passed: 02:00 IST stays on 25 Dec, not labelled UTC");
