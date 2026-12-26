"use client";

import { FormEvent, useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { Shell, useLang } from "@/components/Shell";
import { SampleAlerts } from "@/components/SampleAlerts";
import { ReceiptPanel } from "@/components/ReceiptPanel";
import { VoicePanel } from "@/components/VoicePanel";
import { api } from "@/lib/api";
import { t } from "@/lib/copy";
import type { CaptureManual, CaptureResult, SafeToSpend } from "@/lib/contracts";
import { parseRupeesToPaise } from "@/lib/amount";
import { formatPaise, toIstIso } from "@/lib/format";
import { useSession } from "@/lib/useSession";
import { beginWrite, finishWrite } from "@/lib/writeKey";

// Off until the server has POST /captures/voice, so nobody meets a mic that cannot work.
const VOICE_INPUT = process.env.NEXT_PUBLIC_VOICE_INPUT === "1";
const RECEIPTS = process.env.NEXT_PUBLIC_RECEIPTS === "1";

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
  const [alerts, setAlerts] = useState(0);
  const [safe, setSafe] = useState<number | null>(null);
  const demo = useSession()?.demo ?? false;

  useEffect(() => {
    if (!demo) return;
    let live = true;
    api<SafeToSpend>(`/safe-to-spend?language=${lang}`, { lang })
      .then((next) => live && setSafe(next.safe_today_paise))
      .catch(() => live && setSafe(null));
    return () => {
      live = false;
    };
  }, [demo, lang, alerts]);

  const eventTime = useRef<string | null>(null);

  function editForm() {
    eventTime.current = null;
    finishWrite("captures/manual");
  }

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    const amount_paise = parseRupeesToPaise(amount);
    if (amount_paise == null || amount_paise <= 0) {
      setError(t(lang, "amountInvalid"));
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
      const result = await api<CaptureResult>("/captures/manual", {
        method: "POST",
        body,
        lang,
        idempotent: true,
        idempotencyKey: key,
      });
      finishWrite("captures/manual");
      eventTime.current = null;
      if (result.outcome === "review") {
        // It may already be in an uploaded statement, so nothing is saved yet.
        router.push("/review/");
        return;
      }
      setSaved(true);
      router.push("/home/");
    } catch (err) {
      setError(err instanceof Error ? err.message : "error");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="page two">
    <div>
    {VOICE_INPUT ? <VoicePanel lang={lang} /> : null}
    {RECEIPTS ? <ReceiptPanel lang={lang} /> : null}
    {demo ? (
      <section className="tile pale row" aria-live="polite">
        <h2 className="label">{t(lang, "safeToSpendToday")}</h2>
        <b className="amount">{safe == null ? "—" : formatPaise(safe, lang)}</b>
      </section>
    ) : null}
    <SampleAlerts lang={lang} onDone={() => setAlerts((n) => n + 1)} />
    </div>
    <form className="tile" onSubmit={onSubmit}>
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
    </div>
  );
}
