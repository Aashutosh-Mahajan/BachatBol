"use client";

import { FormEvent, useEffect, useRef, useState } from "react";
import { Arrow } from "@/components/Arrow";
import { CallPanel } from "@/components/CallPanel";
import { CoachPanel } from "@/components/CoachPanel";
import { FitText } from "@/components/FitText";
import { Shell, useLang } from "@/components/Shell";
import { api } from "@/lib/api";
import { formatWaitDate } from "@/lib/calendar";
import { fill, missingLabel, t } from "@/lib/copy";
import type { AffordabilityRequest, AffordabilityResponse, SpeechResponse } from "@/lib/contracts";
import { parseRupeesToPaise } from "@/lib/amount";
import { formatPaise } from "@/lib/format";
import { rememberGrant } from "@/lib/consentGrants";
import { isDemo } from "@/lib/session";
import { capitalizeSentences } from "@/lib/sentenceCase";
import { beginWrite, finishWrite } from "@/lib/writeKey";

// Off until the server answers POST /agents/ask.
const COACH = process.env.NEXT_PUBLIC_COACH === "1";
const CALL = process.env.NEXT_PUBLIC_CALL_COACH === "1";

const SAMPLES = [
  { item: "headphones", rupees: "2000", essential: false },
  { item: "phone", rupees: "18000", essential: false },
  { item: "phone", rupees: "25000", essential: false },
  { item: "laptop", rupees: "20000", essential: false },
  { item: "scooter", rupees: "90000", essential: false },
  { item: "groceries", rupees: "250", essential: true },
  { item: "groceries", rupees: "300", essential: true },
];

export default function BuyPage() {
  return (
    <Shell>
      <Buy />
    </Shell>
  );
}


