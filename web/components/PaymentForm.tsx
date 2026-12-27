"use client";

import { type FormEvent, useId, useState } from "react";
import { CategorySelect } from "@/components/CategorySelect";
import { parseRupeesToPaise } from "@/lib/amount";
import { api } from "@/lib/api";
import { istYmd } from "@/lib/calendar";
import { t, type Lang } from "@/lib/copy";
import type { CaptureManual, Transaction, TransactionDetail } from "@/lib/contracts";

/** Correct one saved payment. The time of day stays; only the date can change. */
export function PaymentForm({ tx, lang, onSaved, onCancel }: {
  tx: Transaction;
  lang: Lang;
  onSaved: () => void;
  onCancel: () => void;
}) {
  const uid = useId();
  const firstDay = istYmd(new Date(tx.event_time));
  const [amount, setAmount] = useState(String(tx.amount_paise / 100));
  const [merchant, setMerchant] = useState(tx.merchant ?? "");
  const [category, setCategory] = useState(tx.category);
  const [essential, setEssential] = useState(tx.essential);
  const [day, setDay] = useState(firstDay);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function save(event: FormEvent) {
    event.preventDefault();
    const amount_paise = parseRupeesToPaise(amount);
    if (amount_paise == null || amount_paise <= 0) return setError(t(lang, "amountInvalid"));
    if (!day || day > istYmd()) return setError(t(lang, "dateNeeded"));
    const shift = Date.parse(`${day}T00:00:00+05:30`) - Date.parse(`${firstDay}T00:00:00+05:30`);
    const body: CaptureManual = {
      txn_type: tx.txn_type,
      direction: tx.direction,
      amount_paise,
      merchant: merchant.trim() || null,
      category,
      essential,
      account_last4: tx.account_last4,
      event_time: shift ? new Date(Date.parse(tx.event_time) + shift).toISOString() : tx.event_time,
    };
    setBusy(true);
    setError(null);
    try {
      await api<TransactionDetail>(`/transactions/${tx.id}`, { method: "PUT", body, lang, version: tx.version });
      onSaved();
    } catch (err) {
      setError(err instanceof Error ? err.message : "error");
      setBusy(false);
    }
  }

  return (
    <form className="tx-form" onSubmit={(event) => void save(event)}>
      <label htmlFor={`amount${uid}`}>{t(lang, "amount")}</label>
      <input id={`amount${uid}`} inputMode="decimal" value={amount} onChange={(e) => setAmount(e.target.value)} />
      <label htmlFor={`shop${uid}`}>{t(lang, "merchant")}</label>
      <input id={`shop${uid}`} maxLength={200} value={merchant} onChange={(e) => setMerchant(e.target.value)} />
      <CategorySelect id={`category${uid}`} lang={lang} value={category} empty="noCategory" onChange={setCategory} />
      {category && category !== tx.category && merchant.trim() && tx.txn_type === "spend" ? (
        <p className="muted">{t(lang, "shopRemembered")}</p>
      ) : null}
      <label htmlFor={`day${uid}`}>{t(lang, "payDate")}</label>
      <input id={`day${uid}`} type="date" max={istYmd()} value={day} onChange={(e) => setDay(e.target.value)} />
      <label className="check">
        <input type="checkbox" checked={essential} onChange={(e) => setEssential(e.target.checked)} />
        {t(lang, "essential")}
      </label>
      {error ? <p className="warn" role="alert">{error}</p> : null}
      <div className="card-actions">
        <button className="btn" type="submit" disabled={busy}>
          {t(lang, busy ? "loading" : "save")}
        </button>
        <button className="btn secondary" type="button" onClick={onCancel}>
          {t(lang, "cancel")}
        </button>
      </div>
    </form>
  );
}
