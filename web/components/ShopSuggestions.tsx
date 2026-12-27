"use client";

import { useState } from "react";
import { api, ApiError } from "@/lib/api";
import { rememberGrant } from "@/lib/consentGrants";
import type { CaptureManual, ConsentRequest, ShopSuggestion, ShopSuggestionList, TransactionDetail } from "@/lib/contracts";
import { t, type Lang } from "@/lib/copy";
import { getToken } from "@/lib/session";
import { beginWrite, finishWrite } from "@/lib/writeKey";

/** Categories to check for shops without one. A tap saves one; until then nothing changes. */
export function ShopSuggestions({ lang, onSaved }: { lang: Lang; onSaved: () => void }) {
  const [items, setItems] = useState<ShopSuggestion[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [needsConsent, setNeedsConsent] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function suggest(allow: boolean) {
    const token = getToken();
    const same = () => token === getToken();
    setBusy(true);
    setError(null);
    try {
      if (allow) {
        const body: ConsentRequest = { purpose: "sarvam_text", granted: true, policy_version: "1", language: lang };
        await api("/consents", { method: "POST", body, lang, idempotent: true, idempotencyKey: beginWrite("consents", body), token });
        finishWrite("consents");
        if (!same()) return;
        rememberGrant("sarvam_text");
      }
      const found = await api<ShopSuggestionList>("/shops/suggestions", {
        method: "POST",
        lang,
        idempotent: true,
        idempotencyKey: crypto.randomUUID(),
        token,
      });
      if (!same()) return;
      setNeedsConsent(false);
      setItems(found.items);
    } catch (err) {
      if (!same()) return;
      if (err instanceof ApiError && err.status === 403) setNeedsConsent(true);
      else setError(t(lang, "shopsDown"));
    } finally {
      setBusy(false);
    }
  }

  async function use({ transaction: tx, category }: ShopSuggestion) {
    const body: CaptureManual = {
      txn_type: tx.txn_type,
      direction: tx.direction,
      amount_paise: tx.amount_paise,
      merchant: tx.merchant,
      category,
      essential: tx.essential,
      account_last4: tx.account_last4,
      event_time: tx.event_time,
    };
    setBusy(true);
    setError(null);
    try {
      await api<TransactionDetail>(`/transactions/${tx.id}`, { method: "PUT", body, lang, version: tx.version });
      setItems((now) => now?.filter((item) => item.transaction.id !== tx.id) ?? null);
      onSaved();
    } catch (err) {
      setError(err instanceof Error ? err.message : "error");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="shop-suggestions">
      <p className="muted">{t(lang, "shopsNote")}</p>
      <button className="btn secondary" type="button" disabled={busy} onClick={() => void suggest(needsConsent)}>
        {t(lang, busy ? "loading" : needsConsent ? "shopsAllow" : "shopsAsk")}
      </button>
      <div aria-live="polite">
        {error ? <p className="warn">{error}</p> : null}
        {items?.length === 0 ? <p className="muted">{t(lang, "shopsNone")}</p> : null}
      </div>
      {items?.map((item) => (
        <div className="tx" key={item.transaction.id}>
          <div className="grow">
            <strong>{item.transaction.merchant}</strong>
            {item.similar_to ? (
              <div className="muted">{t(lang, "shopsLike").replace("{shop}", () => item.similar_to ?? "")}</div>
            ) : null}
          </div>
          <button className="btn secondary" type="button" disabled={busy} onClick={() => void use(item)}>
            {t(lang, "shopsUse").replace("{category}", t(lang, item.category))}
          </button>
        </div>
      ))}
    </div>
  );
}
