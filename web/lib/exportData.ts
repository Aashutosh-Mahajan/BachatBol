import type { AccountExport } from "./contracts";

const COLUMNS = [
  "event_time", "merchant", "amount_rupees", "direction", "txn_type",
  "status", "category", "essential", "source", "ref_id", "account_last4",
] as const;

/** Text that a spreadsheet would run as a formula is kept as text. */
function cell(value: string): string {
  const safe = /^[\s]*[=+\-@]/.test(value) ? `'${value}` : value;
  return `"${safe.replaceAll('"', '""')}"`;
}

function rupees(paise: number): string {
  return `${Math.floor(paise / 100)}.${String(paise % 100).padStart(2, "0")}`;
}

/** Payments as CSV. The mark at the start lets Excel read Indian scripts. */
export function paymentsCsv(data: Pick<AccountExport, "transactions">): string {
  const rows = data.transactions.map((tx) =>
    COLUMNS.map((name) => {
      if (name === "amount_rupees") return rupees(tx.amount_paise);
      return cell(String(tx[name] ?? ""));
    }).join(","),
  );
  return `\ufeff${[COLUMNS.join(","), ...rows].join("\r\n")}\r\n`;
}
