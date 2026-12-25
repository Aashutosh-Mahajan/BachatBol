const ACCOUNT_KEY = "bachatbol.account";
const NO_BILLS_KEY = "bachatbol.noBills";

function noBillsKey() {
  if (typeof window === "undefined") return null;
  const id = localStorage.getItem(ACCOUNT_KEY);
  return id ? `${NO_BILLS_KEY}.${id}` : null;
}

export function saidNoBills(): boolean {
  const key = noBillsKey();
  return !!key && typeof window !== "undefined" && localStorage.getItem(key) === "1";
}

export function rememberNoBills() {
  const key = noBillsKey();
  if (key) localStorage.setItem(key, "1");
}

export function forgetNoBills() {
  const key = noBillsKey();
  if (key) localStorage.removeItem(key);
}

type BillsRow = { missing?: boolean; data: { items: unknown[] } };

/** Private Home and setup keep the bills warning until the route exists and the person has entered bills or said there are none.
 * Null means still loading or the load failed, so the warning stays hidden. */
export function billsStillUncounted(row: BillsRow | null): boolean {
  if (!row) return false;
  if (row.missing) return true;
  if (row.data.items.length > 0) return false;
  return !saidNoBills();
}
