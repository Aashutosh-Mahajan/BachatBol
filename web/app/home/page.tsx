"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { FitText } from "@/components/FitText";
import { SampleAlerts } from "@/components/SampleAlerts";
import { VoicePanel } from "@/components/VoicePanel";
import { Shell, useLang } from "@/components/Shell";
import { api, usingMock } from "@/lib/api";
import { dayStrip, formatDayMonth, formatLongDate, formatWaitDate, formatWeekday } from "@/lib/calendar";
import { missingLabel, t } from "@/lib/copy";
import type { SafeToSpend, Transaction, TransactionList } from "@/lib/contracts";
import { formatAge, formatPaise, formatWhen } from "@/lib/format";
import { setHomeCase, type HomeCase } from "@/lib/mock";
import { getToken, isDemo } from "@/lib/session";
import { homeShouldReload } from "@/lib/sessionReload";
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
  const [privateAccount, setPrivateAccount] = useState(false);
  const [items, setItems] = useState<Transaction[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [tearFrom, setTearFrom] = useState<string | null>(null);
  const lastPaise = useRef<number | null | undefined>(undefined);
  const lastShown = useRef<string>("");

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
    const sync = () => {
      if (!homeShouldReload(getToken())) return;
      setPrivateAccount(!isDemo());
      void load();
    };
    sync();
    window.addEventListener("bachatbol:session", sync);
    return () => window.removeEventListener("bachatbol:session", sync);
  }, [load]);

  const shownAmount =
    safe && safe.status !== "need_info" && safe.safe_today_paise != null
      ? formatPaise(safe.safe_today_paise, lang)
      : "—";

  useEffect(() => {
    if (!safe) return;
    const next = safe.safe_today_paise;
    if (lastPaise.current !== undefined && lastPaise.current !== next && lastShown.current) {
      setTearFrom(lastShown.current);
    }
    lastPaise.current = next;
    lastShown.current = shownAmount;
  }, [safe, shownAmount]);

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

  if (error && !safe) {
    return (
      <div className="sheet">
        <p className="warn">{t(lang, "errorTitle")}</p>
        <p className="muted">{error}</p>
        <button className="btn" type="button" onClick={() => void load()}>
          {t(lang, "retry")}
        </button>
      </div>
    );
  }

  const strip = safe ? dayStrip(safe.days_left, safe.next_income_date) : null;
  const missingNumber = !safe || safe.status === "need_info" || safe.safe_today_paise == null;

  return (
    <>
      <div className="cal">
        <div className="under" />
        <div className="leaf">
          <div className="day">
            <span>{formatWeekday(lang)}</span>
            <span>{formatLongDate(lang)}</span>
          </div>
          <div className="today">
            <b>{t(lang, "homeSafe")}</b>
            {loading && !safe ? (
              <p className="say">{t(lang, "loading")}</p>
            ) : (
              <>
                {missingNumber ? (
                  <span className="big dash">—</span>
                ) : (
                  <FitText className="big" text={shownAmount} max={150} />
                )}
                {safe ? <p className="say">{safe.message_text}</p> : <p className="say">{t(lang, "loading")}</p>}
              </>
            )}
          </div>
          {safe && missingNumber ? (
            <p className="say" style={{ padding: "0 18px 16px" }}>
              {t(lang, "needInfo")} {safe.missing.map((key) => missingLabel(lang, key)).join(", ")}
            </p>
          ) : null}
          {privateAccount ? (
            <p className="say" style={{ padding: "0 18px 16px" }}>
              {t(lang, "billsNotCounted")}
            </p>
          ) : null}
          {safe?.is_stale && safe.status === "ok" ? (
            <p className="stale">
              <svg viewBox="0 0 24 24" aria-hidden="true">
                <circle cx="12" cy="12" r="9" />
                <path d="M12 7v6l4 2" />
              </svg>
              {t(lang, "staleWarn")}
            </p>
          ) : null}
          {safe?.missing.includes("fresh_balance") ? (
            <p className="stale">
              <svg viewBox="0 0 24 24" aria-hidden="true">
                <circle cx="12" cy="12" r="9" />
                <path d="M12 7v6l4 2" />
              </svg>
              {t(lang, "tooOld")}
            </p>
          ) : null}
          {safe ? (
            <p className="muted" style={{ padding: "0 18px 12px" }}>
              {t(lang, "balanceAge")}: {formatAge(safe.balance_age_minutes, lang)}
            </p>
          ) : null}
          {strip && !missingNumber ? (
            <ol className="run" aria-label={safe?.next_income_date ? formatWaitDate(safe.next_income_date, lang) : ""}>
              {strip.map((item, index) => (
                <li
                  key={`${item.gap ? "gap" : item.day}-${index}`}
                  className={item.income ? "income" : item.gap ? "gap" : undefined}
                >
                  {item.income ? (
                    <svg viewBox="0 0 24 24" aria-hidden="true">
                      <path d="M12 4v13m-5-5 5 5 5-5M5 21h14" />
                    </svg>
                  ) : null}
                  {item.gap
                    ? "…"
                    : item.income && (safe?.days_left ?? 0) > 12 && safe?.next_income_date
                      ? formatDayMonth(safe.next_income_date, lang)
                      : item.day}
                </li>
              ))}
            </ol>
          ) : null}
        </div>
        {tearFrom ? (
          <div
            className="leaf tear"
            aria-hidden="true"
            onAnimationEnd={() => setTearFrom(null)}
          >
            <div className="day">
              <span>{formatWeekday(lang)}</span>
              <span>{formatLongDate(lang)}</span>
            </div>
            <div className="today">
              <b>{t(lang, "homeSafe")}</b>
              <FitText className="big" text={tearFrom} max={150} />
            </div>
          </div>
        ) : null}
      </div>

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

      <VoicePanel lang={lang} onSaved={() => void load()} />

      <SampleAlerts lang={lang} onDone={() => void load()} />

      {safe && safe.lines.length > 0 ? (
        <section className="card">
          <details className="fold">
            <summary>{t(lang, "lines")}</summary>
            <ul className="lines">
              {safe.lines.map((line) => (
                <li key={line.key}>
                  <span>{t(lang, `line_${line.key}`)}</span>
                  <span>{formatPaise(line.amount_paise, lang)}</span>
                </li>
              ))}
            </ul>
          </details>
        </section>
      ) : null}

      <section className="card">
        <strong>{t(lang, "recent")}</strong>
        {items && items.length === 0 ? <p className="muted">{t(lang, "emptyRecent")}</p> : null}
        {items?.map((tx) => (
          <div className="tx" key={tx.id}>
            <div style={{ flex: 1, minWidth: 0 }}>
              <strong>{tx.merchant ?? "—"}</strong>
              <div className="muted">{formatWhen(tx.event_time, lang)}</div>
              {tx.evidence_count > 1 ? <span className="chip">{t(lang, "twoAlerts")}</span> : null}
              {tx.txn_type === "refund" ? <span className="chip">{t(lang, "refund")}</span> : null}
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
      {error && safe ? <p className="warn">{error}</p> : null}
    </>
  );
}
