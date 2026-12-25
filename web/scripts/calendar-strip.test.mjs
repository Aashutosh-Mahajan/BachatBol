import { dayStrip } from "../lib/calendar.ts";

function assert(cond, message) {
  if (!cond) throw new Error(message);
}

assert(dayStrip(null, "2027-01-04", "2026-12-25") == null, "missing days_left hides the strip");
assert(dayStrip(10, null, "2026-12-25") == null, "missing income date hides the strip");

const ten = dayStrip(10, "2027-01-04", "2026-12-25");
assert(ten && ten.length === 11, "10 days left shows today through the day before income, plus income");
assert(ten[0].day === 25 && ten[0].income === false, "strip starts on today");
assert(ten[ten.length - 1].day === 4 && ten[ten.length - 1].income === true, "strip ends on the income day");

const long = dayStrip(20, "2027-01-14", "2026-12-25");
assert(long && long.length === 6, "more than 12 days shows today, next few days, a gap, and income");
assert(long[0].day === 25 && long[3].day === 28 && long[4].gap && long[5].day === 14 && long[5].income, "long strip keeps a gap before the income day");

console.log("calendar-strip ok");
