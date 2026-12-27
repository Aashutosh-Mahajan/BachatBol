"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { api, ApiError, apiForm } from "@/lib/api";
import { assist, type AssistKey } from "@/lib/assist";
import { rememberGrant } from "@/lib/consentGrants";
import type { CaptureImageMeta, CaptureStatus, ConsentRequest } from "@/lib/contracts";
import type { Lang } from "@/lib/copy";
import { MAX_FILE_BYTES, scanErrorKey, scanKind, scanOutcome, type ScanKind } from "@/lib/scan";
import { getToken } from "@/lib/session";
import { beginWrite, finishWrite } from "@/lib/writeKey";

type Chosen = { file: Blob; kind: ScanKind; name: string; photo: CaptureImageMeta["kind"] };

/** Redraws a photo as a smaller JPG. This also drops the place and phone details that cameras store in it. */
async function cleanPhoto(file: File): Promise<Blob | null> {
  const picture = await createImageBitmap(file, { imageOrientation: "from-image" }).catch(() => null);
  if (!picture) return null;
  const scale = Math.min(1, 2400 / Math.max(picture.width, picture.height));
  const canvas = document.createElement("canvas");
  canvas.width = Math.round(picture.width * scale);
  canvas.height = Math.round(picture.height * scale);
  const pen = canvas.getContext("2d");
  if (!pen) return null;
  pen.fillStyle = "#fff";
  pen.fillRect(0, 0, canvas.width, canvas.height);
  pen.drawImage(picture, 0, 0, canvas.width, canvas.height);
  picture.close();
  return new Promise((resolve) => canvas.toBlob(resolve, "image/jpeg", 0.9));
}

/** Reads a receipt or statement into drafts. Nothing is saved before the person checks it in Review. */
export function ReceiptPanel({ lang }: { lang: Lang }) {
  const [chosen, setChosen] = useState<Chosen | null>(null);
  const [needConsent, setNeedConsent] = useState(false);
  const [busy, setBusy] = useState(false);
  const [found, setFound] = useState(0);
  const [leftOut, setLeftOut] = useState<number | null>(null);
  const [photo, setPhoto] = useState<CaptureImageMeta["kind"]>("receipt");
  const [note, setNote] = useState<AssistKey | null>(null);
  const [pages, setPages] = useState(0);
  const run = useRef(0);

  useEffect(() => {
    const reset = () => {
      run.current += 1;
      setChosen(null);
      setNeedConsent(false);
      setBusy(false);
      setFound(0);
      setNote(null);
    };
    window.addEventListener("bachatbol:session", reset);
    return () => {
      run.current += 1;
      window.removeEventListener("bachatbol:session", reset);
    };
  }, []);

  async function pick(file: File | undefined) {
    if (!file) return;
    const mine = ++run.current;
    setChosen(null);
    setNeedConsent(false);
    setFound(0);
    setNote(null);
    const kind = scanKind(file);
    if (!kind) return setNote("scanType");
    const ready = kind === "image" ? await cleanPhoto(file) : file;
    if (mine !== run.current) return;
    if (!ready) return setNote("scanType");
    if (ready.size > MAX_FILE_BYTES) return setNote("scanTooLarge");
    const next = { file: ready, kind, name: file.name, photo };
    setChosen(next);
    await send(next);
  }

  async function send(next: Chosen) {
    const mine = run.current;
    const form = new FormData();
    form.append("file", next.file, next.kind === "image" ? "receipt.jpg" : "statement.pdf");
    if (next.kind === "image") {
      const meta: CaptureImageMeta = { kind: next.photo, taken_at: null };
      form.append("meta", JSON.stringify(meta));
    }
    const path = `/captures/${next.kind}`;
    setBusy(true);
    setNote(null);
    try {
      const key = beginWrite(path, { name: next.name, size: next.file.size, photo: next.photo });
      const status = await apiForm<CaptureStatus>(path, { form, lang, idempotencyKey: key });
      finishWrite(path);
      if (mine !== run.current) return;
      const outcome = scanOutcome(status);
      setFound(outcome.found);
      setLeftOut(next.kind === "image" ? null : (status.statement?.unclear ?? null));
      setNote(outcome.message);
      setChosen(null);
    } catch (err) {
      finishWrite(path);
      if (mine !== run.current) return;
      const failure: Parameters<typeof scanErrorKey>[0] = err instanceof ApiError ? err : { offline: !navigator.onLine };
      if (failure.status === 403) setNeedConsent(true);
      else {
        setPages(failure.maxPages ?? 0);
        setNote(scanErrorKey(failure));
      }
    } finally {
      if (mine === run.current) setBusy(false);
    }
  }

  async function allow() {
    if (!chosen) return;
    const mine = run.current;
    const token = getToken();
    const purpose: ConsentRequest["purpose"] = chosen.kind === "image" ? "sarvam_image" : "sarvam_statement";
    const body: ConsentRequest = { purpose, granted: true, policy_version: "1", language: lang };
    try {
      await api("/consents", { method: "POST", body, lang, idempotent: true, idempotencyKey: beginWrite(`consents:${purpose}`, body), token });
      finishWrite(`consents:${purpose}`);
      if (mine !== run.current) return;
      rememberGrant(purpose);
      setNeedConsent(false);
      await send(chosen);
    } catch {
      if (mine === run.current) setNote("scanUnavailable");
    }
  }

  return (
    <section className="tile" data-receipt-panel="1">
      <h2 className="label">{assist(lang, "scanTitle")}</h2>
      <p className="muted">{assist(lang, "scanHint")}</p>
      {needConsent && chosen ? (
        <div className="ask-consent">
          <p>{assist(lang, chosen.kind === "image" ? "scanConsentImage" : "scanConsentStatement")}</p>
          <button className="btn" type="button" onClick={() => void allow()}>
            {assist(lang, "scanAllow")}
          </button>
          <button
            className="quiet"
            type="button"
            onClick={() => {
              setNeedConsent(false);
              setChosen(null);
            }}
          >
            {assist(lang, "scanCancel")}
          </button>
        </div>
      ) : (
        <>
        <fieldset className="pick-kind" disabled={busy}>
          <legend>{assist(lang, "scanKind")}</legend>
          {(["receipt", "screenshot"] as const).map((kind) => (
            <label className="check" key={kind}>
              <input type="radio" name="photo-kind" checked={photo === kind} onChange={() => setPhoto(kind)} />
              {assist(lang, kind === "receipt" ? "scanKindReceipt" : "scanKindScreenshot")}
            </label>
          ))}
        </fieldset>
        <label className={`btn file-pick${busy ? " off" : ""}`}>
          {assist(lang, busy ? "scanReading" : "scanPick")}
          <input
            type="file"
            accept="image/*,application/pdf"
            disabled={busy}
            onChange={(event) => {
              const file = event.target.files?.[0];
              event.target.value = "";
              void pick(file);
            }}
          />
        </label>
        </>
      )}
      <div aria-live="polite">
        {note ? <p className="warn">{assist(lang, note, { n: pages })}</p> : null}
        {found ? (
          <p className="row">
            <strong>{assist(lang, "scanFound", { n: found })}</strong>
            <Link href="/review/" className="btn">
              {assist(lang, "scanReview")}
            </Link>
          </p>
        ) : null}
        {leftOut ? <p className="warn">{assist(lang, "scanLeftOut", { n: leftOut })}</p> : null}
      </div>
    </section>
  );
}
