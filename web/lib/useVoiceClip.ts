"use client";

import { useEffect, useRef, useState } from "react";
import { api, ApiError } from "@/lib/api";
import { clearPendingOff, pendingOff } from "@/lib/captureOff";
import { rememberGrant, rememberVoiceGrant, voiceGrantedFor } from "@/lib/consentGrants";
import type { ConsentRequest } from "@/lib/contracts";
import { t, type Lang } from "@/lib/copy";
import { getAccountId, getDemoVoiceKey, getToken, isDemo } from "@/lib/session";
import { clampDurationMs, MAX_VOICE_MS, pickRecorderMime, voiceErrorKey } from "@/lib/voice";
import { stopMediaTracks, voiceMicAllowed, voiceSendAllowed, voiceSessionId } from "@/lib/voiceSession";
import { beginWrite, finishWrite } from "@/lib/writeKey";

export type ClipPhase = "idle" | "consent" | "recording" | "sending";

export type Clip = {
  blob: Blob;
  fileType: "mp4" | "webm";
  duration: number;
  token: string | null;
  /** False once the person cancelled, left the page or changed account. Check it after every wait. */
  allowed: () => boolean;
};

/**
 * One microphone clip of at most 29 seconds, with consent asked first. Every voice screen uses it.
 * `send` uploads the clip and returns the text key of a problem, or null. `text` picks the words.
 */
export function useVoiceClip({
  lang,
  send,
  onReset,
  text = (key) => t(lang, key),
  purpose = "sarvam_voice",
  maxMs = MAX_VOICE_MS,
}: {
  lang: Lang;
  send: (clip: Clip) => Promise<string | null>;
  /** "start": a new recording begins. "session": another account opened, so forget everything. */
  onReset: (why: "start" | "session") => void;
  text?: (key: string) => string;
  purpose?: ConsentRequest["purpose"];
  maxMs?: number;
}) {
  const [phase, setPhase] = useState<ClipPhase>("idle");
  const [elapsed, setElapsed] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const onResetRef = useRef(onReset);
  onResetRef.current = onReset;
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
      onResetRef.current("session");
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
      active.onerror = null;
      if (active.state !== "inactive") active.stop();
    }
    stopTracks();
  }

  async function allowVoice() {
    const token = getToken();
    const sessionId = currentSessionId();
    const body: ConsentRequest = {
      purpose,
      granted: true,
      policy_version: "1",
      language: lang,
    };
    const key = beginWrite(`consents:${purpose}`, body);
    try {
      await api("/consents", { method: "POST", body, lang, idempotent: true, idempotencyKey: key, token });
      if (!live.current || getToken() !== token) return;
      finishWrite(`consents:${purpose}`);
      rememberGrant(purpose);
      rememberVoiceGrant(sessionId, purpose);
      clearPendingOff(purpose, getAccountId());
      setPhase("idle");
      setError(null);
    } catch (err) {
      if (!live.current || getToken() !== token) return;
      setError(err instanceof Error ? err.message : text("voiceUnavailable"));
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
    onResetRef.current("start");
    if (
      !voiceMicAllowed({
        granted: voiceGrantedFor(currentSessionId(), purpose),
        pendingOff: pendingOff(getAccountId()).includes(purpose),
      })
    ) {
      starting.current = false;
      setPhase("consent");
      return;
    }
    if (!navigator.onLine) {
      starting.current = false;
      setError(text("voiceOffline"));
      return;
    }
    if (!navigator.mediaDevices?.getUserMedia) {
      starting.current = false;
      setError(text("voiceNoMic"));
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
        setError(text("voiceUnavailable"));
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
      // A broken recording is dropped, never sent. The browser may still deliver data and a stop after this.
      next.onerror = () => {
        abortCapture();
        setError(text("voiceFailed"));
        setElapsed(0);
        setPhase("idle");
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
      stopTimer.current = window.setTimeout(() => stop(false), maxMs);
    } catch (err) {
      stopTracks();
      starting.current = false;
      if (!live.current || mySeq !== seq.current) return;
      const name = err instanceof DOMException ? err.name : undefined;
      setError(text(voiceErrorKey({ name })));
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

  async function finishRecording(mime: string, mySeq: number) {
    const duration = clampDurationMs(Date.now() - startedAt.current);
    const blob = new Blob(chunks.current, { type: mime });
    const token = originToken.current;
    stopTracks();
    if (!sendAllowed(mySeq)) return;
    if (blob.size < 800 || duration < 400) {
      setError(text("voiceSilence"));
      setPhase("idle");
      return;
    }
    if (!navigator.onLine) {
      setError(text("voiceOffline"));
      setPhase("idle");
      return;
    }
    setPhase("sending");
    const allowed = () => sendAllowed(mySeq);
    const fileType = mime.includes("mp4") || mime.includes("aac") ? "mp4" : "webm";
    try {
      const problem = await send({ blob, fileType, duration, token, allowed });
      if (!allowed()) return;
      if (problem) setError(text(problem));
      setPhase("idle");
    } catch (err) {
      if (!allowed()) return;
      const status = err instanceof ApiError ? err.status : 0;
      const code = err instanceof Error ? err.message : "";
      setError(text(voiceErrorKey({ status, code, offline: !navigator.onLine })));
      setPhase(status === 403 ? "consent" : "idle");
    }
  }

  /** The server no longer has the consent, so show the question again. */
  const askAgain = () => setPhase("consent");

  return { phase, elapsed, error, setError, start, stop, allowVoice, askAgain };
}
