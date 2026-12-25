"use client";

import { useEffect, useState } from "react";
import { Shell, useLang } from "@/components/Shell";
import { t } from "@/lib/copy";
import { formatPaise } from "@/lib/format";
import { loadGoals, type GoalList, type Insight } from "@/lib/insights";

export default function GoalsPage() {
  return (
    <Shell>
      <GoalsScreen />
    </Shell>
  );
}

function GoalsScreen() {
  const lang = useLang();
  const [row, setRow] = useState<Insight<GoalList> | null>(null);

  useEffect(() => {
    void loadGoals(lang).then(setRow);
  }, [lang]);

  if (!row) return <p className="muted">{t(lang, "loading")}</p>;
  return (
    <section className="tile pale">
      {row.sample ? <p className="sample-note">{t(lang, "sampleInsight")}</p> : null}
      {row.data.items.length === 0 ? <p className="muted">{t(lang, "emptyRecent")}</p> : null}
      {row.data.items.map((goal) => (
        <div key={goal.id}>
          <div className="row">
            <h2>{goal.name}</h2>
            <span className="muted">
              {formatPaise(goal.saved_paise, lang)} / {formatPaise(goal.target_paise, lang)}
            </span>
          </div>
          <div className="goal-seg">
            <i className="saved" style={{ flex: Math.max(goal.saved_paise, 1) }} />
            <i className="rest" style={{ flex: Math.max(goal.target_paise - goal.saved_paise, 1) }} />
          </div>
        </div>
      ))}
    </section>
  );
}
