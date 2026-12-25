"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { FitText } from "@/components/FitText";
import { ForecastChart } from "@/components/ForecastChart";
import { SampleAlerts } from "@/components/SampleAlerts";
import { VoicePanel } from "@/components/VoicePanel";
import { Shell, useLang } from "@/components/Shell";
import { api, usingMock } from "@/lib/api";
import { missingLabel, t } from "@/lib/copy";
import type { SafeToSpend, Transaction, TransactionList } from "@/lib/contracts";
import { formatAge, formatPaise, formatWhen } from "@/lib/format";
import { loadAgentAnswer, loadForecast, loadGoals, loadLeaks, loadSpending, type AgentAnswer, type Forecast, type GoalList, type Insight, type LeakList, type Spending } from "@/lib/insights";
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
  const [forecast, setForecast] = useState<Insight<Forecast> | null>(null);
  const [spending, setSpending] = useState<Insight<Spending> | null>(null);
  const [leaks, setLeaks] = useState<Insight<LeakList> | null>(null);
  const [goals, setGoals] = useState<Insight<GoalList> | null>(null);
  const [answer, setAnswer] = useState<Insight<AgentAnswer> | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [home, list, nextForecast, nextSpending, nextLeaks, nextGoals, nextAnswer] = await Promise.all([
        api<SafeToSpend>(`/safe-to-spend?language=${lang}`, { lang }),
        api<TransactionList>("/transactions", { lang }),
        loadForecast(lang),
        loadSpending(lang),
        loadLeaks(lang),
        loadGoals(lang),
        loadAgentAnswer(lang),
      ]);
      setSafe(home);
      setItems(list.items);
      setForecast(nextForecast);
      setSpending(nextSpending);
      setLeaks(nextLeaks);
      setGoals(nextGoals);
      setAnswer(nextAnswer);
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

  const missingNumber = !safe || safe.status === "need_info" || safe.safe_today_paise == null;
  const purchasePaise = forecast?.data.purchase?.price_paise ?? 0;
  const chartDays = forecast?.data.with_purchase?.days ?? forecast?.data.base.days ?? [];
  const sampleBits = [forecast, spending, leaks, goals, answer].some((item) => item?.sample);

  return (
    <div className="dash">
      {sampleBits ? <p className="sample-note">{t(lang, "sampleInsight")}</p> : null}
      <div className="dash-top">
        <div className="dash-side">
          <section className="tile pale">
            <div>{t(lang, "safeToSpendToday")}</div>
            {loading && !safe ? (
              <p className="say">{t(lang, "loading")}</p>
            ) : missingNumber ? (
              <span className="big dash">—</span>
            ) : (
              <FitText className="big" text={shownAmount} max={150} />
            )}
            {safe ? <p className="say">{safe.message_text}</p> : <p className="say">{t(lang, "loading")}</p>}
            {safe && missingNumber ? (
              <p className="say">
                {t(lang, "needInfo")} {safe.missing.map((key) => missingLabel(lang, key)).join(", ")}
              </p>
            ) : null}
            {privateAccount ? <p className="say">{t(lang, "billsNotCounted")}</p> : null}
            {safe?.is_stale && safe.status === "ok" ? <p className="stale">{t(lang, "staleWarn")}</p> : null}
            {safe?.missing.includes("fresh_balance") ? <p className="stale">{t(lang, "tooOld")}</p> : null}
            {safe ? (
              <p className="muted">
                {t(lang, "balanceAge")}: {formatAge(safe.balance_age_minutes, lang)}
              </p>
            ) : null}
          </section>
          <Link href="/buy/" className="tile coral ask-tile">
            <span className="mic" aria-hidden="true">
              <svg viewBox="0 0 24 24">
                <rect x="8.5" y="2" width="7" height="12" rx="3.5" />
                <path d="M4.5 11a7.5 7.5 0 0 0 15 0M12 18.5V22" />
              </svg>
            </span>
            <strong>{t(lang, "askOrBuy")}</strong>
          </Link>
        </div>
        <section className="tile">
          <h2>{forecast?.data.message_text ?? t(lang, "loading")}</h2>
          {answer ? <p className="muted">{answer.data.reply_text}</p> : null}
          {chartDays.length > 0 ? <ForecastChart days={chartDays} purchasePaise={purchasePaise} lang={lang} /> : null}
          <p className="muted">
            {t(lang, "leftAfterBuying")} · {t(lang, "usedByPurchase")} · {t(lang, "moneyShort")}
          </p>
        </section>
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

      <div className="dash-bottom">
        <section className="tile pale">
          <h2>{leaks ? formatPaise(leaks.data.total_yearly_paise, lang) : "—"}</h2>
          <p className="muted">{t(lang, "leaks")}</p>
          {leaks?.data.items.map((item) => (
            <div className="leak-row" key={item.id}>
              <span>{item.finding_text}</span>
              <b>{formatPaise(item.yearly_paise, lang)}</b>
            </div>
          ))}
        </section>
        <section className="tile">
          <h2>{spending?.data.finding_text ?? t(lang, "spending")}</h2>
          {spending?.data.items.map((item) => (
            <div className="spend-row" key={item.category}>
              <span>{t(lang, item.category)}</span>
              <b>{formatPaise(item.this_month_paise, lang)}</b>
            </div>
          ))}
        </section>
        <section className="tile pale">
          {goals?.data.items.map((goal) => (
            <div key={goal.id}>
              <div className="row">
                <h2>{goal.name}</h2>
                <span className="muted">
                  {formatPaise(goal.saved_paise, lang)} / {formatPaise(goal.target_paise, lang)}
                </span>
              </div>
              <div className="goal-seg">
                <i className="saved" style={{ flex: Math.max(goal.saved_paise, 1) }} />
                <i className="rest" style={{ flex: Math.max(goal.target_paise - goal.saved_paise, 1) }} />
              </div>
            </div>
          ))}
          {answer ? (
            <p className="muted" style={{ marginTop: 12 }}>
              {t(lang, "howAnswerMade")}: {answer.data.coach_text}
            </p>
          ) : null}
        </section>
      </div>

      {safe && safe.lines.length > 0 ? (
        <section className="tile">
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

      <section className="tile">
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
    </div>
  );
}
