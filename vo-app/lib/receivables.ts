// Accounting & collections (the design handoff's S17), as GET /receivables sends it (vo-api app/receivables_logic.py, app/routers/receivables.py).
// Figures only: computed by code from the copy of Odoo with the chat's metrics, so each one equals the same figure in the chat and the briefing.
import type { Proof } from "./boards";
import type { DataTime, Evidence } from "./chat";

export type Bucket = { key: string; amount: number; documents: number };
export type Debtor = { name: string; overdue: number; documents: number; oldest_due: string | null; days: number | null };
export type Receivables = {
  date: string;
  tz: string;
  generated_at: string;
  date_from: string;
  date_to: string;
  previous_from: string;
  previous_to: string;
  open: number;
  overdue: number;
  overdue_documents: number;
  buckets: Bucket[];
  collected_today: { value: number; payments: number };
  collected: { value: number; previous: number; change_pct: number | null };
  collected_months: { month: string; value: number }[];
  debtors: Debtor[];
  more_debtors: boolean;
  top_share_pct: number | null;
  dates_read: boolean;
  not_available: string[];
  evidence: Evidence[];
  data: DataTime;
  proof: Proof;
};

// The four buckets past the due date, in the aging metric's order (app/chat/metrics.py AGING_BUCKETS).
export const OVERDUE_BUCKETS = ["1_30", "31_60", "61_90", "over_90"] as const;
export type OverdueBucket = (typeof OVERDUE_BUCKETS)[number];

// The aging bars: the four overdue buckets always, in their order (a bucket the API left out is drawn at zero, so the bars keep their places),
// each as a share of the largest one.
export function agingBars(buckets: Bucket[]): { key: OverdueBucket; amount: number; documents: number; pct: number }[] {
  const rows = OVERDUE_BUCKETS.map((key) => {
    const b = buckets.find((x) => x.key === key);
    return { key, amount: Math.max(0, b?.amount ?? 0), documents: b?.documents ?? 0 };
  });
  const max = Math.max(0, ...rows.map((r) => r.amount));
  return rows.map((r) => ({ ...r, pct: max > 0 ? Math.round((r.amount / max) * 1000) / 10 : 0 }));
}

export function bucketAmount(buckets: Bucket[], key: string): number {
  return buckets.find((b) => b.key === key)?.amount ?? 0;
}

// Days past due, toned at the aging metric's first edge: within the first 30 days a warning, beyond it bad. No new threshold is invented.
export function daysTone(days: number): "warn" | "bad" {
  return days > 30 ? "bad" : "warn";
}

// What the handoff's screen has and this page does not, as the API names it; an unknown name is left out rather than shown raw.
export const MISSING = ["receipts", "bank_reconciliation", "reminders"] as const;
export type MissingKey = (typeof MISSING)[number];
export function missingOf(r: Pick<Receivables, "not_available">): MissingKey[] {
  return MISSING.filter((k) => r.not_available.includes(k));
}
