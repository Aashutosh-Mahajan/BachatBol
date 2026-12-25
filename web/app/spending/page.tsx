"use client";

import { useEffect, useState } from "react";
import { Shell, useLang } from "@/components/Shell";
import { t } from "@/lib/copy";
import { formatPaise } from "@/lib/format";
import { loadSpending, type Insight, type Spending } from "@/lib/insights";

export default function SpendingPage() {
  return (
    <Shell>
      <SpendingScreen />
    </Shell>
  );
}

function SpendingScreen() {
  const lang = useLang();
  const [row, setRow] = useState<Insight<Spending> | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    void loadSpending(lang)
      .then(setRow)
      .catch((err: unknown) => setError(err instanceof Error ? err.message : t(lang, "errorTitle")));
  }, [lang]);

  if (error) {
    return (
      <section className="tile">
        <p className="warn">{t(lang, "errorTitle")}</p>
        <p className="muted">{error}</p>
      </section>
    );
  }
  if (!row) return <p className="muted">{t(lang, "loading")}</p>;
  return (
    <section className="tile">
      {row.sample ? <p className="sample-note">{t(lang, "sampleInsight")}</p> : null}
      <h2>{row.data.finding_text}</h2>
      {row.data.items.length === 0 ? <p className="muted">{t(lang, "emptyRecent")}</p> : null}
      {row.data.items.map((item) => (
        <div className="spend-row" key={item.category}>
          <span>{t(lang, item.category)}</span>
          <b>{formatPaise(item.this_month_paise, lang)}</b>
        </div>
      ))}
    </section>
  );
}
