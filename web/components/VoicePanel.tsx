"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { api, apiForm, ApiError } from "@/lib/api";
import { clearPendingOff, pendingOff } from "@/lib/captureOff";
import { rememberGrant, rememberVoiceGrant, voiceGrantedFor } from "@/lib/consentGrants";
import { getAccountId, getDemoVoiceKey, getToken, isDemo } from "@/lib/session";
import { captureVoiceOutcome, stopMediaTracks, voiceMicAllowed, voiceSendAllowed, voiceSessionId } from "@/lib/voiceSession";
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
  const live = useRef(true);
  const seq = useRef(0);
  const starting = useRef(false);
  const originToken = useRef<string | null>(null);

  useEffect(() => {
    live.current = true;
    const onSession = () => {
      abortCapture();
      setPhase("idle");
      setElapsed(0);
      setError(null);
      setDrafts([]);
      setAmountById({});
      setMerchantById({});
      setEditingId(null);
    };
    window.addEventListener("bachatbol:session", onSession);
    return () => {
      live.current = false;
      window.removeEventListener("bachatbol:session", onSession);
      abortCapture();
    };
  }, []);

  function currentSessionId() {
    return voiceSessionId(getToken(), getAccountId(), isDemo(), getDemoVoiceKey());
  }

  function sendAllowed(mySeq: number) {
    return voiceSendAllowed({
      originToken: originToken.current,
      currentToken: getToken(),
      cancelled: cancelled.current,
      live: live.current,
      seq: mySeq,
      currentSeq: seq.current,
    });
  }

  function stopTracks() {
    if (tick.current) window.clearInterval(tick.current);
    if (stopTimer.current) window.clearTimeout(stopTimer.current);
    tick.current = null;
    stopTimer.current = null;
    recorder.current = null;
    stopMediaTracks(stream.current);
    stream.current = null;
  }

  function abortCapture() {
    cancelled.current = true;
    seq.current += 1;
    starting.current = false;
    chunks.current = [];
    const active = recorder.current;
    if (active) {
      active.onstop = null;
      active.ondataavailable = null;
      if (active.state !== "inactive") active.stop();
    }
    stopTracks();
  }

  async function allowVoice() {
    const token = getToken();
    const sessionId = currentSessionId();
    const body: ConsentRequest = {
      purpose: "sarvam_voice",
      granted: true,
      policy_version: "1",
      language: lang,
    };
    const key = beginWrite("consents:sarvam_voice", body);
    try {
      await api("/consents", { method: "POST", body, lang, idempotent: true, idempotencyKey: key, token });
      if (!live.current || getToken() !== token) return;
      finishWrite("consents:sarvam_voice");
      rememberGrant("sarvam_voice");
      rememberVoiceGrant(sessionId);
      clearPendingOff("sarvam_voice", getAccountId());
      setPhase("idle");
      setError(null);
    } catch (err) {
      if (!live.current || getToken() !== token) return;
      setError(err instanceof Error ? err.message : t(lang, "voiceUnavailable"));
    }
  }

  async function start() {
    if (starting.current || recorder.current) return;
    starting.current = true;
    cancelled.current = false;
    const mySeq = ++seq.current;
    const token = getToken();
    originToken.current = token;
    setError(null);
    setDrafts([]);
    if (
      !voiceMicAllowed({
        granted: voiceGrantedFor(currentSessionId()),
        pendingOff: pendingOff(getAccountId()).includes("sarvam_voice"),
      })
    ) {
      starting.current = false;
      setPhase("consent");
      return;
    }
    if (!navigator.onLine) {
      starting.current = false;
      setError(t(lang, "voiceOffline"));
      return;
    }
    if (!navigator.mediaDevices?.getUserMedia) {
      starting.current = false;
      setError(t(lang, "voiceNoMic"));
      return;
    }
    try {
      const media = await navigator.mediaDevices.getUserMedia({ audio: true });
      if (!sendAllowed(mySeq)) {
        stopMediaTracks(media);
        starting.current = false;
        return;
      }
      stream.current = media;
      const mime = pickRecorderMime((type) => MediaRecorder.isTypeSupported(type));
      if (!mime) {
        stopTracks();
        starting.current = false;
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
        void finishRecording(mime, mySeq);
      };
      recorder.current = next;
      startedAt.current = Date.now();
      setElapsed(0);
      setPhase("recording");
      next.start();
      starting.current = false;
      tick.current = window.setInterval(() => {
        setElapsed(clampDurationMs(Date.now() - startedAt.current));
      }, 200);
      stopTimer.current = window.setTimeout(() => stop(false), MAX_VOICE_MS);
    } catch (err) {
      stopTracks();
      starting.current = false;
      if (!live.current || mySeq !== seq.current) return;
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
    if (cancel) {
      chunks.current = [];
      const active = recorder.current;
      if (active) {
        active.onstop = null;
        active.ondataavailable = null;
        if (active.state !== "inactive") active.stop();
      }
      stopTracks();
      setPhase("idle");
      setElapsed(0);
      return;
    }
    if (recorder.current && recorder.current.state !== "inactive") recorder.current.stop();
    else stopTracks();
  }

  async function readCapture(status: CaptureStatus, token: string | null, mySeq: number) {
    let current = status;
    for (let attempt = 0; attempt < 20 && current.state === "processing"; attempt += 1) {
      await new Promise((resolve) => window.setTimeout(resolve, 400));
      if (!sendAllowed(mySeq)) return null;
      current = await api<CaptureStatus>(`/captures/${current.capture_id}`, { lang, token });
    }
    return current;
  }

  async function finishRecording(mime: string, mySeq: number) {
    const duration = clampDurationMs(Date.now() - startedAt.current);
    const blob = new Blob(chunks.current, { type: mime });
    const token = originToken.current;
    stopTracks();
    if (!sendAllowed(mySeq)) return;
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
      if (!sendAllowed(mySeq)) return;
      let status = await apiForm<CaptureStatus>("/captures/voice", {
        form,
        lang,
        idempotencyKey: key,
        token,
      });
      if (!sendAllowed(mySeq)) return;
      status = (await readCapture(status, token, mySeq)) ?? status;
      if (!sendAllowed(mySeq)) return;
      finishWrite("captures/voice");
      const outcome = captureVoiceOutcome(status);
      if (outcome === "processing" || outcome === "failed") {
        setError(t(lang, outcome === "failed" ? "voiceFailed" : "voiceUnavailable"));
        setPhase("idle");
        return;
      }
      if (outcome === "silence") {
        // The clip was read, but no spend with an amount was found in it.
        setError(t(lang, "voiceNoAmount"));
        setPhase("idle");
        return;
      }
      const found = status.results.map((item) => item.draft).filter((item): item is Draft => Boolean(item));
      setDrafts(found);
      setPhase("drafts");
    } catch (err) {
      if (!sendAllowed(mySeq)) return;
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
    <section className="tile pale voice-panel" data-voice-panel="1">
      <strong>{t(lang, "voiceTitle")}</strong>
      <p className="muted">{t(lang, "voiceHint")}</p>
      {phase === "consent" ? (
        <div className="ask-consent">
          <p>{t(lang, "voiceConsent")}</p>
          <button className="btn" type="button" onClick={() => void allowVoice()}>
            {t(lang, "voiceAllow")}
          </button>
        </div>
      ) : null}
      {phase === "recording" ? (
        <p className="voice-timer" aria-live="polite">
          {t(lang, "voiceRecording")} {formatTimer(elapsed)} / {formatTimer(MAX_VOICE_MS)}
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
