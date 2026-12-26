import type { Profile } from "./contracts";
import type { BillInput, GoalInput } from "./insights";

/** POST /setup/voice. Null means it was not said, or not clear, so the person fills it in. */
export type SpokenSetup = {
  income: Pick<Profile, "next_income_paise" | "next_income_date"> | null;
  bills: { [K in keyof BillInput]: BillInput[K] | null }[];
  goals: { [K in keyof Omit<GoalInput, "saved_paise">]: GoalInput[K] | null }[];
};

export type SpokenBill = SpokenSetup["bills"][number];
export type SpokenGoal = SpokenSetup["goals"][number];

/** "My salary" with no amount and no date fills nothing in. */
export function heardIncome(setup: SpokenSetup): boolean {
  return setup.income?.next_income_paise != null || Boolean(setup.income?.next_income_date);
}

export function heardNothing(setup: SpokenSetup): boolean {
  return !heardIncome(setup) && setup.bills.length === 0 && setup.goals.length === 0;
}

/** Paise as the text of an amount field. An unclear amount stays empty, never 0. */
export function amountField(paise: number | null | undefined): string {
  if (paise == null) return "";
  return paise % 100 === 0 ? String(paise / 100) : (paise / 100).toFixed(2);
}

/** Setup has its own words for the shared voice messages, which talk about a spend. */
export function setupVoiceKey(key: string): string {
  return key.replace(/^voice/, "setupVoice");
}
