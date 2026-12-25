import { api, ApiError, usingMock } from "./api";
import type { Lang } from "./copy";
import { getAccountId, isDemo } from "./session";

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
    version: number;
    name: string;
    target_paise: number;
    target_date: string | null;
    set_aside_per_cycle_paise: number;
    saved_paise: number;
    status: string;
    needed_per_cycle_paise: number | null;
  }[];
};

export type Bill = {
  id: string;
  version: number;
  name: string;
  amount_paise: number;
  due_date: string;
  repeats: "once" | "monthly";
  status: "upcoming" | "due_today" | "overdue" | "paid";
  paid_at: string | null;
  transaction_id: string | null;
};

export type BillList = { items: Bill[] };

export type BillInput = {
  name: string;
  amount_paise: number;
  due_date: string;
  repeats: "once" | "monthly";
};

export type GoalInput = {
  name: string;
  target_paise: number;
  target_date: string | null;
  set_aside_per_cycle_paise: number;
  saved_paise: number;
};

export type Insight<T> = { data: T; sample: boolean; missing?: boolean };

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
    // A missing route is 404 on GET and 405 on POST. Demo may use the sample; a private account may not.
    if (isDemo() && err instanceof ApiError && (err.status === 404 || err.status === 405)) {
      return { data: await sample(), sample: true };
    }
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
  return loadPrivateList<GoalList>("/goals", lang, async () => (await samples()).goals as GoalList);
}

export function loadBills(lang: Lang) {
  return loadPrivateList<BillList>("/bills", lang, async () => ({ items: [] }));
}

/** Private 404 means the route is not there yet: hide it. Any other failure stays an error. */
async function loadPrivateList<T extends { items: unknown[] }>(
  path: string,
  lang: Lang,
  sample: () => Promise<T>,
): Promise<Insight<T>> {
  if (usingMock()) return { data: fakeList(path) as T, sample: false };
  try {
    return await load<T>(path, lang, (v) => list(v, "items"), sample);
  } catch (err) {
    if (!isDemo() && err instanceof ApiError && err.status === 404) {
      return { data: { items: [] } as unknown as T, sample: false, missing: true };
    }
    throw err;
  }
}

const NO_BILLS_KEY = "bachatbol.noBills";

function noBillsKey() {
  const id = getAccountId();
  return id ? `${NO_BILLS_KEY}.${id}` : null;
}

export function saidNoBills(): boolean {
  const key = noBillsKey();
  return !!key && typeof window !== "undefined" && localStorage.getItem(key) === "1";
}

export function rememberNoBills() {
  const key = noBillsKey();
  if (key) localStorage.setItem(key, "1");
}

export function forgetNoBills() {
  const key = noBillsKey();
  if (key) localStorage.removeItem(key);
}

/** Private Home and setup keep the bills warning until the route exists and the person has entered bills or said there are none. */
export function billsStillUncounted(row: Insight<BillList> | null): boolean {
  if (!row) return true;
  if (row.missing) return true;
  if (row.data.items.length > 0) return false;
  return !saidNoBills();
}

export async function billsMenuVisible(lang: Lang): Promise<boolean> {
  if (usingMock()) return true;
  try {
    const data = await api<unknown>("/bills", { lang });
    return list(data, "items");
  } catch (err) {
    if (err instanceof ApiError && err.status === 404) return false;
    return true;
  }
}

type FakeStore = { bills: Bill[]; goals: GoalList["items"] };

const FAKE_KEY = "bachatbol.fakeBillsGoals";

function fakeStore(): FakeStore {
  if (typeof window === "undefined") return { bills: [], goals: [] };
  const raw = localStorage.getItem(FAKE_KEY);
  if (raw) return JSON.parse(raw) as FakeStore;
  const seeded: FakeStore = {
    bills: [],
    goals: [
      {
        id: "00000000-0000-4000-8000-000000000081",
        version: 0,
        name: "Emergency fund",
        target_paise: 2400000,
        target_date: "2027-12-26",
        set_aside_per_cycle_paise: 200000,
        saved_paise: 0,
        status: "on_track",
        needed_per_cycle_paise: 200000,
      },
      {
        id: "00000000-0000-4000-8000-000000000082",
        version: 0,
        name: "Trip",
        target_paise: 2400000,
        target_date: null,
        set_aside_per_cycle_paise: 200000,
        saved_paise: 0,
        status: "no_date",
        needed_per_cycle_paise: null,
      },
    ],
  };
  localStorage.setItem(FAKE_KEY, JSON.stringify(seeded));
  return seeded;
}

