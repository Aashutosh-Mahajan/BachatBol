"use client";

import { FormEvent, useId, useState } from "react";
import { OwnVoice } from "@/components/OwnVoice";
import { useLang } from "@/components/Shell";
import { GoalBar, TileState } from "@/components/Tiles";
import { parseRupeesToPaise } from "@/lib/amount";
import { dayMonthLong } from "@/lib/calendar";
import { t, type Lang } from "@/lib/copy";
import { deleteGoal, loadGoals, saveGoal, type GoalInput, type GoalList } from "@/lib/insights";
import { amountField, type SpokenGoal } from "@/lib/spokenSetup";
import { useInsight } from "@/lib/useInsight";
import { useSession } from "@/lib/useSession";
import { beginWrite, finishWrite } from "@/lib/writeKey";

// Off unless the build turns it on. Its texts and spoken lines exist in English and Hindi only.
const OWN_VOICE = process.env.NEXT_PUBLIC_OWN_VOICE === "1";

type Goal = GoalList["items"][number];

export function GoalsScreen({ compact = false, refresh = 0 }: { compact?: boolean; refresh?: number }) {
  const lang = useLang();
  const session = useSession();
  const [round, setRound] = useState(0);
  const state = useInsight(() => loadGoals(lang), `${lang}:${session?.version ?? 0}:${round}:${refresh}`);
  const reload = () => setRound((n) => n + 1);

  if (state.row?.missing) {
    return compact ? null : (
      <section className="tile">
        <p>{t(lang, "billsGoalsLater")}</p>
      </section>
    );
  }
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
        <GoalCard key={goal.id} goal={goal} lang={lang} sample={Boolean(state.row?.sample)} onChange={reload} />
      ))}
      {OWN_VOICE && !compact && !state.row?.sample && items.length > 0 && (lang === "en-IN" || lang === "hi-IN") ? (
        <OwnVoice lang={lang} goals={items} />
      ) : null}
      {state.row?.sample ? null : <GoalForm lang={lang} onSaved={reload} />}
    </div>
  );
}

function GoalCard({
  goal,
  lang,
  sample,
  onChange,
}: {
  goal: Goal;
  lang: Lang;
  sample: boolean;
  onChange: () => void;
}) {
  const [editing, setEditing] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function remove() {
    if (!window.confirm(t(lang, "confirmDelete"))) return;
    setError(null);
    try {
      await deleteGoal(lang, goal);
      onChange();
    } catch (err) {
      setError(err instanceof Error ? err.message : "error");
    }
  }

  if (editing) {
    return (
      <GoalForm
        lang={lang}
        goal={goal}
        onSaved={() => {
          setEditing(false);
          onChange();
        }}
        onCancel={() => setEditing(false)}
      />
    );
  }

  return (
    <section className="tile pale">
      <GoalBar goal={goal} lang={lang} />
      <p className="say">
        {t(lang, `goal_${goal.status}`).replace(
          "{date}",
          goal.target_date ? `${dayMonthLong(goal.target_date, lang)} ${goal.target_date.slice(0, 4)}` : "",
        )}
      </p>
      {error ? <p className="warn">{error}</p> : null}
      {sample ? null : (
        <div className="card-actions">
          <button className="btn secondary" type="button" onClick={() => setEditing(true)}>
            {t(lang, "edit")}
          </button>
          <button className="btn secondary" type="button" onClick={() => void remove()}>
            {t(lang, "remove")}
          </button>
        </div>
      )}
    </section>
  );
}

/** `spoken` fills a new goal with what was heard. What was unclear stays empty, and nothing is saved until Save. */
export function GoalForm({
  lang,
  goal,
  spoken,
  onSaved,
  onCancel,
}: {
  lang: Lang;
  goal?: Goal;
  spoken?: SpokenGoal;
  onSaved: () => void;
  onCancel?: () => void;
}) {
  const [name, setName] = useState(goal?.name ?? spoken?.name ?? "");
  const [target, setTarget] = useState(goal ? String(goal.target_paise / 100) : amountField(spoken?.target_paise));
  const [date, setDate] = useState(goal?.target_date ?? spoken?.target_date ?? "");
  const [aside, setAside] = useState(
    goal ? String(goal.set_aside_per_cycle_paise / 100) : spoken ? amountField(spoken.set_aside_per_cycle_paise) : "0",
  );
  const uid = useId();
  const field = (name: string) => (spoken ? `${name}${uid}` : name);
  const [saved, setSaved] = useState(goal ? String(goal.saved_paise / 100) : "0");
  const [error, setError] = useState<string | null>(null);

  async function save(event: FormEvent) {
    event.preventDefault();
    const target_paise = parseRupeesToPaise(target);
    const set_aside_per_cycle_paise = parseRupeesToPaise(aside);
    const saved_paise = parseRupeesToPaise(saved);
    if (!name.trim()) {
      setError(t(lang, "nameNeeded"));
      return;
    }
    if (target_paise == null || target_paise <= 0 || set_aside_per_cycle_paise == null || saved_paise == null) {
      setError(t(lang, "amountsNeeded"));
      return;
    }
    const body: GoalInput = {
      name: name.trim(),
      target_paise,
      target_date: date || null,
      set_aside_per_cycle_paise,
      saved_paise,
    };
    setError(null);
    try {
      if (goal) {
        await saveGoal(lang, body, goal);
      } else {
        const key = beginWrite(field("goals:create"), body);
        await saveGoal(lang, body, undefined, key);
        finishWrite(field("goals:create"));
        setName("");
        setTarget("");
        setDate("");
        setAside("0");
        setSaved("0");
      }
      onSaved();
    } catch (err) {
      setError(err instanceof Error ? err.message : "error");
    }
  }

  return (
    <form className="tile pale" onSubmit={(event) => void save(event)}>
      <h2>{t(lang, goal ? "edit" : "addGoal")}</h2>
      <label htmlFor={field("goal-name")}>{t(lang, "goalName")}</label>
      <input id={field("goal-name")} value={name} onChange={(e) => setName(e.target.value)} />
      <label htmlFor={field("goal-target")}>{t(lang, "goalTarget")}</label>
      <input id={field("goal-target")} inputMode="decimal" value={target} onChange={(e) => setTarget(e.target.value)} />
      <label htmlFor={field("goal-date")}>{t(lang, "goalDate")}</label>
      <input id={field("goal-date")} type="date" value={date} onChange={(e) => setDate(e.target.value)} />
      <label htmlFor={field("goal-aside")}>{t(lang, "goalAside")}</label>
      <input id={field("goal-aside")} inputMode="decimal" value={aside} onChange={(e) => setAside(e.target.value)} />
      <label htmlFor={field("goal-saved")}>{t(lang, "goalSaved")}</label>
      <input id={field("goal-saved")} inputMode="decimal" value={saved} onChange={(e) => setSaved(e.target.value)} />
      {error ? <p className="warn">{error}</p> : null}
      <button className="btn" type="submit">
        {t(lang, "save")}
      </button>
      {onCancel ? (
        <button className="btn secondary" type="button" onClick={onCancel}>
          {t(lang, "cancel")}
        </button>
      ) : null}
    </form>
  );
}
