import type { ForecastDay } from "@/lib/insights";
import { formatPaise } from "@/lib/format";
import type { Lang } from "@/lib/copy";

export function ForecastChart({
  days,
  purchasePaise,
  lang,
}: {
  days: ForecastDay[];
  purchasePaise: number;
  lang: Lang;
}) {
  const untilLow = days.findIndex((day, index) => index > 0 && day.income_paise > 0);
  const shown = (untilLow > 0 ? days.slice(0, untilLow) : days).slice(0, 11);
  const max = Math.max(...shown.map((day) => day.balance_paise), 1);
  return (
    <div className="chart" role="img" aria-label="Money left each day">
      {shown.map((day, index) => {
        const after = day.balance_paise - purchasePaise;
        const left = Math.max(after, 0);
        const used = Math.min(purchasePaise, Math.max(day.balance_paise, 0));
        const short = after < 0 ? Math.abs(after) : 0;
        return (
          <div className="chart-col" key={day.date}>
            <div className="chart-stack">
              {short > 0 ? <i className="short" style={{ height: `${(short / max) * 100}%` }} /> : null}
              {left > 0 ? <i className="left" style={{ height: `${(left / max) * 100}%` }} /> : null}
              {used > 0 ? <i className="used" style={{ height: `${(used / max) * 100}%` }} /> : null}
            </div>
            {index === 0 || index === 3 || index === shown.length - 1 ? (
              <span>
                {index === 0
                  ? lang === "hi-IN"
                    ? "आज"
                    : "Today"
                  : index === shown.length - 1
                    ? day.date.slice(8) + (lang === "hi-IN" ? " जन" : " Jan")
                    : day.date.slice(8)}
              </span>
            ) : (
              <span />
            )}
            {index === 0 || index === shown.length - 1 ? (
              <b>{formatPaise(day.balance_paise, lang)}</b>
            ) : null}
          </div>
        );
      })}
    </div>
  );
}
