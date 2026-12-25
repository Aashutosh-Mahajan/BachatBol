/** Parse a typed rupee amount into integer paise. UI never computes money beyond this. */
function groupedInteger(text: string): boolean {
  if (/^\d+$/.test(text)) return true;
  if (/^\d{1,3}(,\d{3})+$/.test(text)) return true;
  return /^\d{1,2}(,\d{2})+,\d{3}$/.test(text);
}

export function parseRupeesToPaise(
  value: string,
  options: { allowNegative?: boolean } = {},
): number | null {
  let text = value.trim();
  if (!text) return null;
  text = text.replace(/^(₹|rs\.?|inr)\s*/i, "");
  text = text.trim();
  if (/\d\s+\d/.test(text)) return null;
  text = text.replace(/\s+/g, "");
  let sign = 1;
  if (text.startsWith("-") || text.startsWith("−")) {
    if (!options.allowNegative) return null;
    sign = -1;
    text = text.slice(1);
    text = text.replace(/^(₹|rs\.?|inr)/i, "");
  }
  if ((text.match(/\./g) ?? []).length > 1) return null;
  const [whole, frac] = text.split(".");
  if (frac != null && !/^\d{1,2}$/.test(frac)) return null;
  if (!groupedInteger(whole)) return null;
  const rupees = whole.replace(/,/g, "");
  const paise = Number(rupees) * 100 + Number(((frac ?? "") + "00").slice(0, 2));
  if (!Number.isSafeInteger(paise)) return null;
  return sign * paise;
}

export function todayIstDate(now = new Date()): string {
  return new Intl.DateTimeFormat("en-CA", {
    timeZone: "Asia/Kolkata",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).format(now);
}
