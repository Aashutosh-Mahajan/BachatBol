"use client";

import { Shell, useLang } from "@/components/Shell";
import { GoalBar, TileState } from "@/components/Tiles";
import { dayMonthLong } from "@/lib/calendar";
import { t } from "@/lib/copy";
import { loadGoals } from "@/lib/insights";
import { useInsight } from "@/lib/useInsight";
import { useSession } from "@/lib/useSession";

export default function GoalsPage() {
  return (
    <Shell>
      <GoalsScreen />
    </Shell>
  );
}

function GoalsScreen() {
  const lang = useLang();
  const session = useSession();
  const state = useInsight(() => loadGoals(lang), `${lang}:${session?.version ?? 0}`);
  const items = state.row?.data.items;
  if (!items) {
    return (
      <section className="tile">
        <TileState state={state} lang={lang} />
      </section>
    );
  }
  return (
    <div className="page cards">
      {items.length === 0 ? (
        <section className="tile pale">
          <h2>{t(lang, "noGoals")}</h2>
        </section>
      ) : null}
      {items.map((goal) => (
        <section className="tile pale" key={goal.id}>
          <GoalBar goal={goal} lang={lang} />
          <p className="say">
            {t(lang, `goal_${goal.status}`).replace(
              "{date}",
              goal.target_date ? `${dayMonthLong(goal.target_date, lang)} ${goal.target_date.slice(0, 4)}` : "",
            )}
          </p>
        </section>
      ))}
    </div>
  );
}
