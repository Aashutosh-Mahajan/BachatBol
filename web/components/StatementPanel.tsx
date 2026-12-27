"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { api, ApiError, apiForm } from "@/lib/api";
import type { CaptureStatus, Draft, DraftList } from "@/lib/contracts";
import type { Lang } from "@/lib/copy";
import drafted from "@/lib/i18n/statement.json";
import { formatWaitDate, istYmd } from "@/lib/calendar";
import { formatPaise } from "@/lib/format";
import { getAccountId, getDemoVoiceKey, getTabToken, getToken } from "@/lib/session";
import { rememberGrant } from "@/lib/consentGrants";
import { saveBill } from "@/lib/insights";
import { MAX_FILE_BYTES } from "@/lib/scan";
import { useSession } from "@/lib/useSession";

export const STATEMENTS = process.env.NEXT_PUBLIC_STATEMENTS === "1";
type Suggestion = { label: string; amount_paise: number; day_of_month: number; seen: number };
type Summary = {
  from_day: string | null; to_day: string | null;
  rows_read: number; already_saved: number; to_add: number; to_check: number; unclear: number;
  closing_balance_paise: number | null; income: Suggestion[]; bills: Suggestion[];
};
type Result = CaptureStatus & { statement?: Summary | null };
type Props = {
  lang: Lang;
  setup?: boolean;
  onSaved: () => void;
  onIncome?: (amount: number, date: string) => void;
  onBalance?: (amount: number) => void;
};
type Prompt = { ask: boolean; reason: "monthly" | "setup" | null; month: string | null };

function nextDate(day: number, income: boolean) {
  const today = istYmd();
  const [year, month] = today.split("-").map(Number);
  for (const m of [month - 1, month]) {
    const last = new Date(Date.UTC(year, m + 1, 0)).getUTCDate();
    const date = new Date(Date.UTC(year, m, Math.min(day, last))).toISOString().slice(0, 10);
    if (date > today || (!income && date === today)) return date;
  }
  return "";
}

/** The month GET /statements/next asks about: the last one that has ended. */
function lastMonth() {
  const [year, month] = istYmd().split("-").map(Number);
  return new Date(Date.UTC(year, month - 2, 1)).toISOString().slice(0, 7);
}

function eligible(d: Draft) {
  return d.status === "open" && d.reason === "low_confidence" && !d.missing.length &&
    d.possible_duplicate_of === null && d.proposed.amount_paise != null && !!d.proposed.event_time;
}

export function StatementPanel(props: Props) {
  const session = useSession();
  return session ? <Panel key={session.version + props.lang} {...props} /> : null;
}