function Buy() {
  const lang = useLang();
  const [item, setItem] = useState("headphones");
  const [price, setPrice] = useState("2000");
  const [essential, setEssential] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<AffordabilityResponse | null>(null);
  const [speechNote, setSpeechNote] = useState<string | null>(null);
  const [needConsent, setNeedConsent] = useState(false);
  const verdictRef = useRef<HTMLElement | null>(null);
  const lastAsk = useRef<AffordabilityRequest | null>(null);
  const askSeq = useRef(0);
  const [demo, setDemo] = useState(false);

  useEffect(() => {
    if (!result) return;
    verdictRef.current?.scrollIntoView({ behavior: "smooth", block: "center" });
  }, [result]);

  useEffect(() => {
    const sync = () => setDemo(isDemo());
    sync();
    window.addEventListener("bachatbol:session", sync);
    return () => window.removeEventListener("bachatbol:session", sync);
  }, []);

  function cancelAsk() {
    askSeq.current += 1;
    setBusy(false);
    setResult(null);
    setError(null);
  }

  useEffect(() => {
    cancelAsk();
    setSpeechNote(null);
    setNeedConsent(false);
    if (!lastAsk.current) {
      setResult(null);
      return;
    }
    void ask(undefined, { ...lastAsk.current, language: lang });
    // Re-ask in the new language so Speak does not send a mismatched verdict.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [lang]);

  async function ask(event?: FormEvent, preset?: AffordabilityRequest) {
    event?.preventDefault();
    const price_paise = preset?.price_paise ?? parseRupeesToPaise(price);
    const askedItem = preset?.item ?? item.trim();
    const askedEssential = preset?.essential ?? essential;
    if (!askedItem || price_paise == null) {
      setError(t(lang, "buyNeedItemPrice"));
      return;
    }
    setBusy(true);
    setError(null);
    setResult(null);
    setSpeechNote(null);
    const body: AffordabilityRequest = {
      item: askedItem,
      price_paise,
      essential: askedEssential,
      language: lang,
    };
    lastAsk.current = body;
    const seq = ++askSeq.current;
    try {
      const key = beginWrite("affordability", body);
      const response = await api<AffordabilityResponse>("/affordability", {
        method: "POST",
        body,
        lang,
        idempotent: true,
        idempotencyKey: key,
      });
      finishWrite("affordability");
      if (seq !== askSeq.current) return;
      setResult(response);
    } catch (err) {
      if (seq !== askSeq.current) return;
      const message = err instanceof Error ? err.message : "error";
      setError(
        message === "SAMPLE_PRICE" ? t(lang, "buySamplePrices") : message,
      );
    } finally {
      if (seq === askSeq.current) setBusy(false);
    }
  }

  async function speak() {
    if (!result) return;
    const speechBody = { verdict_id: result.verdict_id, language: lang };
    const speech = await api<SpeechResponse>("/speech", {
      method: "POST",
      body: speechBody,
      lang,
      idempotent: true,
      idempotencyKey: beginWrite("speech", speechBody),
    });
    finishWrite("speech");
    if (speech.audio_error === "CONSENT_REQUIRED") {
      setNeedConsent(true);
      setSpeechNote(t(lang, "consentSpeech"));
      return;
    }
    setNeedConsent(false);
    if (speech.audio_error || !speech.audio_url) {
      setSpeechNote(t(lang, "voiceDown"));
    } else {
      const audio = new Audio(speech.audio_url);
      await audio.play();
    }
  }

  async function allowSpeech() {
    const consentBody = {
      purpose: "sarvam_text",
      granted: true,
      policy_version: "1",
      language: lang,
    };
    await api("/consents", {
      method: "POST",
      body: consentBody,
      lang,
      idempotent: true,
      idempotencyKey: beginWrite("consents", consentBody),
    });
    finishWrite("consents");
    rememberGrant("sarvam_text");
    setNeedConsent(false);
    await speak();
  }

  return (
    <div className="page two">
      <form className="tile" onSubmit={(e) => void ask(e)}>
        <label htmlFor="item">{t(lang, "item")}</label>
        <input
          id="item"
          value={item}
          onChange={(e) => {
            finishWrite("affordability");
            lastAsk.current = null;
            cancelAsk();
            setItem(e.target.value);
          }}
        />
        <label htmlFor="price">{t(lang, "price")}</label>
        <input
          id="price"
          inputMode="decimal"
          value={price}
          onChange={(e) => {
            finishWrite("affordability");
            lastAsk.current = null;
            cancelAsk();
            setPrice(e.target.value);
          }}
        />
        <label className="check">
          <input
            type="checkbox"
            checked={essential}
            onChange={(e) => {
              finishWrite("affordability");
              lastAsk.current = null;
              cancelAsk();
              setEssential(e.target.checked);
            }}
          />
          {t(lang, "essential")}
        </label>
        {demo ? (
          <>
            <p className="muted">{t(lang, "sampleHint")}</p>
            <div className="samples">
              {SAMPLES.map((sample) => (
                <button
                  key={sample.item + sample.rupees}
                  type="button"
                  onClick={() => {
                    finishWrite("affordability");
                    lastAsk.current = null;
                    cancelAsk();
                    setItem(sample.item);
                    setPrice(sample.rupees);
                    setEssential(sample.essential);
                  }}
                >
                  {capitalizeSentences(t(lang, `item_${sample.item}`))} ₹{Number(sample.rupees).toLocaleString("en-IN")}
                </button>
              ))}
            </div>
          </>
        ) : null}
        <div style={{ marginTop: 16 }}>
          <button className="btn" type="submit" disabled={busy}>
            {busy ? t(lang, "checking") : t(lang, "askBuy")}
          </button>
        </div>
        {error ? <p className="warn">{error}</p> : null}
      </form>

      <div>
      {!result ? (
        <section className="tile hint" role="status">
          <p>{busy ? t(lang, "checking") : t(lang, "buyHint")}</p>
        </section>
      ) : null}

      {result ? (
        <section className={`tile verdict-tile ${result.verdict}`} ref={verdictRef} aria-live="polite">
            <FitText
              className="verdict"
              text={t(lang, `verdict_${result.verdict}`)}
              max={120}
            />
            {result.verdict === "WAIT" && result.wait_until ? (
              <div className="date">
                <svg viewBox="0 0 24 24" aria-hidden="true">
                  <path d="M12 4v13m-5-5 5 5 5-5M5 21h14" />
                </svg>
                <span>{formatWaitDate(result.wait_until, lang)}</span>
              </div>
            ) : null}
            {result.verdict === "BUY" && result.safe_today_paise != null && result.safe_today_after_paise != null ? (
              <div className="amounts">
                <span>{formatPaise(result.safe_today_paise, lang)}</span>
                <Arrow
                  label={fill(lang, "amountTo", {
                    from: formatPaise(result.safe_today_paise, lang),
                    to: formatPaise(result.safe_today_after_paise, lang),
                  })}
                />
                <span>{formatPaise(result.safe_today_after_paise, lang)}</span>
              </div>
            ) : null}
            <div className="why">
              <p>{capitalizeSentences(result.reply_text)}</p>
              {result.verdict === "ASK" ? (
                <p className="muted">{result.missing.map((key) => missingLabel(lang, key)).join(", ")}</p>
              ) : null}
              {result.verdict !== "BUY" && result.safe_today_paise != null && result.safe_today_after_paise != null ? (
                <p className="muted amounts" style={{ padding: 0 }}>
                  <span>{formatPaise(result.safe_today_paise, lang)}</span>
                  <Arrow
                    label={fill(lang, "amountTo", {
                      from: formatPaise(result.safe_today_paise, lang),
                      to: formatPaise(result.safe_today_after_paise, lang),
                    })}
                  />
                  <span>{formatPaise(result.safe_today_after_paise, lang)}</span>
                </p>
              ) : null}
              {result.lines.length > 0 ? (
                <ul className="lines">
                  {result.lines.map((line) => (
                    <li key={line.key}>
                      <span>{t(lang, `line_${line.key}`)}</span>
                      <span>{formatPaise(line.amount_paise, lang)}</span>
                    </li>
                  ))}
                </ul>
              ) : null}
              <button className="speak" type="button" onClick={() => void speak()}>
                <svg viewBox="0 0 24 24" aria-hidden="true">
                  <path d="M4 10v4h4l5 4V6L8 10zM16.5 9a4 4 0 0 1 0 6M19 6.5a8 8 0 0 1 0 11" />
                </svg>
                {t(lang, "speak")}
              </button>
              {speechNote ? <p className="muted">{speechNote}</p> : null}
              {needConsent ? (
                <button className="btn" type="button" onClick={() => void allowSpeech()}>
                  {t(lang, "allowSpeech")}
                </button>
              ) : null}
            </div>
        </section>
      ) : null}

      {COACH ? <CoachPanel lang={lang} /> : null}
      {CALL ? <CallPanel lang={lang} /> : null}
      </div>
    </div>
  );
}
