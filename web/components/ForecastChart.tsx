import { chartBars, chartScale, labelledDays } from "@/lib/chart";
import { t, type Lang } from "@/lib/copy";
import { dayLabel, formatDayMonth } from "@/lib/calendar";
import { formatPaise } from "@/lib/format";
import type { Forecast } from "@/lib/insights";

export function ForecastChart({ forecast, today, lang }: { forecast: Forecast; today: string; lang: Lang }) {
  const bars = chartBars(forecast.base, forecast.with_purchase, forecast.purchase?.buy_on ?? null);
  if (!bars.length) return null;
  const scale = chartScale(bars);
  const labels = labelledDays(forecast.base, bars);
  const last = bars.length - 1;
  const place = (index: number) => (index === 0 ? "first" : index === last ? "last" : "mid");
  const bought = forecast.with_purchase != null;
  const short = bars.some((bar) => bar.short > 0);

  return (
    <figure className="chart">
      <div className="plot" aria-hidden="true" style={{ gap: bars.length > 14 ? 2 : undefined }}>
        {bars.map((bar, index) => (
          <div className="col" key={bar.date}>
            <div className="stack" style={{ height: `${scale.height(bar.total)}%`, bottom: `${scale.zero}%` }}>
              {bar.used > 0 ? <i className="striped" style={{ flex: bar.used }} /> : null}
              {bar.left > 0 ? <i className="left" style={{ flex: bar.left }} /> : null}
            </div>
            {bar.short > 0 ? (
              <i className="short" style={{ height: `${scale.short(bar.short)}%`, top: `${100 - scale.zero}%` }} />
            ) : null}
            {labels.includes(index) ? (
              <b className={place(index)} style={{ bottom: `${scale.zero + scale.height(bar.total)}%` }}>
                {formatPaise(bar.total, lang)}
              </b>
            ) : null}
          </div>
        ))}
      </div>
      <div className="days" aria-hidden="true" style={{ gap: bars.length > 14 ? 2 : undefined }}>
        {bars.map((bar, index) => (
          <span key={bar.date}>
            {labels.includes(index) ? <em className={place(index)}>{dayLabel(bar.date, today, lang, t(lang, "pickToday"))}</em> : null}
          </span>
        ))}
      </div>
      <figcaption className="legend">
        <span>
          <i className="swatch left" />
          {t(lang, bought ? "leftAfterBuying" : "leftEachDay")}
        </span>
        {bought ? (
          <span>
            <i className="swatch striped" />
            {t(lang, "usedByPurchase")}
          </span>
        ) : null}
        {short ? (
          <span>
            <i className="swatch short" />
            {t(lang, "moneyShort")}
          </span>
        ) : null}
      </figcaption>
      <div className="sr">
        <table>
          <caption>{t(lang, "chartTitle")}</caption>
          <thead>
            <tr>
              <th>{t(lang, "chartDay")}</th>
              <th>{t(lang, bought ? "leftAfterBuying" : "leftEachDay")}</th>
              {short ? <th>{t(lang, "moneyShort")}</th> : null}
            </tr>
          </thead>
          <tbody>
            {bars.map((bar) => (
              <tr key={bar.date}>
                <td>{formatDayMonth(bar.date, lang)}</td>
                <td>{formatPaise(bar.left, lang)}</td>
                {short ? <td>{formatPaise(bar.short, lang)}</td> : null}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </figure>
  );
}
