"use client";

import { FormEvent, useState } from "react";
import { t, type Lang } from "@/lib/copy";
import type { Profile } from "@/lib/contracts";
import { toIstIso } from "@/lib/format";

function rupeesToPaise(value: string): number | null {
  const trimmed = value.trim();
  if (!/^\d+(\.\d{1,2})?$/.test(trimmed)) return null;
  const [rupees, frac = ""] = trimmed.split(".");
  return Number(rupees) * 100 + Number((frac + "00").slice(0, 2));
}

function paiseToRupees(paise: number | null): string {
  if (paise == null) return "";
  return paise % 100 === 0 ? String(paise / 100) : (paise / 100).toFixed(2);
}

export function ProfileForm({
  lang,
  initial,
  submitLabel,
  onSave,
}: {
  lang: Lang;
  initial: Profile;
  submitLabel: string;
  onSave: (profile: Profile) => Promise<void>;
}) {
  const [balance, setBalance] = useState(paiseToRupees(initial.balance_paise));
  const [incomeDate, setIncomeDate] = useState(initial.next_income_date ?? "");
  const [income, setIncome] = useState(paiseToRupees(initial.next_income_paise));
  const [essentials, setEssentials] = useState(paiseToRupees(initial.daily_essentials_paise));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    const balance_paise = rupeesToPaise(balance);
    const next_income_paise = rupeesToPaise(income);
    const daily_essentials_paise = rupeesToPaise(essentials);
    if (balance_paise == null || balance_paise < 0) {
      setError(t(lang, "needBalance"));
      return;
    }
    if (!/^\d{4}-\d{2}-\d{2}$/.test(incomeDate)) {
      setError(t(lang, "needIncomeDate"));
      return;
    }
    if (next_income_paise == null || next_income_paise <= 0) {
      setError(t(lang, "needIncomeAmount"));
      return;
    }
    if (daily_essentials_paise == null || daily_essentials_paise < 0) {
      setError(t(lang, "needEssentials"));
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await onSave({
        language: lang,
        balance_paise,
        balance_as_of: toIstIso(),
        next_income_date: incomeDate,
        next_income_paise,
        income_confirmed: true,
        buffer_paise: initial.buffer_paise,
        daily_essentials_paise,
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : "error");
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="sheet" onSubmit={(e) => void onSubmit(e)}>
      <label htmlFor="balance">{t(lang, "setupBalance")}</label>
      <input
        id="balance"
        inputMode="decimal"
        value={balance}
        onChange={(e) => setBalance(e.target.value)}
      />
      <label htmlFor="incomeDate">{t(lang, "setupIncomeDate")}</label>
      <input
        id="incomeDate"
        type="date"
        value={incomeDate}
        onChange={(e) => setIncomeDate(e.target.value)}
      />
      <label htmlFor="income">{t(lang, "setupIncomeAmount")}</label>
      <input
        id="income"
        inputMode="decimal"
        value={income}
        onChange={(e) => setIncome(e.target.value)}
      />
      <label htmlFor="essentials">{t(lang, "setupEssentials")}</label>
      <input
        id="essentials"
        inputMode="decimal"
        value={essentials}
        onChange={(e) => setEssentials(e.target.value)}
      />
      <div style={{ marginTop: 16 }}>
        <button className="btn" type="submit" disabled={busy}>
          {busy ? t(lang, "loading") : submitLabel}
        </button>
      </div>
      {error ? <p className="warn">{error}</p> : null}
    </form>
  );
}
