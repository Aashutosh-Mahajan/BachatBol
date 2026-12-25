import { api, ApiError, usingMock } from "./api";
import type { Lang } from "./copy";
import { isDemo } from "./session";

export type ForecastDay = {
  date: string;
  safe_paise: number;
  balance_paise: number;
  bills: { bill_id: string | null; name: string; amount_paise: number }[];
  income_paise: number;
};

type Path = {
  days: ForecastDay[];
  lowest: { date: string; balance_paise: number } | null;
  runs_out_on: string | null;
};

export type Forecast = {
  status: string;
  missing: string[];
  message_text: string;
  base: Path | null;
  purchase: { item: string; price_paise: number; buy_on: string } | null;
  with_purchase: Path | null;
};

export type Spending = {
  status: string;
  finding_text: string;
  this_month_total_paise: number;
  last_month_total_paise: number | null;
  items: { category: string; this_month_paise: number; last_month_paise: number | null }[];
};

export type LeakList = {
  status: string;
  total_yearly_paise: number;
  items: {
    id: string;
    merchant: string | null;
    finding_text: string;
    next_step_text: string;
    yearly_paise: number;
    monthly_paise: number;
  }[];
};

export type GoalList = {
  items: {
    id: string;
    name: string;
    target_paise: number;
    target_date: string | null;
    saved_paise: number;
    status: string;
  }[];
};

export type Insight<T> = { data: T; sample: boolean };

export type DemoItem = "phone" | "headphones" | "scooter";
export type Purchase = { sample: DemoItem; when: "today" | "payday"; item: string; price_paise: number; buy_on: string };

/** Worked out by services/ from the demo account, so no amount here is made up. */
async function samples() {
  return (await import("./samples/insights.json")).default;
}

const list = (value: unknown, key: string) =>
  typeof value === "object" && value !== null && Array.isArray((value as Record<string, unknown>)[key]);

/** Sample numbers only in sample mode, or in a demo when the server has no such route yet. Never for a real account. */
async function load<T>(
  path: string,
  lang: Lang,
  valid: (value: unknown) => boolean,
  sample: () => Promise<T>,
  body?: unknown,
): Promise<Insight<T>> {
  if (usingMock()) return { data: await sample(), sample: true };
  try {
    const data = await api<T>(path, { lang, method: body ? "POST" : "GET", body });
    // Another server can answer with a web page. That is an error, not an empty list.
    if (!valid(data)) throw new ApiError("BAD_REPLY", 0);
    return { data, sample: false };
  } catch (err) {
    if (isDemo() && err instanceof ApiError && err.status === 404) return { data: await sample(), sample: true };
    throw err;
  }
}

export function loadForecast(lang: Lang, purchase: Purchase | null) {
  const body = purchase
    ? { language: lang, purchase: { item: purchase.item, price_paise: purchase.price_paise, buy_on: purchase.buy_on } }
    : undefined;
  return load<Forecast>(
    body ? "/forecast" : `/forecast?language=${lang}`,
    lang,
    (value) => typeof (value as Forecast | null)?.message_text === "string",
    async () => {
      const all = (await samples()).forecast;
      const found = all[purchase ? (`${purchase.sample}:${purchase.when}` as keyof typeof all) : "none"];
      return { ...found, message_text: found.message_text[lang] } as unknown as Forecast;
    },
    body,
  );
}

export function loadSpending(lang: Lang) {
  return load<Spending>(`/spending?language=${lang}`, lang, (v) => list(v, "items"), async () => (await samples()).spending[lang]);
}

export function loadLeaks(lang: Lang) {
  return load<LeakList>(`/leaks?language=${lang}`, lang, (v) => list(v, "items"), async () => (await samples()).leaks[lang]);
}

export function loadGoals(lang: Lang) {
  return load<GoalList>("/goals", lang, (v) => list(v, "items"), async () => (await samples()).goals);
}
