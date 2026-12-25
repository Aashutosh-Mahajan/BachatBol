"use client";

import { useEffect, useState } from "react";
import { Shell, useLang } from "@/components/Shell";
import { t } from "@/lib/copy";
import { formatPaise } from "@/lib/format";
import { loadLeaks, type Insight, type LeakList } from "@/lib/insights";

export default function LeaksPage() {
  return (
    <Shell>
      <LeaksScreen />
    </Shell>
  );
}

function LeaksScreen() {
  const lang = useLang();
  const [row, setRow] = useState<Insight<LeakList> | null>(null);

  useEffect(() => {
    void loadLeaks(lang).then(setRow);
  }, [lang]);

  if (!row) return <p className="muted">{t(lang, "loading")}</p>;
  return (
    <section className="tile pale">
      {row.sample ? <p className="sample-note">{t(lang, "sampleInsight")}</p> : null}
      <h2>{formatPaise(row.data.total_yearly_paise, lang)}</h2>
      {row.data.items.length === 0 ? <p className="muted">{t(lang, "emptyRecent")}</p> : null}
      {row.data.items.map((item) => (
        <div className="leak-row" key={item.id}>
          <span>{item.finding_text}</span>
          <b>{formatPaise(item.yearly_paise, lang)}</b>
        </div>
      ))}
    </section>
  );
}
