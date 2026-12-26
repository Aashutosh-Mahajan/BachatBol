"use client";

import { FormEvent, useId, useState } from "react";
import { useLang } from "@/components/Shell";
import { TileState } from "@/components/Tiles";
import { parseRupeesToPaise } from "@/lib/amount";
import { t, type Lang } from "@/lib/copy";
import { dayMonthLong } from "@/lib/calendar";
import { formatPaise } from "@/lib/format";
import { deleteBill, loadBills, payBill, rememberNoBills, saveBill, saidNoBills, type Bill, type BillInput } from "@/lib/insights";
import { amountField, type SpokenBill } from "@/lib/spokenSetup";
import { useInsight } from "@/lib/useInsight";
import { useSession } from "@/lib/useSession";
import { beginWrite, finishWrite } from "@/lib/writeKey";

export function BillsScreen({
  compact = false,
  refresh = 0,
  onChanged,
}: {
  compact?: boolean;
  /** Change it to load the list again after a bill was saved elsewhere on the page. */
  refresh?: number;
  onChanged?: () => void;
}) {
  const lang = useLang();
  const session = useSession();
  const [round, setRound] = useState(0);
  const state = useInsight(() => loadBills(lang), `${lang}:${session?.version ?? 0}:${round}:${refresh}`);
  const reload = () => {
    setRound((n) => n + 1);
    onChanged?.();
  };

  if (state.row?.missing) {
    return compact ? null : (
      <section className="tile">
        <p>{t(lang, "billsGoalsLater")}</p>
      </section>
    );
  }
  if (!state.row) {
    return (
      <section className="tile">
        <TileState state={state} lang={lang} />
      </section>
    );
  }
  return (
    <div className="page cards">
      {state.row.data.items.length === 0 ? (
        <section className="tile pale">
          <h2>{t(lang, "noBills")}</h2>
          {saidNoBills() ? null : (
            <button
              className="btn secondary"
              type="button"
              onClick={() => {
                rememberNoBills();
                reload();
              }}
            >
              {t(lang, "noBillsYet")}
            </button>
          )}
        </section>
      ) : null}
      {state.row.data.items.map((bill) => (
        <BillCard key={bill.id} bill={bill} lang={lang} onChange={reload} />
      ))}
      <BillForm lang={lang} onSaved={reload} />
    </div>
  );
}

function BillCard({ bill, lang, onChange }: { bill: Bill; lang: Lang; onChange: () => void }) {
  const [editing, setEditing] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function paid(next: boolean) {
    setError(null);
    try {
      const body = { paid: next, transaction_id: null, id: bill.id, version: bill.version };
      const key = beginWrite(`bills:paid:${bill.id}`, body);
      await payBill(lang, bill, next, key);
      finishWrite(`bills:paid:${bill.id}`);
      onChange();
    } catch (err) {
      setError(err instanceof Error ? err.message : "error");
    }
  }

  async function remove() {
    if (!window.confirm(t(lang, "confirmDelete"))) return;
    setError(null);
    try {
      await deleteBill(lang, bill);
      onChange();
    } catch (err) {
      setError(err instanceof Error ? err.message : "error");
    }
  }

  if (editing) return <BillForm lang={lang} bill={bill} onSaved={() => { setEditing(false); onChange(); }} onCancel={() => setEditing(false)} />;

  return (
    <section className="tile">
      <div className="row">
        <h2>{bill.name}</h2>
        <b>{formatPaise(bill.amount_paise, lang)}</b>
      </div>
      <p className="muted">
        {dayMonthLong(bill.due_date, lang)}
        {"\u00a0·\u00a0"}
        {t(lang, bill.repeats === "monthly" ? "repeatsMonthly" : "repeatsOnce")}
        {"\u00a0·\u00a0"}
        {t(lang, `bill_${bill.status}`)}
      </p>
      {bill.status === "paid" && !bill.transaction_id ? <p className="muted">{t(lang, "paidCheckBalance")}</p> : null}
      {error ? <p className="warn">{error}</p> : null}
      <div className="card-actions">
        <button className="btn secondary" type="button" onClick={() => setEditing(true)}>
          {t(lang, "edit")}
        </button>
        <button className="btn secondary" type="button" onClick={() => void paid(bill.status !== "paid")}>
          {t(lang, bill.status === "paid" ? "markUnpaid" : "markPaid")}
        </button>
        <button className="btn secondary" type="button" onClick={() => void remove()}>
          {t(lang, "remove")}
        </button>
      </div>
    </section>
  );
}

