"use client";

import { useState } from "react";
import { api } from "@/lib/api";
import { t, type Lang } from "@/lib/copy";
import type { Transaction, TransactionList } from "@/lib/contracts";
import { formatPaise, formatWhen } from "@/lib/format";
import type { Insight } from "@/lib/insights";
import { TileState } from "@/components/Tiles";
import { useInsight } from "@/lib/useInsight";
import { beginWrite, finishWrite } from "@/lib/writeKey";

async function loadPayments(lang: Lang): Promise<Insight<TransactionList>> {
  const data = await api<TransactionList>("/transactions", { lang });
  if (!Array.isArray(data?.items)) throw new Error("BAD_REPLY");
  return { data, sample: false };
}

const FIRST = 8;

/** Pass max for the short list on the overview, without the undo buttons. */
export function Payments({ lang, version, max, onChanged }: { lang: Lang; version: number; max?: number; onChanged?: () => void }) {
  const state = useInsight(() => loadPayments(lang), `${lang}:${version}`);
  const [error, setError] = useState<string | null>(null);
  const [all, setAll] = useState(false);
  const items = state.row?.data.items;
  if (!items) return <TileState state={state} lang={lang} />;

  async function change(tx: Transaction, action: "undo" | "split") {
    const scope = `${action}:${tx.id}:${tx.version}`;
    setError(null);
    try {
      await api(`/transactions/${tx.id}/${action}`, {
        method: "POST",
        lang,
        idempotent: true,
        idempotencyKey: beginWrite(scope, { id: tx.id, version: tx.version }),
        version: tx.version,
      });
      finishWrite(scope);
      state.retry();
      onChanged?.();
    } catch (err) {
      setError(err instanceof Error ? err.message : "error");
    }
  }

  return (
    <>
      {items.length === 0 ? <p className="muted">{t(lang, "emptyRecent")}</p> : null}
      {error ? (
        <p className="warn" role="alert">
          {error}
        </p>
      ) : null}
      {items.slice(0, max ?? (all ? undefined : FIRST)).map((tx) => (
        <div className="tx" key={tx.id}>
          <div className="grow">
            <strong>{tx.merchant ?? t(lang, "noName")}</strong>
            <div className="muted">{formatWhen(tx.event_time, lang)}</div>
            {tx.evidence_count > 1 ? <span className="chip">{t(lang, "twoAlerts")}</span> : null}
            {tx.txn_type === "refund" ? <span className="chip">{t(lang, "refund")}</span> : null}
          </div>
          <div className="tx-end">
            <b>
              {tx.direction === "credit" ? "+" : ""}
              {formatPaise(tx.amount_paise, lang)}
            </b>
            {max ? null : (
              <span>
                <button
                  className="btn secondary"
                  type="button"
                  aria-label={`${t(lang, "undo")}: ${tx.merchant ?? t(lang, "noName")}`}
                  onClick={() => void change(tx, "undo")}
                >
                  {t(lang, "undo")}
                </button>
                {tx.evidence_count > 1 ? (
                  <button className="btn secondary" type="button" onClick={() => void change(tx, "split")}>
                    {t(lang, "split")}
                  </button>
                ) : null}
              </span>
            )}
          </div>
        </div>
      ))}
      {!max && !all && items.length > FIRST ? (
        <button className="btn secondary more" type="button" onClick={() => setAll(true)}>
          {t(lang, "showAll").replace("{count}", String(items.length))}
        </button>
      ) : null}
    </>
  );
}
