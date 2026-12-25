"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { api, apiForm, ApiError } from "@/lib/api";
import { grantedOnThisDevice, rememberGrant } from "@/lib/consentGrants";
import type { CaptureStatus, CaptureVoiceMeta, ConsentRequest, Draft, DraftConfirm, DraftList } from "@/lib/contracts";
import { t, type Lang } from "@/lib/copy";
import { formatPaise, toIstIso } from "@/lib/format";
import { parseRupeesToPaise } from "@/lib/amount";
import {
  clampDurationMs,
  formatTimer,
  MAX_VOICE_MS,
  pickRecorderMime,
  voiceErrorKey,
} from "@/lib/voice";
import { beginWrite, finishWrite } from "@/lib/writeKey";

type Phase = "idle" | "consent" | "recording" | "sending" | "drafts";

export function VoicePanel({ lang, onSaved }: { lang: Lang; onSaved?: () => void }) {
  const [phase, setPhase] = useState<Phase>("idle");
  const [elapsed, setElapsed] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const [drafts, setDrafts] = useState<Draft[]>([]);
  const [amountById, setAmountById] = useState<Record<string, string>>({});
  const [merchantById, setMerchantById] = useState<Record<string, string>>({});
  const [editingId, setEditingId] = useState<string | null>(null);
  const recorder = useRef<MediaRecorder | null>(null);
  const chunks = useRef<Blob[]>([]);
  const stream = useRef<MediaStream | null>(null);
  const startedAt = useRef(0);
  const tick = useRef<number | null>(null);
  const stopTimer = useRef<number | null>(null);
  const cancelled = useRef(false);

  useEffect(() => {
    return () => stopTracks();
  }, []);

  function stopTracks() {
    if (tick.current) window.clearInterval(tick.current);
    if (stopTimer.current) window.clearTimeout(stopTimer.current);
    tick.current = null;
    stopTimer.current = null;
    recorder.current = null;
    stream.current?.getTracks().forEach((track) => track.stop());
    stream.current = null;
  }

  async function allowVoice() {
    const body: ConsentRequest = {
      purpose: "sarvam_voice",
      granted: true,
      policy_version: "1",
      language: lang,
    };
    const key = beginWrite("consents:sarvam_voice", body);
    try {
      await api("/consents", { method: "POST", body, lang, idempotent: true, idempotencyKey: key });
      finishWrite("consents:sarvam_voice");
      rememberGrant("sarvam_voice");
      setPhase("idle");
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : t(lang, "voiceUnavailable"));
    }
  }

  async function start() {
    setError(null);
    setDrafts([]);
    if (!grantedOnThisDevice().includes("sarvam_voice")) {
      setPhase("consent");
      return;
    }
    if (!navigator.onLine) {
      setError(t(lang, "voiceOffline"));
      return;
    }
    if (!navigator.mediaDevices?.getUserMedia) {
      setError(t(lang, "voiceNoMic"));
      return;
    }
    try {
      const media = await navigator.mediaDevices.getUserMedia({ audio: true });
      stream.current = media;
      const mime = pickRecorderMime((type) => MediaRecorder.isTypeSupported(type));
      if (!mime) {
        stopTracks();
        setError(t(lang, "voiceUnavailable"));
        return;
      }
      const next = new MediaRecorder(media, { mimeType: mime });
      chunks.current = [];
      cancelled.current = false;
      next.ondataavailable = (event) => {
        if (event.data.size > 0) chunks.current.push(event.data);
      };
      next.onstop = () => {
        void finishRecording(mime);
      };
      recorder.current = next;
      startedAt.current = Date.now();
      setElapsed(0);
      setPhase("recording");
      next.start();
      tick.current = window.setInterval(() => {
        setElapsed(clampDurationMs(Date.now() - startedAt.current));
      }, 200);
      stopTimer.current = window.setTimeout(() => stop(false), MAX_VOICE_MS);
    } catch (err) {
      stopTracks();
      const name = err instanceof DOMException ? err.name : undefined;
      setError(t(lang, voiceErrorKey({ name })));
      setPhase("idle");
    }
  }

  function stop(cancel: boolean) {
    cancelled.current = cancel;
    if (tick.current) window.clearInterval(tick.current);
    if (stopTimer.current) window.clearTimeout(stopTimer.current);
    tick.current = null;
    stopTimer.current = null;
    if (recorder.current && recorder.current.state !== "inactive") recorder.current.stop();
    else stopTracks();
    if (cancel) {
      stopTracks();
      setPhase("idle");
      setElapsed(0);
    }
  }

  async function finishRecording(mime: string) {
    const duration = clampDurationMs(Date.now() - startedAt.current);
    const blob = new Blob(chunks.current, { type: mime });
    stopTracks();
    if (cancelled.current) return;
    if (blob.size < 800 || duration < 400) {
      setError(t(lang, "voiceSilence"));
      setPhase("idle");
      return;
    }
    if (!navigator.onLine) {
      setError(t(lang, "voiceOffline"));
      setPhase("idle");
      return;
    }
    setPhase("sending");
    const meta: CaptureVoiceMeta = {
      duration_ms: duration,
      language_hint: lang,
      intent_hint: "expense",
      recorded_at: toIstIso(),
    };
    const form = new FormData();
    const ext = mime.includes("mp4") || mime.includes("aac") ? "mp4" : "webm";
    form.append("file", blob, `spend.${ext}`);
    form.append("meta", JSON.stringify(meta));
    const key = beginWrite("captures/voice", { duration, size: blob.size, recorded_at: meta.recorded_at });
    try {
      const status = await apiForm<CaptureStatus>("/captures/voice", {
        form,
        lang,
        idempotencyKey: key,
      });
      finishWrite("captures/voice");
      const found = status.results.map((item) => item.draft).filter((item): item is Draft => Boolean(item));
      if (found.length === 0) {
        setError(t(lang, "voiceSilence"));
        setPhase("idle");
        return;
      }
      setDrafts(found);
      setPhase("drafts");
    } catch (err) {
      const status = err instanceof ApiError ? err.status : 0;
      const code = err instanceof Error ? err.message : "";
      setError(t(lang, voiceErrorKey({ status, code, offline: !navigator.onLine })));
      setPhase(status === 403 ? "consent" : "idle");
    }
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
      setDrafts((prev) => {
        const next = prev.filter((item) => item.id !== draft.id);
        if (next.length === 0) setPhase("idle");
        return next;
      });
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
      setDrafts((prev) => {
        const next = prev.filter((item) => item.id !== draft.id);
        if (next.length === 0) setPhase("idle");
        return next;
      });
      setEditingId(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : t(lang, "errorTitle"));
    }
  }

  async function reloadDrafts() {
    const list = await api<DraftList>("/drafts", { lang });
    setDrafts(list.items);
  }

  return (
    <section className="voice-panel" data-voice-panel="1">
      <strong>{t(lang, "voiceTitle")}</strong>
      <p className="muted">{t(lang, "voiceHint")}</p>
      {phase === "consent" ? (
        <div className="sheet">
          <p>{t(lang, "voiceConsent")}</p>
          <button className="btn" type="button" onClick={() => void allowVoice()}>
            {t(lang, "voiceAllow")}
          </button>
        </div>
      ) : null}
      {phase === "recording" ? (
        <p className="voice-timer" aria-live="polite">
          {t(lang, "voiceRecording")} {formatTimer(elapsed)} / 0:30
        </p>
      ) : null}
      {phase === "sending" ? <p className="muted">{t(lang, "voiceSending")}</p> : null}
      <div className="voice-actions">
        {phase === "recording" ? (
          <>
            <button className="mic on" type="button" onClick={() => stop(false)} aria-label={t(lang, "voiceStop")}>
              <MicIcon />
            </button>
            <button className="btn secondary" type="button" onClick={() => stop(true)}>
              {t(lang, "voiceCancel")}
            </button>
          </>
        ) : (
          <button
            className="mic"
            type="button"
            onClick={() => void start()}
            disabled={phase === "sending"}
            aria-label={t(lang, "voiceStart")}
          >
            <MicIcon />
          </button>
        )}
      </div>
      <Link href="/add/" className="btn secondary voice-manual">
        {t(lang, "voiceManual")}
      </Link>
      {error ? <p className="warn">{error}</p> : null}
      {phase === "drafts" ? (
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
              <button className="btn" type="button" onClick={() => void confirm(draft)}>
                {t(lang, "confirm")}
              </button>
              <button className="quiet" type="button" onClick={() => setEditingId(draft.id)}>
                {t(lang, "voiceEdit")}
              </button>
              <button className="quiet" type="button" onClick={() => void reject(draft)}>
                {t(lang, "reject")}
              </button>
            </div>
          ))}
          {drafts.length === 0 ? (
            <button className="btn secondary" type="button" onClick={() => void reloadDrafts()}>
              {t(lang, "review")}
            </button>
          ) : null}
        </div>
      ) : null}
    </section>
  );
}

function MicIcon() {
  return (
    <svg viewBox="0 0 24 24" aria-hidden="true">
      <rect x="9" y="3" width="6" height="11" rx="3" />
      <path d="M6 11a6 6 0 0 0 12 0M12 17v4M9 21h6" />
    </svg>
  );
}