function Panel({ lang, setup, onSaved, onIncome, onBalance }: Props) {
  const say = (en: string, hi: string) =>
    lang === "hi-IN" ? hi : lang === "en-IN" ? en : (drafted[lang] as Record<string, string>)[en] ?? en;
  const money = (amount: number) => formatPaise(amount, lang);
  const [prompt, setPrompt] = useState<Prompt | null>(null);
  const [hidden, setHidden] = useState(false);
  const [busy, setBusy] = useState(false);
  const [locked, setLocked] = useState(false);
  const [file, setFile] = useState<File | null>(null);
  const [result, setResult] = useState<Result | null>(null);
  const [rows, setRows] = useState<Draft[]>([]);
  const [message, setMessage] = useState("");
  const [selected, setSelected] = useState<string[]>([]);
  const [saved, setSaved] = useState<string[]>([]);
  const password = useRef<HTMLInputElement>(null);
  const alive = useRef(true);
  const [token] = useState(getTabToken);
  const current = () => alive.current && !!token && token === getToken() && token === getTabToken();
  const owner = getAccountId() ?? getDemoVoiceKey();
  const laterKey = (month: string) => "bachatbol.statement.later." + owner + "." + month;
  const keys = useRef(new Map<string, string>());
  function key(name: string) {
    if (!keys.current.has(name)) keys.current.set(name, crypto.randomUUID());
    return keys.current.get(name)!;
  }

  useEffect(() => {
    alive.current = true;
    let active = true;
    if (!setup) void api<Prompt>("/statements/next", { lang }).then(p => {
      if (!active || !p.ask || !p.month) return;
      if (owner && Number(localStorage.getItem(laterKey(p.month))) > Date.now()) return;
      setPrompt(p);
    }).catch(() => {});
    return () => { active = false; alive.current = false; };
  }, [setup, lang, owner]);

  async function refresh(data: Result) {
    const ids = new Map(data.results.flatMap(r =>
      r.outcome === "review" && r.draft && eligible(r.draft) ? [[r.draft.id, r.draft.version] as const] : []));
    const list = await api<DraftList>("/drafts", { lang });
    if (current()) setRows(list.items.filter(d => ids.get(d.id) === d.version && eligible(d)));
  }

  async function upload() {
    if (!file || !current() || busy) return;
    setBusy(true);
    setMessage("");
    const form = new FormData();
    form.append("file", file, "statement.pdf");
    if (locked && password.current) {
      form.append("password", password.current.value);
      password.current.value = "";
    }
    try {
      if (!locked) {
        await api("/consents", { method: "POST", lang, token, idempotent: true, idempotencyKey: key("allow"),
          body: { purpose: "sarvam_statement", granted: true, policy_version: "1", language: lang } });
        if (!current()) return;
        rememberGrant("sarvam_statement");
      }
      const data = await apiForm<Result>("/captures/statement", { form, token, lang, idempotencyKey: key("pdf") });
      if (!current()) return;
      setFile(null);
      setLocked(false);
      setResult(data);
      if (data.statement?.to_add) await refresh(data);
    } catch (e) {
      if (!current()) return;
      if (e instanceof ApiError && e.status === 422 && (e.password === "required" || (locked && e.password === "wrong"))) {
        setLocked(true);
        keys.current.delete("pdf");
        if (e.password === "wrong") setMessage(say("Check the password.", "पासवर्ड जाँचें।"));
      } else {
        setFile(null);
        setLocked(false);
        if (e instanceof ApiError && e.message === "SPEND_CAP_REACHED")
          setMessage(say("Daily reading limit reached. Try tomorrow.", "आज की सीमा पूरी हुई। कल फिर कोशिश करें।"));
        else if (e instanceof ApiError && e.maxPages)
          setMessage(say("Maximum pages per PDF", "एक पीडीएफ में अधिकतम पन्ने") + " · " + e.maxPages);
        else setMessage(say("Could not load the statement. Check Review before retrying.", "विवरण नहीं मिला। फिर कोशिश करने से पहले जाँच देखें।"));
      }
    } finally { if (current()) setBusy(false); }
  }

  const batch = rows.slice(0, 500);
  async function confirm() {
    if (!result || !current() || busy || !batch.length) return;
    const drafts = batch.map(({ id, version }) => ({ id, version }));
    setBusy(true);
    setMessage("");
    try {
      await api("/drafts/confirm-many", { method: "POST", lang, token, idempotent: true,
        idempotencyKey: key(JSON.stringify(drafts)), body: { drafts } });
      if (!current()) return;
      setRows(rows.slice(batch.length));
      if (result.statement) setResult({ ...result, statement: {
        ...result.statement,
        already_saved: result.statement.already_saved + batch.length,
        to_add: Math.max(0, result.statement.to_add - batch.length),
      } });
      setMessage(say("Payments saved", "भुगतान सहेजे गए") + " · " + batch.length);
      onSaved();
    } catch {
      if (!current()) return;
      setRows([]);
      setMessage(say("Check the latest list before trying again.", "फिर कोशिश करने से पहले नई सूची जाँचें।"));
      await refresh(result).catch(() => {});
    } finally { if (current()) setBusy(false); }
  }

  if (hidden || (!setup && !prompt)) return null;
  const summary = result?.statement;
  const choices = [
    ...(summary?.income ?? []).map((item, i) => ({ item, id: "income" + i, income: true })),
    ...(summary?.bills ?? []).map((item, i) => ({ item, id: "bill" + i, income: false })),
  ].filter(({ item }) => Number.isInteger(item.day_of_month) && item.day_of_month >= 1 && item.day_of_month <= 31);
  function toggle(id: string) {
    setSelected(old => old.includes(id) ? old.filter(k => k !== id) :
      [...old.filter(k => !id.startsWith("income") || !k.startsWith("income")), id]);
  }

  async function apply(billsOnly: boolean) {
    if (!current() || busy) return;
    setBusy(true);
    setMessage("");
    try {
      for (const { item, id, income } of choices) {
        if (income === billsOnly || !selected.includes(id) || !current() || saved.includes(id)) continue;
        const date = nextDate(item.day_of_month, income);
        if (income) onIncome?.(item.amount_paise, date);
        else {
          await saveBill(lang, { name: item.label, amount_paise: item.amount_paise,
            due_date: date, repeats: "monthly" }, undefined, key(id));
          if (!current()) return;
          setSaved(old => [...old, id]);
          onSaved();
        }
      }
      if (!billsOnly && selected.includes("balance") && summary?.closing_balance_paise != null)
        onBalance?.(summary.closing_balance_paise);
      setSelected(old => old.filter(id => id.startsWith("bill") !== billsOnly));
      setMessage(billsOnly ? say("Selected bills saved.", "चुने बिल सहेजे गए।")
        : say("Check the form below and save your details.", "नीचे विवरण जाँचें और सहेजें।"));
    } catch {
      setMessage(say("Check saved bills before retrying.", "फिर कोशिश करने से पहले सहेजे बिल जाँचें।"));
    } finally { if (current()) setBusy(false); }
  }

  const total = (direction: string) => money(batch.reduce((sum, d) =>
    sum + (d.proposed.direction === direction ? d.proposed.amount_paise ?? 0 : 0), 0));
  return (
    <section className="tile" data-statement-panel="" style={{ minWidth: 0, overflowWrap: "anywhere" }}>
      <h2 className="label">{setup ? say("Add your bank statement", "बैंक स्टेटमेंट जोड़ें")
        : say("Check last month’s payments", "पिछले महीने के भुगतान जाँचें")}</h2>
      {prompt?.month && <p>{prompt.month}</p>}
      {!result && !file && <>
        <p>{say("Find payments you missed. Check them before saving.", "छूटे हुए भुगतान ढूँढें। सहेजने से पहले जाँचें।")}</p>
        <label className="btn file-pick">{say("Choose a PDF", "पीडीएफ चुनें")}
          <input type="file" accept="application/pdf" onChange={e => {
            const chosen = e.target.files?.[0];
            e.target.value = "";
            if (!chosen) return;
            if (chosen.size > MAX_FILE_BYTES || !chosen.size || !/\.pdf$/i.test(chosen.name)) {
              setMessage(say("Choose a PDF up to 10 MB.", "10 एमबी तक की पीडीएफ चुनें।"));
              return;
            }
            keys.current.clear();
            setMessage("");
            setFile(chosen);
          }} />
        </label>
      </>}
      {file && <>
        {locked ? <label>{say("PDF password", "पीडीएफ का पासवर्ड")}
          <input ref={password} type="password" autoComplete="off" disabled={busy} />
          {say("Used only to unlock this file. Never sent to Sarvam.", "सिर्फ फ़ाइल खोलने के लिए। सर्वम को नहीं भेजा जाएगा।")}
        </label> : <p>{say("Allow BachatBol to send this statement to Sarvam to read payments? You can turn this off in Settings.",
          "भुगतान पढ़ने के लिए यह स्टेटमेंट सर्वम को भेजने दें? सेटिंग में अनुमति वापस ले सकते हैं।")}</p>}
        <button className="btn" disabled={busy} onClick={upload}>{busy ? say("Reading…", "पढ़ रहे हैं…") :
          locked ? say("Unlock and read", "खोलें और पढ़ें") : say("Allow and read", "अनुमति दें और पढ़ें")}</button>
        <button className="quiet" disabled={busy} onClick={() => { setFile(null); setLocked(false); setMessage(""); }}>
          {say("Cancel", "रद्द करें")}
        </button>
      </>}
      {summary && <>
        {summary.from_day && summary.to_day && <p>{formatWaitDate(summary.from_day, lang)} – {formatWaitDate(summary.to_day, lang)}</p>}
        <p>{summary.already_saved} {say("already saved", "पहले से सहेजे गए")} · {summary.to_add} {say("missing", "छूटे हुए")} · {summary.to_check} {say("to check", "जाँचने हैं")}</p>
        {summary.unclear > 0 && <p className="warn">{summary.unclear} {say("unclear rows left out. Compare with your statement.", "अस्पष्ट पंक्तियाँ छोड़ी गईं। स्टेटमेंट से मिलाएँ।")}</p>}
        {setup && (choices.length > 0 || summary.closing_balance_paise != null) && <>
          <h3>{say("Suggestions", "सुझाव")}</h3>
          <p>{say("Select one income and any monthly bills. Check the next dates.", "एक आय और मासिक बिल चुनें। अगली तारीखें जाँचें।")}</p>
          {summary.closing_balance_paise != null && <label className="check">
            <input type="checkbox" checked={selected.includes("balance")} disabled={busy} onChange={() => toggle("balance")} />
            {say("Closing balance still correct today", "आज भी यही शेष राशि है")} · {money(summary.closing_balance_paise)}
          </label>}
          {choices.map(({ item, id, income }) => <label key={id} className="check">
            <input type="checkbox" disabled={busy || saved.includes(id)} checked={saved.includes(id) || selected.includes(id)} onChange={() => toggle(id)} />
            <span>{income ? say("Income", "आय") : say("Monthly bill", "मासिक बिल")} · {item.label} · {money(item.amount_paise)}
              <br />{formatWaitDate(nextDate(item.day_of_month, income), lang)} · {say("Seen", "बार दिखा")} {item.seen}</span>
          </label>)}
          {selected.some(id => !id.startsWith("bill")) && (
            <button className="btn secondary" disabled={busy} onClick={() => apply(false)}>
              {say("Fill setup form", "फ़ॉर्म भरें")}
            </button>
          )}
          {selected.some(id => id.startsWith("bill") && !saved.includes(id)) && (
            <button className="btn secondary" disabled={busy} onClick={() => apply(true)}>
              {say("Save selected monthly bills", "चुने मासिक बिल सहेजें")}
            </button>
          )}
        </>}
      </>}
      {batch.length > 0 && <>
        <ul style={{ maxHeight: 260, overflowY: "auto", paddingInlineStart: 18 }}>
          {batch.map(d => <li key={d.id}>{formatWaitDate(istYmd(new Date(d.proposed.event_time!)), lang)} · {d.proposed.merchant ?? "—"} ·
            {d.proposed.direction === "credit" ? "+" : "−"}{money(d.proposed.amount_paise!)}</li>)}
        </ul>
        <p>{say("In", "आए")} {total("credit")} · {say("Out", "गए")} {total("debit")}</p>
        <button className="btn" disabled={busy} onClick={confirm}>{say("Add missing payments", "छूटे भुगतान जोड़ें")} ({batch.length})</button>
      </>}
      {message && <p role="status">{message}</p>}
      {result && !summary && <p>{say("No summary available. Check Review for any payments.", "सारांश उपलब्ध नहीं है। भुगतान जाँच में देखें।")}</p>}
      {result && <Link className="btn secondary" href="/review/">{say("Check payments individually", "एक-एक भुगतान जाँचें")}</Link>}
      {!result && !busy && <button className="quiet" onClick={() => {
        // Skipping in setup also keeps Home quiet for a week.
        const month = prompt?.month ?? lastMonth();
        if (owner) localStorage.setItem(laterKey(month), String(Date.now() + 7 * 86400000));
        setHidden(true);
        setFile(null);
      }}>{setup ? say("Skip for now", "अभी छोड़ें") : say("Later", "बाद में")}</button>}
    </section>
  );
}
