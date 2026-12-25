/** Parse a typed rupee amount into integer paise. UI never computes money beyond this. */
export function parseRupeesToPaise(
  value: string,
  options: { allowNegative?: boolean } = {},
): number | null {
  let text = value.trim();
  if (!text) return null;
  text = text.replace(/^(₹|rs\.?|inr)\s*/i, "");
  text = text.replace(/\s+/g, "");
  text = text.replace(/,/g, "");
  let sign = 1;
  if (text.startsWith("-") || text.startsWith("−")) {
    if (!options.allowNegative) return null;
    sign = -1;
    text = text.slice(1);
    text = text.replace(/^(₹|rs\.?|inr)/i, "");
  }
  if (!/^\d+(\.\d{1,2})?$/.test(text)) return null;
  const [rupees, frac = ""] = text.split(".");
  const paise = Number(rupees) * 100 + Number((frac + "00").slice(0, 2));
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
