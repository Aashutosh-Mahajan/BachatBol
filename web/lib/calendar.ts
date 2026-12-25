import type { Lang } from "./copy";

/** Calendar date in Asia/Kolkata, as YYYY-MM-DD. */
export function istYmd(date: Date = new Date()): string {
  const parts = Object.fromEntries(
    new Intl.DateTimeFormat("en-GB", {
      timeZone: "Asia/Kolkata",
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
    })
      .formatToParts(date)
      .map((part) => [part.type, part.value]),
  );
  return `${parts.year}-${parts.month}-${parts.day}`;
}

export function formatWeekday(lang: Lang, date: Date = new Date()): string {
  return new Intl.DateTimeFormat(lang === "hi-IN" ? "hi-IN" : "en-IN", {
    weekday: "long",
    timeZone: "Asia/Kolkata",
  }).format(date);
}

export function formatLongDate(lang: Lang, date: Date = new Date()): string {
  return new Intl.DateTimeFormat(lang === "hi-IN" ? "hi-IN" : "en-IN", {
    day: "numeric",
    month: "long",
    year: "numeric",
    timeZone: "Asia/Kolkata",
  }).format(date);
}

export function formatWaitDate(isoDate: string, lang: Lang): string {
  const [year, month, day] = isoDate.slice(0, 10).split("-").map(Number);
  if (!year || !month || !day) return isoDate;
  const date = new Date(Date.UTC(year, month - 1, day, 12));
  return new Intl.DateTimeFormat(lang === "hi-IN" ? "hi-IN" : "en-IN", {
    day: "numeric",
    month: "long",
    year: "numeric",
    timeZone: "UTC",
  }).format(date);
}

export function formatDayMonth(isoDate: string, lang: Lang): string {
  const [year, month, day] = isoDate.slice(0, 10).split("-").map(Number);
  if (!year || !month || !day) return isoDate;
  const date = new Date(Date.UTC(year, month - 1, day, 12));
  return new Intl.DateTimeFormat(lang === "hi-IN" ? "hi-IN" : "en-IN", {
    day: "numeric",
    month: "short",
    timeZone: "UTC",
  }).format(date);
}

function parseYmd(ymd: string): { y: number; m: number; d: number } | null {
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(ymd.slice(0, 10));
  if (!match) return null;
  return { y: Number(match[1]), m: Number(match[2]), d: Number(match[3]) };
}

function addDays(ymd: string, days: number): string | null {
  const parts = parseYmd(ymd);
  if (!parts) return null;
  const date = new Date(Date.UTC(parts.y, parts.m - 1, parts.d + days, 12));
  const y = date.getUTCFullYear();
  const m = String(date.getUTCMonth() + 1).padStart(2, "0");
  const d = String(date.getUTCDate()).padStart(2, "0");
  return `${y}-${m}-${d}`;
}

function dayNumber(ymd: string): number | null {
  const parts = parseYmd(ymd);
  return parts ? parts.d : null;
}

export type StripDay = { day: number | null; income: boolean; gap?: boolean };

/**
 * Day strip from the API's days_left and next_income_date.
 * Hide the strip when either value is missing.
 * More than 12 days: today, the next few days, then the income day.
 */
export function dayStrip(
  daysLeft: number | null,
  nextIncomeDate: string | null,
  today: string = istYmd(),
): StripDay[] | null {
  if (daysLeft == null || !nextIncomeDate) return null;
  const income = nextIncomeDate.slice(0, 10);
  if (!parseYmd(today) || !parseYmd(income) || daysLeft < 0) return null;

  const days: StripDay[] = [];
  if (daysLeft > 12) {
    for (let i = 0; i < 4; i += 1) {
      const ymd = addDays(today, i);
      const day = ymd ? dayNumber(ymd) : null;
      if (day == null) return null;
      days.push({ day, income: false });
    }
    days.push({ day: null, income: false, gap: true });
  } else {
    for (let i = 0; i < daysLeft; i += 1) {
      const ymd = addDays(today, i);
      const day = ymd ? dayNumber(ymd) : null;
      if (day == null) return null;
      days.push({ day, income: false });
    }
  }
  const incomeDay = dayNumber(income);
  if (incomeDay == null) return null;
  days.push({ day: incomeDay, income: true });
  return days;
}

/** Short name for a chart day: Today, or Tue 29. */
export function dayLabel(isoDate: string, today: string, lang: Lang): string {
  if (isoDate === today) return lang === "hi-IN" ? "आज" : "Today";
  const parts = parseYmd(isoDate);
  if (!parts) return isoDate;
  const date = new Date(Date.UTC(parts.y, parts.m - 1, parts.d, 12));
  const weekday = new Intl.DateTimeFormat(lang, { weekday: "short", timeZone: "UTC" }).format(date);
  return `${weekday} ${parts.d}`;
}

/** Tuesday, 29 December. */
export function weekdayDate(isoDate: string, lang: Lang): string {
  const parts = parseYmd(isoDate);
  if (!parts) return isoDate;
  const date = new Date(Date.UTC(parts.y, parts.m - 1, parts.d, 12));
  const show = (options: Intl.DateTimeFormatOptions) =>
    new Intl.DateTimeFormat(lang, { ...options, timeZone: "UTC" }).format(date);
  return `${show({ weekday: "long" })}, ${show({ day: "numeric", month: "long" })}`;
}

/** 4 January. */
export function dayMonthLong(isoDate: string, lang: Lang): string {
  return weekdayDate(isoDate, lang).split(", ").slice(1).join(", ") || isoDate;
}
