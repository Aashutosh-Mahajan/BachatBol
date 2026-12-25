"use client";

import { FormEvent, useState } from "react";
import { useLang } from "@/components/Shell";
import { GoalBar, TileState } from "@/components/Tiles";
import { parseRupeesToPaise } from "@/lib/amount";
import { dayMonthLong } from "@/lib/calendar";
import { t, type Lang } from "@/lib/copy";
import { deleteGoal, loadGoals, saveGoal, type GoalInput, type GoalList } from "@/lib/insights";
import { useInsight } from "@/lib/useInsight";
import { useSession } from "@/lib/useSession";
import { beginWrite, finishWrite } from "@/lib/writeKey";

type Goal = GoalList["items"][number];

export function GoalsScreen({ compact = false }: { compact?: boolean }) {
  const lang = useLang();
  const session = useSession();
  const [round, setRound] = useState(0);
  const state = useInsight(() => loadGoals(lang), `${lang}:${session?.version ?? 0}:${round}`);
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

  async function zeroAside() {
    setError(null);
    try {
      await saveGoal(lang, {
        name: goal.name,
        target_paise: goal.target_paise,
        target_date: goal.target_date,
        set_aside_per_cycle_paise: 0,
        saved_paise: goal.saved_paise,
      }, goal);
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
      {goal.status === "done" && goal.set_aside_per_cycle_paise > 0 && !sample ? (
        <>
          <p className="muted">{t(lang, "goalDoneAside")}</p>
          <div className="card-actions">
            <button className="btn secondary" type="button" onClick={() => void zeroAside()}>
              {t(lang, "setAsideZero")}
            </button>
          </div>
        </>
      ) : null}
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

function GoalForm({
  lang,
  goal,
  onSaved,
  onCancel,
}: {
  lang: Lang;
  goal?: Goal;
  onSaved: () => void;
  onCancel?: () => void;
}) {
  const [name, setName] = useState(goal?.name ?? "");
  const [target, setTarget] = useState(goal ? String(goal.target_paise / 100) : "");
  const [date, setDate] = useState(goal?.target_date ?? "");
  const [aside, setAside] = useState(goal ? String(goal.set_aside_per_cycle_paise / 100) : "0");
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
        const key = beginWrite("goals:create", body);
        await saveGoal(lang, body, undefined, key);
        finishWrite("goals:create");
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
      <label htmlFor="goal-name">{t(lang, "goalName")}</label>
      <input id="goal-name" value={name} onChange={(e) => setName(e.target.value)} />
      <label htmlFor="goal-target">{t(lang, "goalTarget")}</label>
      <input id="goal-target" inputMode="decimal" value={target} onChange={(e) => setTarget(e.target.value)} />
      <label htmlFor="goal-date">{t(lang, "goalDate")}</label>
      <input id="goal-date" type="date" value={date} onChange={(e) => setDate(e.target.value)} />
      <label htmlFor="goal-aside">{t(lang, "goalAside")}</label>
      <input id="goal-aside" inputMode="decimal" value={aside} onChange={(e) => setAside(e.target.value)} />
      <label htmlFor="goal-saved">{t(lang, "goalSaved")}</label>
      <input id="goal-saved" inputMode="decimal" value={saved} onChange={(e) => setSaved(e.target.value)} />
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
