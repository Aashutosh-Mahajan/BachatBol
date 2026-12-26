"use client";

import Link from "next/link";
import { useState } from "react";
import { VoiceControls } from "@/components/VoiceControls";
import { api, apiForm } from "@/lib/api";
import { captureVoiceOutcome } from "@/lib/voiceSession";
import type { CaptureStatus, CaptureVoiceMeta, Draft, DraftConfirm } from "@/lib/contracts";
import { t, type Lang } from "@/lib/copy";
import { formatPaise, toIstIso } from "@/lib/format";
import { parseRupeesToPaise } from "@/lib/amount";
import { useVoiceClip, type Clip } from "@/lib/useVoiceClip";
import { beginWrite, finishWrite } from "@/lib/writeKey";

export function VoicePanel({ lang, onSaved }: { lang: Lang; onSaved?: () => void }) {
  const [drafts, setDrafts] = useState<Draft[]>([]);
  const [amountById, setAmountById] = useState<Record<string, string>>({});
  const [merchantById, setMerchantById] = useState<Record<string, string>>({});
  const [editingId, setEditingId] = useState<string | null>(null);
  const { phase, elapsed, error, setError, start, stop, allowVoice } = useVoiceClip({
    lang,
    send,
    onReset: () => {
      setDrafts([]);
      setAmountById({});
      setMerchantById({});
      setEditingId(null);
    },
  });

  async function readCapture(status: CaptureStatus, { token, allowed }: Clip) {
    let current = status;
    for (let attempt = 0; attempt < 20 && current.state === "processing"; attempt += 1) {
      await new Promise((resolve) => window.setTimeout(resolve, 400));
      if (!allowed()) return null;
      current = await api<CaptureStatus>(`/captures/${current.capture_id}`, { lang, token });
    }
    return current;
  }

  async function send(clip: Clip): Promise<string | null> {
    const { blob, duration, token, allowed } = clip;
    const meta: CaptureVoiceMeta = {
      duration_ms: duration,
      language_hint: lang,
      intent_hint: "expense",
      recorded_at: toIstIso(),
    };
    const form = new FormData();
    form.append("file", blob, `spend.${clip.fileType}`);
    form.append("meta", JSON.stringify(meta));
    const key = beginWrite("captures/voice", { duration, size: blob.size, recorded_at: meta.recorded_at });
    let status = await apiForm<CaptureStatus>("/captures/voice", { form, lang, idempotencyKey: key, token });
    if (!allowed()) return null;
    status = (await readCapture(status, clip)) ?? status;
    if (!allowed()) return null;
    finishWrite("captures/voice");
    const outcome = captureVoiceOutcome(status);
    if (outcome === "failed") return "voiceFailed";
    if (outcome === "processing") return "voiceUnavailable";
    // The clip was read, but no spend with an amount was found in it.
    if (outcome === "silence") return "voiceNoAmount";
    setDrafts(status.results.map((item) => item.draft).filter((item): item is Draft => Boolean(item)));
    return null;
  }

  async function confirm(draft: Draft) {
    const typed = amountById[draft.id];
    const amount_paise = typed ? parseRupeesToPaise(typed) : draft.proposed.amount_paise;
    if (amount_paise == null) {
      setError(t(lang, "voiceNeedAmount"));
      return;
    }
    const merchant = merchantById[draft.id] ?? draft.proposed.merchant;
    const body: DraftConfirm = {
      merge_into: null,
      final: {
        txn_type: draft.proposed.txn_type,
        direction: draft.proposed.direction,
        amount_paise,
        merchant,
        category: draft.proposed.category,
        essential: draft.proposed.essential,
        account_last4: draft.proposed.account_last4,
        event_time: draft.proposed.event_time ?? toIstIso(),
      },
    };
    const scope = `confirm:${draft.id}:new`;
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
      setDrafts((prev) => prev.filter((item) => item.id !== draft.id));
      setEditingId(null);
      onSaved?.();
    } catch (err) {
      setError(err instanceof Error ? err.message : t(lang, "errorTitle"));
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
      setDrafts((prev) => prev.filter((item) => item.id !== draft.id));
      setEditingId(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : t(lang, "errorTitle"));
    }
  }

  return (
    <section className="tile pale voice-panel" data-voice-panel="1">
      <strong>{t(lang, "voiceTitle")}</strong>
      <p className="muted">{t(lang, "voiceHint")}</p>
      <VoiceControls
        lang={lang}
        phase={phase}
        elapsed={elapsed}
        consent={t(lang, "voiceConsent")}
        sending={t(lang, "voiceSending")}
        onAllow={allowVoice}
        onStart={start}
        onStop={stop}
      />
      <Link href="/add/" className="btn secondary voice-manual">
        {t(lang, "voiceManual")}
      </Link>
      {error ? <p className="warn">{error}</p> : null}
      {drafts.length > 0 ? (
        <div>
          <p>{t(lang, "voiceDrafts")}</p>
          {drafts.map((draft) => (
            <div className="review-tx" key={draft.id}>
              {editingId === draft.id || draft.proposed.amount_paise == null ? (
                <>
                  <input
                    placeholder={t(lang, "merchant")}
                    value={merchantById[draft.id] ?? draft.proposed.merchant ?? ""}
                    onChange={(e) => setMerchantById((prev) => ({ ...prev, [draft.id]: e.target.value }))}
                  />
                  <input
                    inputMode="decimal"
                    placeholder={t(lang, "amount")}
                    value={amountById[draft.id] ?? (draft.proposed.amount_paise != null ? String(draft.proposed.amount_paise / 100) : "")}
                    onChange={(e) => setAmountById((prev) => ({ ...prev, [draft.id]: e.target.value }))}
                  />
                </>
              ) : (
                <>
                  <strong>{draft.proposed.merchant ?? "—"}</strong>
                  <div className="amt">{formatPaise(draft.proposed.amount_paise, lang)}</div>
                </>
              )}
              <div className="muted">
                {t(lang, draft.proposed.direction === "credit" ? "voiceMoneyIn" : "voiceMoneyOut")}
                {draft.reason === "low_confidence" ? ` · ${t(lang, "voiceNotSure")}` : ""}
              </div>
              <button className="btn" type="button" onClick={() => void confirm(draft)}>
                {t(lang, "confirm")}
              </button>
              <button className="quiet" type="button" onClick={() => setEditingId(draft.id)}>
                {t(lang, "voiceEdit")}
              </button>
              <button className="btn secondary" type="button" onClick={() => void reject(draft)}>
                {t(lang, "reject")}
              </button>
            </div>
          ))}
        </div>
      ) : null}
    </section>
  );
}
