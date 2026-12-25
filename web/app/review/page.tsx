"use client";

import { useCallback, useEffect, useState } from "react";
import { Shell, useLang } from "@/components/Shell";
import { api } from "@/lib/api";
import { t } from "@/lib/copy";
import type { CaptureManual, Draft, DraftConfirm, DraftList } from "@/lib/contracts";
import { formatPaise, toIstIso } from "@/lib/format";
import { beginWrite, finishWrite } from "@/lib/writeKey";

export default function ReviewPage() {
  return (
    <Shell>
      <Review />
    </Shell>
  );
}

function Review() {
  const lang = useLang();
  const [drafts, setDrafts] = useState<Draft[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [amountById, setAmountById] = useState<Record<string, string>>({});

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const list = await api<DraftList>("/drafts", { lang });
      setDrafts(list.items);
    } catch (err) {
      setError(err instanceof Error ? err.message : "error");
    } finally {
      setLoading(false);
    }
  }, [lang]);

  useEffect(() => {
    void load();
  }, [load]);

  function needsSameOrNew(draft: Draft) {
    return Boolean(draft.possible_duplicate_of) || draft.missing.includes("same_or_new") || draft.reason === "possible_duplicate";
  }

  async function confirm(draft: Draft, mergeInto: string | null) {
    const typed = amountById[draft.id];
    const amount_paise =
      draft.proposed.amount_paise ??
      (typed && /^\d+(\.\d{1,2})?$/.test(typed)
        ? Number(typed.split(".")[0]) * 100 + Number(((typed.split(".")[1] ?? "") + "00").slice(0, 2))
        : null);
    if (amount_paise == null) {
      setError(lang === "hi-IN" ? "रकम लिखें।" : "Enter the amount.");
      return;
    }
    const final: CaptureManual = {
      txn_type: draft.proposed.txn_type,
      direction: draft.proposed.direction,
      amount_paise,
      merchant: draft.proposed.merchant,
      category: draft.proposed.category,
      essential: draft.proposed.essential,
      account_last4: draft.proposed.account_last4,
      event_time: draft.proposed.event_time ?? toIstIso(),
    };
    const body: DraftConfirm = { final, merge_into: mergeInto };
    const scope = `confirm:${draft.id}:${mergeInto ?? "new"}`;
    const key = beginWrite(scope, { version: draft.version, body });
    try {
      await api(`/drafts/${draft.id}/confirm`, {
        method: "POST",
        body,
        lang,
        idempotent: true,
        idempotencyKey: key,
        version: draft.version,
      });
      finishWrite(scope);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "error");
    }
  }

  async function reject(draft: Draft) {
    const scope = `reject:${draft.id}`;
    const key = beginWrite(scope, { version: draft.version });
    try {
      await api(`/drafts/${draft.id}/reject`, {
        method: "POST",
        lang,
        idempotent: true,
        idempotencyKey: key,
        version: draft.version,
      });
      finishWrite(scope);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "error");
    }
  }

  if (loading) return <p className="card">{t(lang, "loading")}</p>;
  if (error && !drafts) {
    return (
      <div className="card">
        <p className="warn">{t(lang, "errorTitle")}</p>
        <button className="btn" type="button" onClick={() => void load()}>
          {t(lang, "retry")}
        </button>
      </div>
    );
  }

  return (
    <section className="card">
      {error ? <p className="warn">{error}</p> : null}
      {drafts && drafts.length === 0 ? <p className="muted">{t(lang, "emptyReview")}</p> : null}
      {drafts?.map((draft) => (
        <div className="tx review-tx" key={draft.id}>
          <div>
            <strong>{draft.proposed.merchant ?? "—"}</strong>
            <div className="muted">{t(lang, `reviewReason_${draft.reason}`)}</div>
            <div className="muted">
              {draft.missing.map((field) => t(lang, `missingField_${field}`)).join(", ")}
            </div>
            {draft.proposed.amount_paise != null ? (
              <div>{formatPaise(draft.proposed.amount_paise, lang)}</div>
            ) : (
              <input
                inputMode="decimal"
                placeholder={t(lang, "amount")}
                value={amountById[draft.id] ?? ""}
                onChange={(e) => {
                  finishWrite(`confirm:${draft.id}:new`);
                  if (draft.possible_duplicate_of) finishWrite(`confirm:${draft.id}:${draft.possible_duplicate_of}`);
                  setAmountById((prev) => ({ ...prev, [draft.id]: e.target.value }));
                }}
              />
            )}
          </div>
          <div>
            {needsSameOrNew(draft) ? (
              <>
                <button
                  className="btn"
                  type="button"
                  disabled={!draft.possible_duplicate_of}
                  onClick={() => void confirm(draft, draft.possible_duplicate_of)}
                >
                  {t(lang, "samePayment")}
                </button>
                <button className="btn" type="button" onClick={() => void confirm(draft, null)}>
                  {t(lang, "newPayment")}
                </button>
              </>
            ) : (
              <button className="btn" type="button" onClick={() => void confirm(draft, null)}>
                {t(lang, "confirm")}
              </button>
            )}
            <button className="btn secondary" type="button" onClick={() => void reject(draft)}>
              {t(lang, "reject")}
            </button>
          </div>
        </div>
      ))}
    </section>
  );
}
