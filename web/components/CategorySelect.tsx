import { t, type Lang } from "@/lib/copy";
import type { CaptureManual } from "@/lib/contracts";

export type Category = NonNullable<CaptureManual["category"]>;

const CATEGORIES: Category[] = [
  "food",
  "groceries",
  "travel",
  "bills",
  "rent",
  "shopping",
  "health",
  "education",
  "entertainment",
  "transfer",
  "other",
];

/** `empty` names the choice that sends no category. */
export function CategorySelect({ id, lang, value, empty, onChange }: {
  id: string;
  lang: Lang;
  value: Category | null;
  empty: "categoryAuto" | "noCategory";
  onChange: (next: Category | null) => void;
}) {
  return (
    <>
      <label htmlFor={id}>{t(lang, "category")}</label>
      <select id={id} value={value ?? ""} onChange={(e) => onChange((e.target.value || null) as Category | null)}>
        <option value="">{t(lang, empty)}</option>
        {CATEGORIES.map((key) => (
          <option key={key} value={key}>
            {t(lang, key)}
          </option>
        ))}
      </select>
    </>
  );
}
