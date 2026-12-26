import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { dayLabel, formatLongDate, formatWaitDate, formatWeekday, weekdayDate } from "../lib/calendar.ts";
import { numberLocale, showDate } from "../lib/dates.ts";

const NEW = ["bn", "gu", "kn", "ml", "mr", "od", "pa", "ta", "te"].map((code) => `${code}-IN`);
const server = JSON.parse(readFileSync(new URL("../../contracts/sentences.json", import.meta.url), "utf8")).months;

for (const lang of NEW) {
  const days = new Set();
  const short = new Set();
  for (let month = 1; month <= 12; month += 1) {
    const iso = `2027-${String(month).padStart(2, "0")}-09`;
    // The same month word as the server's sentence, and digits 0 to 9.
    assert.equal(formatWaitDate(iso, lang), `9 ${server[lang][month - 1]} 2027`);
  }
  for (let day = 1; day <= 7; day += 1) {
    const iso = `2027-02-0${day}`;
    assert.doesNotMatch(weekdayDate(iso, lang), /[A-Za-z]/);
    days.add(weekdayDate(iso, lang).split(",")[0]);
    short.add(dayLabel(iso, "2026-01-01", lang, "x").split(" ")[0]);
  }
  assert.equal(days.size, 7, `${lang} weekdays repeat`);
  assert.equal(short.size, 7, `${lang} short weekdays repeat`);
  assert.equal(numberLocale(lang), "en-IN");
}

// 26 Dec 2026 20:00 UTC is already Sunday 27 Dec in India.
const late = new Date("2026-12-26T20:00:00Z");
assert.equal(formatWeekday("mr-IN", late), "रविवार");
assert.equal(formatLongDate("mr-IN", late), "27 डिसेंबर 2026");
assert.equal(showDate(late, "mr-IN", { month: "short", time: true }, "Asia/Kolkata"), "27 डिसेंबर, 01:30");

// English and Hindi are written by the browser, exactly as before.
for (const lang of ["en-IN", "hi-IN"]) {
  assert.equal(numberLocale(lang), lang);
  assert.equal(
    formatWaitDate("2027-01-25", lang),
    new Intl.DateTimeFormat(lang, { day: "numeric", month: "long", year: "numeric", timeZone: "UTC" }).format(new Date("2027-01-25T12:00:00Z")),
  );
}
console.log("dates ok");
