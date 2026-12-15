// The executive dashboard (the design handoff's S20), as GET /dashboards/executive sends it (vo-api app/executive_logic.py,
// app/routers/executive.py). Figures only, computed by code from the copy of Odoo with the chat's metrics.
import type { Proof } from "./boards";
import type { DataTime, Evidence } from "./chat";

export const EXEC_PERIODS = ["this_month", "this_quarter", "this_year"] as const;
export type ExecPeriod = (typeof EXEC_PERIODS)[number];

export type ExecMoney = { value: number; previous: number; change_pct: number | null; count: number; previous_count: number };
export type ExecMonth = { month: string; sales: number; purchases: number; collected: number; in_period: boolean };
export type Executive = {
  period: ExecPeriod;
  date_from: string;
  date_to: string;
  previous_from: string;
  previous_to: string;
  generated_at: string;
  sales: ExecMoney;
  purchases: ExecMoney;
  collected: ExecMoney;
  overdue: { value: number; count: number };
  months: ExecMonth[];
  top_customers: { name: string; value: number; documents: number }[];
  customers_truncated: boolean;
  not_available: string[];
  evidence: Evidence[];
  data: DataTime;
  proof: Proof;
};

// The chart's two lines on ONE scale (sales and purchases are compared, so each line must not be stretched to its own height), from zero.
// Points are "x,y" in a w by h box; null when there is nothing to draw.
export function chartLines(months: ExecMonth[], w: number, h: number): { sales: string; purchases: string; top: number } | null {
  const top = Math.max(0, ...months.flatMap((m) => [m.sales, m.purchases]));
  if (months.length < 2 || top <= 0) return null;
  const at = (v: number, i: number) => `${((i / (months.length - 1)) * w).toFixed(1)},${(h - (Math.max(0, v) / top) * h).toFixed(1)}`;
  return {
    sales: months.map((m, i) => at(m.sales, i)).join(" "),
    purchases: months.map((m, i) => at(m.purchases, i)).join(" "),
    top,
  };
}

// A change in percent, by the API's rule (vo-api app/dashboards_logic.py change_percent): none when there is nothing to compare with.
export function change(now: number, then: number): number | null {
  if (then === 0) return null;
  return Math.round(((now - then) / Math.abs(then)) * 1000) / 10;
}

// The comparison table: each figure this period against the same days of the previous one. Counts get their change worked out here, by the
// same rule as the API's money changes (nothing to compare with is "none", never 0% or infinity).
export type CompareRow = { key: "sales" | "invoices" | "purchases" | "bills" | "collected" | "payments"; money: boolean; now: number; then: number; pct: number | null };
export function compareRows(e: Pick<Executive, "sales" | "purchases" | "collected">): CompareRow[] {
  const money = (key: CompareRow["key"], m: ExecMoney): CompareRow => ({ key, money: true, now: m.value, then: m.previous, pct: m.change_pct });
  const count = (key: CompareRow["key"], m: ExecMoney): CompareRow => ({ key, money: false, now: m.count, then: m.previous_count, pct: change(m.count, m.previous_count) });
  return [money("sales", e.sales), count("invoices", e.sales), money("purchases", e.purchases), count("bills", e.purchases),
    money("collected", e.collected), count("payments", e.collected)];
}

// What the handoff's screen has and this page does not, as the API names it; an unknown name is left out rather than shown raw.
export const EXEC_MISSING = ["margin", "regions", "payments_out", "orders"] as const;
export type ExecMissing = (typeof EXEC_MISSING)[number];
export function execMissingOf(e: Pick<Executive, "not_available">): ExecMissing[] {
  return EXEC_MISSING.filter((k) => e.not_available.includes(k));
}
