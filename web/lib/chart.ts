type Day = { date: string; balance_paise: number; income_paise: number; bills: { amount_paise: number }[] };
type Path = { days: Day[] } | null;

export type Bar = { date: string; total: number; left: number; used: number; short: number };

/** Days without a payday in sight. */
const FALLBACK_DAYS = 14;

/**
 * One bar a day, up to the day before payday, or further when buying later.
 * The server sends both paths, so nothing is subtracted here twice: left is the balance
 * after buying, used is the part the purchase took, short is money that is not there.
 */
export function chartBars(base: Path, after: Path, buyOn: string | null): Bar[] {
  if (!base) return [];
  const payday = base.days.findIndex((day, index) => index > 0 && day.income_paise > 0);
  let end = payday > 0 ? payday : FALLBACK_DAYS;
  const buy = buyOn ? base.days.findIndex((day) => day.date === buyOn) : -1;
  if (buy >= end) end = buy + 1;
  const later = new Map(after?.days.map((day) => [day.date, day.balance_paise]));
  return base.days.slice(0, end).map((day) => {
    const balance = later.get(day.date) ?? day.balance_paise;
    const total = Math.max(day.balance_paise, 0);
    const left = Math.min(Math.max(balance, 0), total);
    return { date: day.date, total, left, used: total - left, short: Math.max(-balance, 0) };
  });
}

/** The first day, the biggest bill and the last day get a label. */
export function labelledDays(base: Path, bars: Bar[]): number[] {
  const last = bars.length - 1;
  let big = -1;
  let most = 0;
  base?.days.slice(1, last).forEach((day, index) => {
    const bills = day.bills.reduce((sum, bill) => sum + bill.amount_paise, 0);
    if (bills > most) [most, big] = [bills, index + 1];
  });
  return [...new Set([0, big, last])].filter((index) => index >= 0);
}

/** Shares of the chart height, in percent. A huge shortfall is cut off so the other bars stay readable. */
export function chartScale(bars: Bar[]) {
  const up = Math.max(...bars.map((bar) => bar.total), 1);
  const down = Math.min(Math.max(...bars.map((bar) => bar.short), 0), up * 0.35);
  const share = (paise: number) => (paise / (up + down)) * 100;
  return { zero: share(down), height: share, short: (paise: number) => share(Math.min(paise, down)) };
}