function saveFake(store: FakeStore) {
  localStorage.setItem(FAKE_KEY, JSON.stringify(store));
}

function fakeList(path: string) {
  const store = fakeStore();
  return path === "/bills" ? { items: store.bills } : { items: store.goals };
}

function nextId(prefix: string) {
  return `${prefix}-${crypto.randomUUID()}`;
}

export async function saveBill(lang: Lang, body: BillInput, bill?: Bill, idempotencyKey?: string) {
  if (usingMock()) {
    const store = fakeStore();
    if (bill) {
      store.bills = store.bills.map((row) =>
        row.id === bill.id ? { ...row, ...body, version: row.version + 1 } : row,
      );
    } else {
      store.bills.push({
        id: nextId("bill"),
        version: 0,
        ...body,
        status: "upcoming",
        paid_at: null,
        transaction_id: null,
      });
    }
    saveFake(store);
    forgetNoBills();
    return;
  }
  if (bill) {
    await api(`/bills/${bill.id}`, { method: "PUT", lang, version: bill.version, body });
    return;
  }
  await api("/bills", { method: "POST", lang, idempotent: true, idempotencyKey, body });
  forgetNoBills();
}

export async function deleteBill(lang: Lang, bill: Bill) {
  if (usingMock()) {
    const store = fakeStore();
    store.bills = store.bills.filter((row) => row.id !== bill.id);
    saveFake(store);
    return;
  }
  await api(`/bills/${bill.id}`, { method: "DELETE", lang, version: bill.version });
}

export async function payBill(lang: Lang, bill: Bill, paid: boolean, idempotencyKey?: string) {
  if (usingMock()) {
    const store = fakeStore();
    store.bills = store.bills.map((row) =>
      row.id === bill.id
        ? {
            ...row,
            version: row.version + 1,
            status: paid ? "paid" : "upcoming",
            paid_at: paid ? new Date().toISOString() : null,
            transaction_id: null,
          }
        : row,
    );
    saveFake(store);
    return;
  }
  await api(`/bills/${bill.id}/paid`, {
    method: "POST",
    lang,
    version: bill.version,
    idempotent: true,
    idempotencyKey,
    body: { paid, transaction_id: null },
  });
}

export async function saveGoal(lang: Lang, body: GoalInput, goal?: GoalList["items"][number], idempotencyKey?: string) {
  if (usingMock()) {
    const store = fakeStore();
    const status = body.saved_paise >= body.target_paise ? "done" : body.target_date ? "on_track" : "no_date";
    if (goal) {
      store.goals = store.goals.map((row) =>
        row.id === goal.id ? { ...row, ...body, version: row.version + 1, status, needed_per_cycle_paise: row.needed_per_cycle_paise } : row,
      );
    } else {
      store.goals.push({
        id: nextId("goal"),
        version: 0,
        ...body,
        status,
        needed_per_cycle_paise: null,
      });
    }
    saveFake(store);
    return;
  }
  if (goal) {
    await api(`/goals/${goal.id}`, { method: "PUT", lang, version: goal.version, body });
    return;
  }
  await api("/goals", { method: "POST", lang, idempotent: true, idempotencyKey, body });
}

export async function deleteGoal(lang: Lang, goal: GoalList["items"][number]) {
  if (usingMock()) {
    const store = fakeStore();
    store.goals = store.goals.filter((row) => row.id !== goal.id);
    saveFake(store);
    return;
  }
  await api(`/goals/${goal.id}`, { method: "DELETE", lang, version: goal.version });
}
