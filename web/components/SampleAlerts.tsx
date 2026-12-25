"use client";

import { useEffect, useState } from "react";
import { api, usingMock } from "@/lib/api";
import type { CaptureNotification, CaptureResult } from "@/lib/contracts";
import { t, type Lang } from "@/lib/copy";
import { toIstIso, uuid } from "@/lib/format";
import { needs, resultKey, toNotification, type Outcome, type Sample } from "@/lib/sampleAlerts";
import { samplesAllowed } from "@/lib/sampleGuard";
import { getToken, isDemo } from "@/lib/session";
import data from "@/mocks/SampleAlerts.json";

const SAMPLES = data.samples as unknown as Sample[];
const STORE = "bachatbol.samples";

type Prepared = { key: string; body: CaptureNotification }[];

type Progress = {
  session: string;
  deviceId: string;
  times: Record<string, string>;
  outcomes: Record<string, Outcome[]>;
  /** Saved before sending. A retry resends the same keys and bodies, so a payment is never counted twice. */
  prepared: Record<string, Prepared>;
};

/** Null outside a demo session. Home remounts this card when it reloads, so progress lives in sessionStorage. */
function readProgress(): Progress | null {
  const token = getToken();
  if (!token || !samplesAllowed({ demo: isDemo(), token, mock: usingMock() })) return null;
  const session = token.slice(-8);
  try {
    const saved = JSON.parse(sessionStorage.getItem(STORE) ?? "null") as Progress | null;
    if (saved?.session === session && saved.prepared) return saved;
  } catch {
    // Unreadable progress only means starting the samples again.
  }
  return { session, deviceId: uuid(), times: {}, outcomes: {}, prepared: {} };
}

/** Demo sessions only. The server marks the session as a demo and labels the payments. */
export function SampleAlerts({ lang, onDone }: { lang: Lang; onDone: () => void }) {
  const copy = {
    title: t(lang, "sampleTitle"),
    intro: t(lang, "sampleIntro"),
    send: t(lang, "sampleSend"),
    sending: t(lang, "sampleSending"),
    retry: t(lang, "sampleRetry"),
    first: t(lang, "sampleFirst"),
    failed: t(lang, "sampleFailed"),
    payment: t(lang, "samplePayment"),
    repost: t(lang, "sampleRepost"),
    bank_copy: t(lang, "sampleBankCopy"),
    identical_pair: t(lang, "sampleIdenticalPair"),
    refund: t(lang, "sampleRefund"),
    otp: t(lang, "sampleOtp"),
    scam: t(lang, "sampleScam"),
    created: t(lang, "sampleCreated"),
    created_pair: t(lang, "sampleCreatedPair"),
    created_refund: t(lang, "sampleCreatedRefund"),
    ignored: t(lang, "sampleIgnored"),
    merged: t(lang, "sampleMerged"),
    updated: t(lang, "sampleUpdated"),
    review: t(lang, "sampleReview"),
    other: t(lang, "sampleOther"),
    blocked: t(lang, "sampleBlocked"),
  } as Record<string, string>;
  const [progress, setProgress] = useState<Progress | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [failed, setFailed] = useState<string | null>(null);

  useEffect(() => {
    const sync = () => {
      setFailed(null);
      setProgress(readProgress());
    };
    sync();
    // Fires when another tab signs in, signs out or starts a new demo.
    window.addEventListener("storage", sync);
    window.addEventListener("bachatbol:session", sync);
    return () => {
      window.removeEventListener("storage", sync);
      window.removeEventListener("bachatbol:session", sync);
    };
  }, []);

  if (!progress) return null;

  async function send(sample: Sample, session: string) {
    /** The saved progress, or null once this demo session is no longer the current one. */
    const current = () => {
      const latest = readProgress();
      return latest?.session === session ? latest : null;
    };
    const save = (next: Progress) => {
      sessionStorage.setItem(STORE, JSON.stringify(next));
      setProgress(next);
    };
    setBusy(sample.id);
    setFailed(null);
    try {
      const start = current();
      if (!start) return setProgress(readProgress());
      const now = toIstIso();
      const requests: Prepared =
        start.prepared[sample.id] ??
        sample.uploads.map((upload) => {
          const eventTime = (upload.same_time_as && start.times[upload.same_time_as]) || now;
          return { key: uuid(), body: toNotification(upload, eventTime, now, start.deviceId) };
        });
      save({ ...start, prepared: { ...start.prepared, [sample.id]: requests } });
      const outcomes: Outcome[] = [];
      for (const { key, body } of requests) {
        // Samples must never reach another account, so check right before every upload.
        if (!current() || !samplesAllowed({ demo: isDemo(), token: getToken(), mock: usingMock() })) {
          return setProgress(readProgress());
        }
        const result = await api<CaptureResult>("/captures/notification", {
          method: "POST",
          body,
          lang,
          idempotent: true,
          idempotencyKey: key,
        });
        outcomes.push(result.outcome);
      }
      const latest = current();
      if (!latest) return setProgress(readProgress());
      save({
        ...latest,
        times: requests.length ? { ...latest.times, [sample.id]: requests[0].body.event_time } : latest.times,
        outcomes: { ...latest.outcomes, [sample.id]: requests.length ? outcomes : ["blocked"] },
      });
      if (requests.length) onDone();
    } catch {
      setFailed(sample.id);
    } finally {
      setBusy(null);
    }
  }

  return (
    <section className="tile" aria-labelledby="samples-title">
      <h2 id="samples-title">{copy.title}</h2>
      <p className="muted">{copy.intro}</p>
      {SAMPLES.map((sample) => {
        const outcomes = progress.outcomes[sample.id];
        const first = needs(sample);
        const waiting = first != null && !progress.outcomes[first];
        return (
          <div className="tx" key={sample.id}>
            <div className="grow">
              <strong>{copy[sample.id]}</strong>
              <div className="muted" lang="en" style={{ overflowWrap: "anywhere" }}>
                {sample.raw_text}
              </div>
              <div role="status">
                {outcomes ? <span className="chip">{copy[resultKey(sample, outcomes)]}</span> : null}
                {waiting ? <span className="muted">{copy.first}</span> : null}
                {failed === sample.id ? <span className="warn">{copy.failed}</span> : null}
              </div>
            </div>
            {outcomes ? null : (
              <div>
                <button
                  className="btn secondary"
                  type="button"
                  disabled={busy != null || waiting}
                  aria-label={`${copy.send}: ${copy[sample.id]}`}
                  onClick={() => void send(sample, progress.session)}
                >
                  {busy === sample.id ? copy.sending : failed === sample.id ? copy.retry : copy.send}
                </button>
              </div>
            )}
          </div>
        );
      })}
    </section>
  );
}
