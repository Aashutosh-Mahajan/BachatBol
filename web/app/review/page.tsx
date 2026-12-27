"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { CategorySelect, type Category } from "@/components/CategorySelect";
import { Shell, useLang } from "@/components/Shell";
import { api } from "@/lib/api";
import { t } from "@/lib/copy";
import type { CaptureManual, CaptureResult, Draft, DraftConfirm, DraftList } from "@/lib/contracts";
import { parseRupeesToPaise } from "@/lib/amount";
import { formatWaitDate, istYmd } from "@/lib/calendar";
import { formatPaise, toIstIso } from "@/lib/format";
import { getToken } from "@/lib/session";
import { homeShouldReload } from "@/lib/sessionReload";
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
  const [savedDay, setSavedDay] = useState<string | null>(null);
  const savedNote = useRef<HTMLDivElement>(null);
  const [amountById, setAmountById] = useState<Record<string, string>>({});

  const [categoryById, setCategoryById] = useState<Record<string, Category | null>>({});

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
    const sync = () => {
      if (!homeShouldReload(getToken())) return;
      void load();
    };
    window.addEventListener("bachatbol:session", sync);
    return () => window.removeEventListener("bachatbol:session", sync);
  }, [load]);

  useEffect(() => {
    if (savedDay) savedNote.current?.scrollIntoView({ block: "center" });
  }, [savedDay]);

  function needsSameOrNew(draft: Draft) {
    return Boolean(draft.possible_duplicate_of) || draft.missing.includes("same_or_new") || draft.reason === "possible_duplicate";
  }

  async function confirm(draft: Draft, mergeInto: string | null) {
    const typed = amountById[draft.id];
    const amount_paise =
      draft.proposed.amount_paise ??
      (typed ? parseRupeesToPaise(typed) : null);
    if (amount_paise == null) {
      setError(t(lang, "voiceNeedAmount"));
      return;
    }
    const final: CaptureManual = {
      txn_type: draft.proposed.txn_type,
      direction: draft.proposed.direction,
      amount_paise,
      merchant: draft.proposed.merchant,
      category: draft.id in categoryById ? categoryById[draft.id] : draft.proposed.category,
      essential: draft.proposed.essential,
      account_last4: draft.proposed.account_last4,
      event_time: draft.proposed.event_time ?? toIstIso(),
    };
    const body: DraftConfirm = { final, merge_into: mergeInto };
    const scope = `confirm:${draft.id}:${mergeInto ?? "new"}`;
    const key = beginWrite(scope, { version: draft.version, body });
    setSavedDay(null);
    try {
      const result = await api<CaptureResult>(`/drafts/${draft.id}/confirm`, {
        method: "POST",
        body,
        lang,
        idempotent: true,
        idempotencyKey: key,
        version: draft.version,
      });
      finishWrite(scope);
      setSavedDay(istYmd(new Date(result?.transaction?.event_time ?? final.event_time)));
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

  if (loading && !drafts) return <p className="q">{t(lang, "loading")}</p>;
  if (error && !drafts) {
    return (
      <div className="tile">
        <p className="warn">{t(lang, "errorTitle")}</p>
        <button className="btn" type="button" onClick={() => void load()}>
          {t(lang, "retry")}
        </button>
      </div>
    );
  }

  return (
    <section className="page cards">
      {error ? <p className="warn">{error}</p> : null}
      <div aria-live="polite" ref={savedNote}>
        {savedDay ? (
          <div className="tile">
            <p>
              <strong>{t(lang, "saved")}</strong> {formatWaitDate(savedDay, lang)}
            </p>
            <Link className="btn" href="/spending/">
              {t(lang, "spending")}
            </Link>
          </div>
        ) : null}
      </div>
      {drafts && drafts.length === 0 ? <div className="tile"><p className="q">{t(lang, "emptyReview")}</p></div> : null}
      {process.env.NEXT_PUBLIC_STATEMENTS === "1" && drafts?.some(needsSameOrNew) && (
        <p className="muted">{lang === "hi-IN"
          ? "मिलते-जुलते भुगतान एक-एक कर जाँचें। एक ही भुगतान को दो बार न जोड़ें।"
          : "Check possible matches one at a time so you don’t add a payment twice."}</p>
      )}
      {drafts?.map((draft) => (
        <div className="tile pale review-tx" key={draft.id}>
          <strong>{draft.proposed.merchant ?? "—"}</strong>
          {draft.proposed.event_time ? (
            <div className="muted">{formatWaitDate(istYmd(new Date(draft.proposed.event_time)), lang)}</div>
          ) : null}
          <div className="muted">{t(lang, `reviewReason_${draft.reason}`)}</div>
          <div className="muted">
            {draft.missing.map((field) => t(lang, `missingField_${field}`)).join(", ")}
          </div>
          {draft.proposed.amount_paise != null ? (
            <div className="amt">
              {draft.proposed.direction === "credit" ? "+" : ""}
              {formatPaise(draft.proposed.amount_paise, lang)}
            </div>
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
          {draft.proposed.direction === "debit" ? (
            <CategorySelect
              id={`category-${draft.id}`}
              lang={lang}
              value={draft.id in categoryById ? categoryById[draft.id] : draft.proposed.category}
              empty="noCategory"
              onChange={(next) => setCategoryById((prev) => ({ ...prev, [draft.id]: next }))}
            />
          ) : null}
          {needsSameOrNew(draft) ? (
            <>
              <button
                className="pick"
                type="button"
                onClick={() => void (draft.possible_duplicate_of
                  ? confirm(draft, draft.possible_duplicate_of)
                  : reject(draft))}
              >
                {t(lang, "samePayment")}
              </button>
              <button className="pick" type="button" onClick={() => void confirm(draft, null)}>
                {t(lang, "newPayment")}
              </button>
            </>
          ) : (
            <button className="btn" type="button" onClick={() => void confirm(draft, null)}>
              {t(lang, "confirm")}
            </button>
          )}
          <button className="quiet" type="button" onClick={() => void reject(draft)}>
            {t(lang, "reject")}
          </button>
        </div>
      ))}
    </section>
  );
}
