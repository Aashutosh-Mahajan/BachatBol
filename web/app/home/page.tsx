"use client";

import { useCallback, useEffect, useState } from "react";
import { SampleAlerts } from "@/components/SampleAlerts";
import { Shell, useLang } from "@/components/Shell";
import { api } from "@/lib/api";
import { missingLabel, t } from "@/lib/copy";
import type { SafeToSpend, Transaction, TransactionList } from "@/lib/contracts";
import { formatAge, formatPaise, formatWhen } from "@/lib/format";
import { setHomeCase, type HomeCase } from "@/lib/mock";
import { usingMock } from "@/lib/api";
import { beginWrite, finishWrite } from "@/lib/writeKey";

export default function HomePage() {
  return (
    <Shell>
      <Home />
    </Shell>
  );
}

function Home() {
  const lang = useLang();
  const [safe, setSafe] = useState<SafeToSpend | null>(null);
  const [items, setItems] = useState<Transaction[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [home, list] = await Promise.all([
        api<SafeToSpend>(`/safe-to-spend?language=${lang}`, { lang }),
        api<TransactionList>("/transactions", { lang }),
      ]);
      setSafe(home);
      setItems(list.items);
    } catch (err) {
      setError(err instanceof Error ? err.message : "error");
    } finally {
      setLoading(false);
    }
  }, [lang]);

  useEffect(() => {
    void load();
  }, [load]);

  async function undo(tx: Transaction) {
    const scope = `undo:${tx.id}:${tx.version}`;
    const key = beginWrite(scope, { id: tx.id, version: tx.version });
    try {
      await api(`/transactions/${tx.id}/undo`, {
        method: "POST",
        lang,
        idempotent: true,
        idempotencyKey: key,
        version: tx.version,
      });
      finishWrite(scope);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "error");
    }
  }

  async function split(tx: Transaction) {
    const scope = `split:${tx.id}:${tx.version}`;
    const key = beginWrite(scope, { id: tx.id, version: tx.version });
    try {
      await api(`/transactions/${tx.id}/split`, {
        method: "POST",
        lang,
        idempotent: true,
        idempotencyKey: key,
        version: tx.version,
      });
      finishWrite(scope);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "error");
    }
  }

  function changeCase(homeCase: HomeCase) {
    setHomeCase(homeCase);
    void load();
  }

  if (loading) return <p className="card">{t(lang, "loading")}</p>;
  if (error) {
    return (
      <div className="card">
        <p className="warn">{t(lang, "errorTitle")}</p>
        <p className="muted">{error}</p>
        <button className="btn" type="button" onClick={() => void load()}>
          {t(lang, "retry")}
        </button>
      </div>
    );
  }
  if (!safe) return null;

  return (
    <>
      <section className="card">
        <div className="muted">{t(lang, "homeSafe")}</div>
        {safe.status === "need_info" || safe.safe_today_paise == null ? (
          <>
            <p className="safe">—</p>
            <p>{safe.message_text}</p>
            <p className="muted">
              {t(lang, "needInfo")} {safe.missing.map((key) => missingLabel(lang, key)).join(", ")}
            </p>
          </>
        ) : (
          <>
            <p className="safe">{formatPaise(safe.safe_today_paise, lang)}</p>
            <p>{safe.message_text}</p>
          </>
        )}
        <p className="muted">
          {t(lang, "balanceAge")}: {formatAge(safe.balance_age_minutes, lang)}
        </p>
        {safe.is_stale && safe.status === "ok" ? <p className="warn">{t(lang, "staleWarn")}</p> : null}
        {safe.missing.includes("fresh_balance") ? <p className="warn">{t(lang, "tooOld")}</p> : null}
        {safe.lines.length > 0 ? (
          <>
            <p className="muted">{t(lang, "lines")}</p>
            <ul className="lines">
              {safe.lines.map((line) => (
                <li key={line.key}>
                  <span>{t(lang, `line_${line.key}`)}</span>
                  <span>{formatPaise(line.amount_paise, lang)}</span>
                </li>
              ))}
            </ul>
          </>
        ) : null}
      </section>

      {usingMock() ? (
        <div className="samples">
          {(["normal", "tight_month", "essentials_covered", "need_income", "stale", "too_old", "empty"] as HomeCase[]).map(
            (homeCase) => (
              <button key={homeCase} type="button" onClick={() => changeCase(homeCase)}>
                {homeCase}
              </button>
            ),
          )}
        </div>
      ) : null}

      <SampleAlerts lang={lang} onDone={() => void load()} />

      <section className="card">
        <strong>{t(lang, "recent")}</strong>
        {items && items.length === 0 ? <p className="muted">{t(lang, "emptyRecent")}</p> : null}
        {items?.map((tx) => (
          <div className="tx" key={tx.id}>
            <div>
              <strong>{tx.merchant ?? "—"}</strong>
              <div className="muted">{formatWhen(tx.event_time, lang)}</div>
              {tx.evidence_count > 1 ? <span className="chip">{t(lang, "twoAlerts")}</span> : null}
              {tx.txn_type === "refund" || tx.direction === "credit" ? (
                <span className="chip">{t(lang, "refund")}</span>
              ) : null}
            </div>
            <div>
              <div>
                {tx.direction === "credit" ? "+" : ""}
                {formatPaise(tx.amount_paise, lang)}
              </div>
              <button className="btn secondary" type="button" onClick={() => void undo(tx)}>
                {t(lang, "undo")}
              </button>
              {tx.evidence_count > 1 ? (
                <button className="btn secondary" type="button" onClick={() => void split(tx)}>
                  {t(lang, "split")}
                </button>
              ) : null}
            </div>
          </div>
        ))}
      </section>
    </>
  );
}
