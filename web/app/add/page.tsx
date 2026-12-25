"use client";

import { FormEvent, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { Shell, useLang } from "@/components/Shell";
import { api } from "@/lib/api";
import { t } from "@/lib/copy";
import type { CaptureManual, CaptureResult } from "@/lib/contracts";
import { toIstIso } from "@/lib/format";
import { beginWrite, finishWrite } from "@/lib/writeKey";

const CATEGORIES = [
  "food",
  "groceries",
  "travel",
  "bills",
  "rent",
  "shopping",
  "health",
  "education",
  "entertainment",
  "transfer",
  "other",
] as const;

export default function AddPage() {
  return (
    <Shell>
      <AddForm />
    </Shell>
  );
}

function rupeesToPaise(value: string): number | null {
  const trimmed = value.trim();
  if (!/^\d+(\.\d{1,2})?$/.test(trimmed)) return null;
  const [rupees, frac = ""] = trimmed.split(".");
  return Number(rupees) * 100 + Number((frac + "00").slice(0, 2));
}

function AddForm() {
  const lang = useLang();
  const router = useRouter();
  const [amount, setAmount] = useState("");
  const [merchant, setMerchant] = useState("");
  const [category, setCategory] = useState<(typeof CATEGORIES)[number]>("other");
  const [essential, setEssential] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);
  const eventTime = useRef<string | null>(null);

  function editForm() {
    eventTime.current = null;
    finishWrite("captures/manual");
  }

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    const amount_paise = rupeesToPaise(amount);
    if (amount_paise == null || amount_paise <= 0) {
      setError(lang === "hi-IN" ? "रकम सही लिखें।" : "Enter a valid amount.");
      return;
    }
    setBusy(true);
    setError(null);
    const form = {
      amount_paise,
      merchant: merchant.trim() || null,
      category,
      essential,
    };
    const key = beginWrite("captures/manual", form);
    if (!eventTime.current) {
      eventTime.current = toIstIso();
    }
    const body: CaptureManual = {
      txn_type: "spend",
      direction: "debit",
      amount_paise: form.amount_paise,
      merchant: form.merchant,
      category: form.category,
      essential: form.essential,
      account_last4: null,
      event_time: eventTime.current,
    };
    try {
      await api<CaptureResult>("/captures/manual", {
        method: "POST",
        body,
        lang,
        idempotent: true,
        idempotencyKey: key,
      });
      finishWrite("captures/manual");
      eventTime.current = null;
      setSaved(true);
      router.push("/home/");
    } catch (err) {
      setError(err instanceof Error ? err.message : "error");
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="card" onSubmit={onSubmit}>
      <label htmlFor="amount">{t(lang, "amount")}</label>
      <input
        id="amount"
        inputMode="decimal"
        placeholder={t(lang, "amountPlaceholder")}
        value={amount}
        onChange={(e) => {
          editForm();
          setAmount(e.target.value);
        }}
      />
      <label htmlFor="merchant">{t(lang, "merchant")}</label>
      <input
        id="merchant"
        placeholder={t(lang, "merchantPlaceholder")}
        value={merchant}
        onChange={(e) => {
          editForm();
          setMerchant(e.target.value);
        }}
      />
      <label htmlFor="category">{t(lang, "category")}</label>
      <select
        id="category"
        value={category}
        onChange={(e) => {
          editForm();
          setCategory(e.target.value as (typeof CATEGORIES)[number]);
        }}
      >
        {CATEGORIES.map((key) => (
          <option key={key} value={key}>
            {t(lang, key)}
          </option>
        ))}
      </select>
      <label className="check">
        <input
          type="checkbox"
          checked={essential}
          onChange={(e) => {
            editForm();
            setEssential(e.target.checked);
          }}
        />
        {t(lang, "essential")}
      </label>
      <div style={{ marginTop: 16 }}>
        <button className="btn" type="submit" disabled={busy}>
          {busy ? t(lang, "loading") : t(lang, "saveSpend")}
        </button>
      </div>
      {saved ? <p>{t(lang, "saved")}</p> : null}
      {error ? <p className="warn">{error}</p> : null}
    </form>
  );
}
