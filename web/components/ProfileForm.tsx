"use client";

import { FormEvent, useEffect, useState } from "react";
import { parseRupeesToPaise, todayIstDate } from "@/lib/amount";
import { t, type Lang } from "@/lib/copy";
import type { Profile } from "@/lib/contracts";
import { toIstIso } from "@/lib/format";
import { amountField, type SpokenSetup } from "@/lib/spokenSetup";

export function ProfileForm({
  lang,
  initial,
  spokenIncome = null,
  statementBalance,
  submitLabel,
  onSave,
}: {
  lang: Lang;
  initial: Profile;
  /** Heard in a recording. It fills the fields, and the person ticks the box again. */
  statementBalance?: { paise: number };
  spokenIncome?: SpokenSetup["income"];
  submitLabel: string;
  onSave: (profile: Profile) => Promise<void>;
}) {
  const [balance, setBalance] = useState(amountField(initial.balance_paise));
  const [incomeDate, setIncomeDate] = useState(initial.next_income_date ?? "");
  const [income, setIncome] = useState(amountField(initial.next_income_paise));
  const [essentials, setEssentials] = useState(amountField(initial.daily_essentials_paise));
  const [confirmIncome, setConfirmIncome] = useState(initial.income_confirmed);
  const [confirmFresh, setConfirmFresh] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const hadBalance = initial.balance_paise != null && Boolean(initial.balance_as_of);

  useEffect(() => {
    if (!spokenIncome) return;
    // What was not heard keeps what is already typed.
    if (spokenIncome.next_income_date) setIncomeDate(spokenIncome.next_income_date);
    if (spokenIncome.next_income_paise != null) setIncome(amountField(spokenIncome.next_income_paise));
    setConfirmIncome(false);
  }, [spokenIncome]);

  useEffect(() => {
    if (statementBalance) {
      setBalance(amountField(statementBalance.paise));
      setConfirmFresh(true);
    }
  }, [statementBalance]);

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    const balance_paise = parseRupeesToPaise(balance, { allowNegative: true });
    const next_income_paise = parseRupeesToPaise(income);
    const daily_essentials_paise = parseRupeesToPaise(essentials);
    if (balance_paise == null) {
      setError(t(lang, "needBalance"));
      return;
    }
    if (!/^\d{4}-\d{2}-\d{2}$/.test(incomeDate)) {
      setError(t(lang, "needIncomeDate"));
      return;
    }
    if (incomeDate <= todayIstDate()) {
      setError(t(lang, "pastIncomeDate"));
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
    if (!confirmIncome) {
      setError(t(lang, "needIncomeConfirm"));
      return;
    }
    const balanceChanged = balance_paise !== initial.balance_paise;
    const balance_as_of =
      !hadBalance || balanceChanged || confirmFresh ? toIstIso() : initial.balance_as_of;
    setBusy(true);
    setError(null);
    try {
      await onSave({
        language: lang,
        balance_paise,
        balance_as_of,
        next_income_date: incomeDate,
        next_income_paise,
        income_confirmed: true,
        buffer_paise: initial.buffer_paise,
        daily_essentials_paise,
      });
      setConfirmFresh(false);
    } catch (err) {
      setError(err instanceof Error ? err.message : "error");
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="tile" onSubmit={(e) => void onSubmit(e)}>
      <label htmlFor="balance">{t(lang, "setupBalance")}</label>
      <input
        id="balance"
        inputMode="decimal"
        value={balance}
        onChange={(e) => setBalance(e.target.value)}
      />
      {hadBalance ? (
        <label className="check">
          <input
            type="checkbox"
            checked={confirmFresh}
            onChange={(e) => setConfirmFresh(e.target.checked)}
          />
          {t(lang, "confirmBalanceFresh")}
        </label>
      ) : null}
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
      <label className="check">
        <input
          type="checkbox"
          checked={confirmIncome}
          onChange={(e) => setConfirmIncome(e.target.checked)}
        />
        {t(lang, "confirmIncome")}
      </label>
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
