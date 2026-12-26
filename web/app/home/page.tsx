"use client";

import { STATEMENTS, StatementPanel } from "@/components/StatementPanel";

import Link from "next/link";
import { useState } from "react";
import { FitText } from "@/components/FitText";
import { ForecastTile } from "@/components/ForecastTile";
import { Payments } from "@/components/Payments";
import { Shell, useLang } from "@/components/Shell";
import { AccountBar, GoalBar, leakName, SpendingBars, SpendingLegend, TileState } from "@/components/Tiles";
import { api, usingMock } from "@/lib/api";
import { missingLabel, t, type Lang } from "@/lib/copy";
import type { SafeToSpend } from "@/lib/contracts";
import { formatAge, formatPaise } from "@/lib/format";
import { billsStillUncounted, loadBills, loadGoals, loadLeaks, loadSpending, type Insight } from "@/lib/insights";
import { setHomeCase, type HomeCase } from "@/lib/mock";
import { useInsight, type Loaded } from "@/lib/useInsight";
import { useSession } from "@/lib/useSession";

const CASES: HomeCase[] = ["normal", "tight_month", "essentials_covered", "need_income", "stale", "too_old", "empty"];

export default function HomePage() {
  return (
    <Shell>
      <Home />
    </Shell>
  );
}

function Home() {
  const lang = useLang();
  const session = useSession();
  const [round, setRound] = useState(0);
  if (!session) return <p className="muted">{t(lang, "loading")}</p>;
  return (
    <>
      {STATEMENTS && <StatementPanel lang={lang} onSaved={() => setRound(n => n + 1)} />}
      <Dashboard key={round} lang={lang} demo={session.demo} version={session.version} />
      {usingMock() ? (
        <div className="samples mock-cases">
          {CASES.map((name) => (
            <button
              key={name}
              type="button"
              onClick={() => {
                setHomeCase(name);
                setRound((n) => n + 1);
              }}
            >
              {name}
            </button>
          ))}
        </div>
      ) : null}
    </>
  );
}

async function loadSafe(lang: Lang): Promise<Insight<SafeToSpend>> {
  const data = await api<SafeToSpend>(`/safe-to-spend?language=${lang}`, { lang });
  if (!Array.isArray(data?.lines)) throw new Error("BAD_REPLY");
  return { data, sample: false };
}

function Dashboard({ lang, demo, version }: { lang: Lang; demo: boolean; version: number }) {
  const key = `${lang}:${version}`;
  const safe = useInsight(() => loadSafe(lang), key);
  const leaks = useInsight(() => loadLeaks(lang), key);
  const spending = useInsight(() => loadSpending(lang), key);
  const goals = useInsight(() => loadGoals(lang), key);
  const bills = useInsight(() => loadBills(lang), key);

  return (
    <div className="dash">
      <SafeTile state={safe} lang={lang} privateAccount={!demo} billsNote={!demo && billsStillUncounted(bills.row)} />
      <Link href="/buy/" className="tile coral ask">
        <strong>{t(lang, "askOrBuy")}</strong>
        <span className="round" aria-hidden="true">
          <svg viewBox="0 0 24 24">
            <path d="M5 12h14m-6-6 6 6-6 6" />
          </svg>
        </span>
      </Link>
      <ForecastTile
        lang={lang}
        demo={demo}
        version={version}
        payday={safe.row?.data.next_income_date?.slice(0, 10) ?? null}
      />

      <section className="tile pale leaks">
        {!leaks.row ? (
          <TileState state={leaks} lang={lang} />
        ) : leaks.row.data.items.length === 0 ? (
          <h2>{t(lang, leaks.row.data.status === "ok" ? "noLeaks" : "leaksLater")}</h2>
        ) : (
          <>
            <Link href="/leaks/" className="plain">
              <h2>
                <span className="sum">{formatPaise(leaks.row.data.total_yearly_paise, lang)}</span>{" "}
                {t(lang, "slipping")}
              </h2>
            </Link>
            <ul className="leak-list">
              {leaks.row.data.items.slice(0, 4).map((item) => (
                <li key={item.id}>
                  <b>{leakName(item, lang)}</b>
                  <b>{formatPaise(item.yearly_paise, lang)}</b>
                  <span className="muted">{item.finding_text}</span>
                </li>
              ))}
            </ul>
          </>
        )}
      </section>

      <section className="tile spending">
        {!spending.row ? (
          <TileState state={spending} lang={lang} />
        ) : (
          <>
            <h2>{spending.row.data.finding_text}</h2>
            <SpendingBars data={spending.row.data} lang={lang} />
            <SpendingLegend data={spending.row.data} lang={lang} />
          </>
        )}
      </section>

      {goals.row?.missing ? null : (
        <section className="tile pale goals">
          {!goals.row ? (
            <TileState state={goals} lang={lang} />
          ) : goals.row.data.items.length === 0 ? (
            <p>{t(lang, "noGoals")}</p>
          ) : (
            <GoalBar goal={goals.row.data.items[0]} lang={lang} />
          )}
        </section>
      )}

      <section className="tile recent">
        <div className="row">
          <h2>{t(lang, "recent")}</h2>
          <Link href="/spending/" className="see">{t(lang, "seeAll")}</Link>
        </div>
        <Payments lang={lang} version={version} max={2} />
      </section>
      {demo ? null : (
        <p className="muted demo-again">
          <Link href="/settings/">{t(lang, "demoAgain")}</Link>
        </p>
      )}
    </div>
  );
}

function SafeTile({
  state,
  lang,
  privateAccount,
  billsNote,
}: {
  state: Loaded<SafeToSpend>;
  lang: Lang;
  privateAccount: boolean;
  billsNote: boolean;
}) {
  const safe = state.row?.data;
  if (!safe) {
    return (
      <section className="tile pale safe-tile">
        <h2 className="label">{t(lang, "safeToSpendToday")}</h2>
        <TileState state={state} lang={lang} />
      </section>
    );
  }
  const unknown = safe.status === "need_info" || safe.safe_today_paise == null;
  const plain = safe.home_state === "normal" && safe.pool_paise != null && safe.days_left != null;
  return (
    <section className="tile pale safe-tile">
      <h2 className="label">{t(lang, "safeToSpendToday")}</h2>
      {unknown ? (
        <span className="big">—</span>
      ) : (
        <FitText className="big" text={formatPaise(safe.safe_today_paise ?? 0, lang)} max={98} />
      )}
      <p className="say">
        {plain
          ? t(lang, "hasToLast")
              .replace("{amount}", formatPaise(safe.pool_paise ?? 0, lang))
              .replace("{days}", String(safe.days_left))
          : safe.message_text}
      </p>
      {unknown ? (
        <>
          <p>
            {t(lang, "needInfo")} {safe.missing.map((name) => missingLabel(lang, name)).join(", ")}
          </p>
          <Link className="btn" href="/settings/">
            {t(lang, "settings")}
          </Link>
        </>
      ) : null}
      {privateAccount && billsNote ? (
        <p className="note">
          {t(lang, "billsNotCounted")} <Link href="/bills/">{t(lang, "bills")}</Link>
        </p>
      ) : null}
      {safe.is_stale && !unknown ? (
        <p className="note">
          {t(lang, "staleWarn")} {formatAge(safe.balance_age_minutes, lang)}
        </p>
      ) : null}
      {safe.missing.includes("fresh_balance") ? <p className="note">{t(lang, "tooOld")}</p> : null}
      {!unknown && safe.lines.length > 0 ? <AccountBar safe={safe} lang={lang} /> : null}
    </section>
  );
}
