"use client";

import { t, type Lang } from "@/lib/copy";
import { formatPaise } from "@/lib/format";
import type { GoalList, LeakList, Spending } from "@/lib/insights";
import type { SafeToSpend } from "@/lib/contracts";
import type { Loaded } from "@/lib/useInsight";

/** Loading and error text for one tile. */
export function TileState({ state, lang }: { state: Loaded<unknown>; lang: Lang }) {
  if (state.failed) {
    return (
      <div role="alert">
        <p>{t(lang, "tileError")}</p>
        <button className="btn secondary" type="button" onClick={state.retry}>
          {t(lang, "retry")}
        </button>
      </div>
    );
  }
  return <p className="muted">{t(lang, "loading")}</p>;
}

/** Where the money in the account is spoken for. Every part is a line the server sent. */
export function AccountBar({ safe, lang }: { safe: SafeToSpend; lang: Lang }) {
  const line = (key: string) => safe.lines.find((item) => item.key === key)?.amount_paise ?? 0;
  const balance = line("balance");
  const pool = safe.pool_paise ?? 0;
  if (pool <= 0) {
    return (
      <ul className="lines">
        {safe.lines.map((item) => (
          <li key={item.key}>
            <span>{t(lang, `line_${item.key}`)}</span>
            <span>{formatPaise(item.amount_paise, lang)}</span>
          </li>
        ))}
      </ul>
    );
  }
  const parts = [
    { key: "pool", look: "solid", label: t(lang, "untilPayday"), paise: pool },
    { key: "bills", look: "striped", label: t(lang, "line_bills_due"), paise: -line("bills_due") },
    { key: "goal", look: "goal", label: t(lang, "line_goal_set_aside"), paise: -line("goal_set_aside") },
    { key: "buffer", look: "aside", label: t(lang, "line_buffer"), paise: -line("buffer") },
    { key: "pending", look: "aside", label: t(lang, "line_unreflected_pending"), paise: -line("unreflected_pending") },
  ].filter((part) => part.paise > 0);
  return (
    <div className="account">
      <div className="row">
        <span>{t(lang, "inAccount")}</span>
        <b>{formatPaise(balance, lang)}</b>
      </div>
      <div className="seg" aria-hidden="true">
        {parts.map((part) => (
          <i key={part.key} className={part.look} style={{ flex: part.paise }} />
        ))}
      </div>
      <ul className="legend two">
        {parts.map((part) => (
          <li key={part.key}>
            <i className={`swatch ${part.look}`} />
            {part.label} <b>{formatPaise(part.paise, lang)}</b>
          </li>
        ))}
      </ul>
    </div>
  );
}

export function SpendingBars({ data, lang, max = 5 }: { data: Spending; lang: Lang; max?: number }) {
  const rows = data.items.slice(0, max);
  const top = Math.max(...rows.map((row) => Math.max(row.this_month_paise, row.last_month_paise ?? 0)), 1);
  const width = (paise: number) => `${(paise / top) * 100}%`;
  return (
    <ul className="bars">
      {rows.map((row) => {
        const now = row.this_month_paise;
        const before = row.last_month_paise;
        const more = before != null && now > before;
        return (
          <li key={row.category}>
            <span>{t(lang, row.category)}</span>
            <span className="track" aria-hidden="true">
              {before != null && before > now ? <i className="striped" style={{ width: width(before) }} /> : null}
              <i className="left" style={{ width: width(more ? before : now) }} />
              {more ? (
                <i className="short" style={{ left: width(before), width: width(now - before) }} />
              ) : null}
            </span>
            <b>{formatPaise(now, lang)}</b>
            {before != null ? (
              <span className="sr">
                {t(lang, "lastMonth")}: {formatPaise(before, lang)}
              </span>
            ) : null}
          </li>
        );
      })}
    </ul>
  );
}

export function SpendingLegend({ data, lang }: { data: Spending; lang: Lang }) {
  const compare = data.items.some((item) => item.last_month_paise != null);
  return (
    <p className="legend">
      <span>
        <i className="swatch left" />
        {t(lang, "thisMonth")}
      </span>
      {compare ? (
        <>
          <span>
            <i className="swatch striped" />
            {t(lang, "lastMonth")}
          </span>
          <span>
            <i className="swatch short" />
            {t(lang, "moreThanLast")}
          </span>
        </>
      ) : null}
    </p>
  );
}

export function leakName(item: LeakList["items"][number], lang: Lang): string {
  return item.merchant ?? t(lang, "feesAndCharges");
}

export function GoalBar({ goal, lang }: { goal: GoalList["items"][number]; lang: Lang }) {
  const saved = Math.min(goal.saved_paise, goal.target_paise);
  return (
    <div className="goal">
      <div className="row">
        <h2>{goal.name}</h2>
        <span className="muted">
          {t(lang, "savedOf")
            .replace("{saved}", formatPaise(goal.saved_paise, lang))
            .replace("{target}", formatPaise(goal.target_paise, lang))}
        </span>
      </div>
      <div className="seg low" aria-hidden="true">
        {saved > 0 ? <i className="solid" style={{ flex: saved }} /> : null}
        {saved < goal.target_paise ? <i className="striped" style={{ flex: goal.target_paise - saved }} /> : null}
      </div>
    </div>
  );
}
