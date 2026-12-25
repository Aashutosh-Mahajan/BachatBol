import { api } from "./api";
import type { Lang } from "./copy";
import forecastSample from "./samples/Forecast.with_purchase.json";
import spendingSample from "./samples/Spending.more_on_food.json";
import leaksSample from "./samples/LeakList.two_found.json";
import goalsSample from "./samples/GoalList.two.json";
import agentSample from "./samples/AgentAnswer.forecast.json";

export type ForecastDay = {
  date: string;
  safe_paise: number;
  balance_paise: number;
  bills: { bill_id: string; name: string; amount_paise: number }[];
  income_paise: number;
};

export type Forecast = {
  status: string;
  missing: string[];
  message_text: string;
  base: { days: ForecastDay[]; lowest: { date: string; balance_paise: number }; runs_out_on: string | null };
  purchase: { item: string; price_paise: number; buy_on: string } | null;
  with_purchase: { days: ForecastDay[]; lowest: { date: string; balance_paise: number }; runs_out_on: string | null } | null;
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
  items: { id: string; merchant: string; finding_text: string; yearly_paise: number; monthly_paise: number }[];
};

export type GoalList = {
  items: {
    id: string;
    name: string;
    target_paise: number;
    saved_paise: number;
    status: string;
  }[];
};

export type AgentAnswer = {
  reply_text: string;
  coach_text: string | null;
};

export type Insight<T> = { data: T; sample: boolean };

async function loadOrSample<T>(path: string, lang: Lang, sample: T): Promise<Insight<T>> {
  try {
    const data = await api<T>(path, { lang });
    return { data, sample: false };
  } catch {
    return { data: sample, sample: true };
  }
}

export function loadForecast(lang: Lang) {
  return loadOrSample<Forecast>("/forecast", lang, forecastSample as Forecast);
}

export function loadSpending(lang: Lang) {
  return loadOrSample<Spending>("/spending", lang, spendingSample as Spending);
}

export function loadLeaks(lang: Lang) {
  return loadOrSample<LeakList>("/leaks", lang, leaksSample as LeakList);
}

export function loadGoals(lang: Lang) {
  return loadOrSample<GoalList>("/goals", lang, goalsSample as GoalList);
}

export function loadAgentAnswer(lang: Lang) {
  return loadOrSample<AgentAnswer>("/agents/ask", lang, agentSample as AgentAnswer);
}
