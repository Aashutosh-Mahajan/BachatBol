import type { Lang } from "./copy";

/** Display only. Does not apply money rules. */
export function formatPaise(paise: number, lang: Lang): string {
  const rupees = paise / 100;
  const fraction = paise % 100 === 0 ? 0 : 2;
  return new Intl.NumberFormat(lang === "hi-IN" ? "hi-IN" : "en-IN", {
    style: "currency",
    currency: "INR",
    minimumFractionDigits: fraction,
    maximumFractionDigits: fraction,
  }).format(rupees);
}

export function formatAge(minutes: number | null, lang: Lang): string {
  if (minutes == null) {
    return lang === "hi-IN" ? "बैलेंस का समय अज्ञात" : "Balance age unknown";
  }
  if (minutes < 60) {
    return lang === "hi-IN" ? `${minutes} मिनट पहले` : `${minutes} min ago`;
  }
  const hours = Math.floor(minutes / 60);
  if (hours < 48) {
    return lang === "hi-IN" ? `${hours} घंटे पहले` : `${hours} h ago`;
  }
  const days = Math.floor(hours / 24);
  return lang === "hi-IN" ? `${days} दिन पहले` : `${days} days ago`;
}

export function formatWhen(iso: string, lang: Lang): string {
  const date = new Date(iso);
  return new Intl.DateTimeFormat(lang === "hi-IN" ? "hi-IN" : "en-IN", {
    day: "numeric",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
    timeZone: "Asia/Kolkata",
  }).format(date);
}

export { toIstIso } from "./ist";

export function uuid(): string {
  if (typeof crypto !== "undefined" && crypto.randomUUID) {
    return crypto.randomUUID();
  }
  return "00000000-0000-4000-8000-" + Date.now().toString(16).padStart(12, "0");
}
