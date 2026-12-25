"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { ForecastChart } from "@/components/ForecastChart";
import { TileState } from "@/components/Tiles";
import { api } from "@/lib/api";
import { dayMonthLong, istYmd, weekdayDate } from "@/lib/calendar";
import { t, type Lang } from "@/lib/copy";
import type { AffordabilityRequest, AffordabilityResponse } from "@/lib/contracts";
import { formatPaise } from "@/lib/format";
import { loadForecast, type DemoItem, type Forecast, type Purchase } from "@/lib/insights";
import { useInsight } from "@/lib/useInsight";
import { beginWrite, finishWrite } from "@/lib/writeKey";

/** The same three questions as the sample questions on Buy or Wait. */
const DEMO: Record<DemoItem, number> = { phone: 2500000, headphones: 200000, scooter: 9000000 };

const capital = (text: string) => text.charAt(0).toUpperCase() + text.slice(1);

function fill(text: string, values: Record<string, string>): string {
  return text.replace(/\{(\w+)\}/g, (_, key: string) => values[key] ?? "");
}

function headline(forecast: Forecast, purchase: Purchase | null, lang: Lang): string {
  const path = forecast.with_purchase;
  if (!purchase || !path || !path.lowest) return forecast.message_text;
  const values = { item: purchase.item, when: t(lang, purchase.when === "today" ? "buyToday" : "buyPayday") };
  if (path.runs_out_on === purchase.buy_on) return fill(t(lang, "headNotEnough"), values);
  if (path.runs_out_on) {
    return fill(t(lang, "headRunsOut"), { ...values, date: weekdayDate(path.runs_out_on, lang) });
  }
  return fill(t(lang, "headLowest"), {
    ...values,
    amount: formatPaise(path.lowest.balance_paise, lang),
    date: dayMonthLong(path.lowest.date, lang),
  });
}

/** BUY, WAIT or SKIP from the server for the chosen sample purchase. */
function useVerdict(purchase: Purchase | null, lang: Lang, version: number) {
  const [verdict, setVerdict] = useState<AffordabilityResponse | null>(null);
  const [later, setLater] = useState<number | null>(null);
  const key = purchase ? `${purchase.sample}:${lang}:${version}` : "";
  useEffect(() => {
    setVerdict(null);
    setLater(null);
    if (!purchase) return;
    let live = true;
    const body: AffordabilityRequest = {
      item: purchase.item,
      price_paise: purchase.price_paise,
      essential: false,
      language: lang,
    };
    void (async () => {
      const answer = await api<AffordabilityResponse>("/affordability", {
        method: "POST",
        body,
        lang,
        idempotent: true,
        idempotencyKey: beginWrite("overview", body),
      });
      finishWrite("overview");
      if (!live) return;
      setVerdict(answer);
      if (answer.verdict !== "WAIT" || !answer.wait_until) return;
      const next = await loadForecast(lang, { ...purchase, when: "payday", buy_on: answer.wait_until });
      const day = next.data.with_purchase?.days.find((item) => item.date === answer.wait_until);
      if (live && day) setLater(day.balance_paise);
    })().catch(() => {
      // The chart still answers the question. The full answer is on Buy or Wait.
    });
    return () => {
      live = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);
  return { verdict, later };
}

export function ForecastTile({
  lang,
  demo,
  version,
  payday,
}: {
  lang: Lang;
  demo: boolean;
  version: number;
  payday: string | null;
}) {
  const [item, setItem] = useState<DemoItem>("phone");
  const [when, setWhen] = useState<"today" | "payday">("today");
  const [today] = useState(() => istYmd());
  const purchase: Purchase | null = demo
    ? {
        sample: item,
        when: payday ? when : "today",
        item: t(lang, `item_${item}`),
        price_paise: DEMO[item],
        buy_on: when === "payday" && payday ? payday : today,
      }
    : null;
  const state = useInsight(
    () => loadForecast(lang, purchase),
    `${lang}:${version}:${demo}:${purchase ? `${item}:${purchase.buy_on}` : ""}`,
  );
  const { verdict, later } = useVerdict(purchase, lang, version);
  const forecast = state.row?.data;

  return (
    <section className="tile forecast" aria-label={t(lang, "chartTitle")}>
      <div className="forecast-top">
        <h2 aria-live="polite">
          {forecast ? headline(forecast, purchase, lang) : state.failed ? t(lang, "chartTitle") : t(lang, "loading")}
        </h2>
        {verdict && verdict.verdict !== "ASK" ? (
          <div className="answer">
            <strong>
              {verdict.verdict === "WAIT" && verdict.wait_until
                ? fill(t(lang, "waitUntil"), { date: dayMonthLong(verdict.wait_until, lang) })
                : t(lang, `verdictLine_${verdict.verdict}`)}
            </strong>
            {later != null ? (
              <span>{fill(t(lang, "leftThen"), { amount: formatPaise(later, lang) })}</span>
            ) : null}
          </div>
        ) : null}
      </div>
      {demo ? (
        <div className="picks">
          {(Object.keys(DEMO) as DemoItem[]).map((key) => (
            <button
              key={key}
              type="button"
              className="pill choice"
              aria-pressed={item === key}
              onClick={() => setItem(key)}
            >
              {capital(t(lang, `item_${key}`))} {formatPaise(DEMO[key], lang)}
            </button>
          ))}
          {payday ? (
            <span className="when">
              {(["today", "payday"] as const).map((key) => (
                <button
                  key={key}
                  type="button"
                  className="pill"
                  aria-pressed={when === key}
                  onClick={() => setWhen(key)}
                >
                  {t(lang, key === "today" ? "pickToday" : "pickPayday")}
                </button>
              ))}
            </span>
          ) : null}
        </div>
      ) : null}
      {!forecast ? (
        state.failed ? <TileState state={state} lang={lang} /> : null
      ) : forecast.base ? (
        <div className="forecast-foot">
          <ForecastChart forecast={forecast} today={today} lang={lang} />
          <p className="note forecast-counts">{t(lang, "forecastCounts")}</p>
        </div>
      ) : (
        <Link className="btn" href="/settings/">
          {t(lang, "settings")}
        </Link>
      )}
    </section>
  );
}
