"use client";

import { FitText } from "@/components/FitText";
import { Shell, useLang } from "@/components/Shell";
import { leakName, TileState } from "@/components/Tiles";
import { t } from "@/lib/copy";
import { formatPaise } from "@/lib/format";
import { loadLeaks } from "@/lib/insights";
import { useInsight } from "@/lib/useInsight";
import { useSession } from "@/lib/useSession";

export default function LeaksPage() {
  return (
    <Shell>
      <LeaksScreen />
    </Shell>
  );
}

function LeaksScreen() {
  const lang = useLang();
  const session = useSession();
  const state = useInsight(() => loadLeaks(lang), `${lang}:${session?.version ?? 0}`);
  const data = state.row?.data;
  if (!data) {
    return (
      <section className="tile">
        <TileState state={state} lang={lang} />
      </section>
    );
  }
  if (data.items.length === 0) {
    return (
      <section className="tile pale">
        <h2>{t(lang, data.status === "ok" ? "noLeaks" : "leaksLater")}</h2>
      </section>
    );
  }
  return (
    <div className="page side">
      <section className="tile pale">
        <h2 className="label">{t(lang, "leaksCouldSave")}</h2>
        <FitText className="big" text={formatPaise(data.total_yearly_paise, lang)} max={98} />
        <p className="say">{t(lang, "slipping")}</p>
      </section>
      <div className="cards">
        {data.items.map((item) => (
          <section className="tile" key={item.id}>
            <div className="row">
              <h2>{leakName(item, lang)}</h2>
              <b className="amount">{formatPaise(item.yearly_paise, lang)}</b>
            </div>
            <p>{item.finding_text}</p>
            <p className="muted">{item.next_step_text}</p>
          </section>
        ))}
      </div>
    </div>
  );
}