/** `spoken` fills a new bill with what was heard. What was unclear stays empty, and nothing is saved until Save. */
export function BillForm({
  lang,
  bill,
  spoken,
  onSaved,
  onCancel,
}: {
  lang: Lang;
  bill?: Bill;
  spoken?: SpokenBill;
  onSaved: () => void;
  onCancel?: () => void;
}) {
  const [name, setName] = useState(bill?.name ?? spoken?.name ?? "");
  const [amount, setAmount] = useState(bill ? String(bill.amount_paise / 100) : amountField(spoken?.amount_paise));
  const [due, setDue] = useState(bill?.due_date ?? spoken?.due_date ?? "");
  const [repeats, setRepeats] = useState<"once" | "monthly" | "">(bill?.repeats ?? (spoken ? spoken.repeats ?? "" : "once"));
  const uid = useId();
  const field = (name: string) => (spoken ? `${name}${uid}` : name);
  const [error, setError] = useState<string | null>(null);

  async function save(event: FormEvent) {
    event.preventDefault();
    const amount_paise = parseRupeesToPaise(amount);
    if (!name.trim()) {
      setError(t(lang, "nameNeeded"));
      return;
    }
    if (amount_paise == null || amount_paise <= 0) {
      setError(t(lang, "amountNeeded"));
      return;
    }
    if (!due) {
      setError(t(lang, "dateNeeded"));
      return;
    }
    if (!repeats) {
      setError(t(lang, "repeatsNeeded"));
      return;
    }
    const body: BillInput = { name: name.trim(), amount_paise, due_date: due, repeats };
    setError(null);
    try {
      if (bill) {
        await saveBill(lang, body, bill);
      } else {
        const key = beginWrite(field("bills:create"), body);
        await saveBill(lang, body, undefined, key);
        finishWrite(field("bills:create"));
        setName("");
        setAmount("");
        setDue("");
        setRepeats("once");
      }
      onSaved();
    } catch (err) {
      setError(err instanceof Error ? err.message : "error");
    }
  }

  return (
    <form className="tile" onSubmit={(event) => void save(event)}>
      <h2>{t(lang, bill ? "edit" : "addBill")}</h2>
      <label htmlFor={field("bill-name")}>{t(lang, "billName")}</label>
      <input id={field("bill-name")} value={name} onChange={(e) => setName(e.target.value)} />
      <label htmlFor={field("bill-amount")}>{t(lang, "billAmount")}</label>
      <input id={field("bill-amount")} inputMode="decimal" value={amount} onChange={(e) => setAmount(e.target.value)} />
      <label htmlFor={field("bill-due")}>{t(lang, "billDue")}</label>
      <input id={field("bill-due")} type="date" value={due} onChange={(e) => setDue(e.target.value)} />
      <label htmlFor={field("bill-repeats")}>{t(lang, "billRepeats")}</label>
      <select id={field("bill-repeats")} value={repeats} onChange={(e) => setRepeats(e.target.value as "once" | "monthly" | "")}>
        {spoken && !spoken.repeats ? <option value="">{t(lang, "chooseRepeats")}</option> : null}
        <option value="once">{t(lang, "repeatsOnce")}</option>
        <option value="monthly">{t(lang, "repeatsMonthly")}</option>
      </select>
      {error ? <p className="warn">{error}</p> : null}
      <button className="btn" type="submit">
        {t(lang, "save")}
      </button>
      {onCancel ? (
        <button className="btn secondary" type="button" onClick={onCancel}>
          {t(lang, "cancel")}
        </button>
      ) : null}
    </form>
  );
}
