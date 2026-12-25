import { fill, type Lang } from "./copy";
import { numberLocale, showDate } from "./dates";

/** Display only. Does not apply money rules. */
export function formatPaise(paise: number, lang: Lang): string {
  const rupees = paise / 100;
  const fraction = paise % 100 === 0 ? 0 : 2;
  return new Intl.NumberFormat(numberLocale(lang), {
    style: "currency",
    currency: "INR",
    minimumFractionDigits: fraction,
    maximumFractionDigits: fraction,
  }).format(rupees);
}

export function formatAge(minutes: number | null, lang: Lang): string {
  if (minutes == null) return fill(lang, "ageUnknown", {});
  if (minutes < 60) return fill(lang, "ageMinutes", { n: minutes });
  const hours = Math.floor(minutes / 60);
  if (hours < 48) return fill(lang, "ageHours", { n: hours });
  const days = Math.floor(hours / 24);
  return fill(lang, "ageDays", { n: days });
}

export function formatWhen(iso: string, lang: Lang): string {
  return showDate(new Date(iso), lang, { month: "short", time: true }, "Asia/Kolkata");
}

export { toIstIso } from "./ist";

export function uuid(): string {
  if (typeof crypto !== "undefined" && crypto.randomUUID) {
    return crypto.randomUUID();
  }
  return "00000000-0000-4000-8000-" + Date.now().toString(16).padStart(12, "0");
}
