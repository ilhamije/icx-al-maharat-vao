import type { Evidence, DataTime } from "./chat";

export const PERIODS = ["this_month", "last_month", "this_quarter", "this_year"] as const;
export type Period = (typeof PERIODS)[number];

export type Card = {
  id: "sales" | "purchases" | "receivables" | "payables" | "cash_and_bank" | "collected";
  value: number;
  previous: number | null;
  change_pct: number | null;
  evidence: Evidence[];
  caveat: string | null;
};

export type Overview = {
  period: Period;
  date_from: string;
  date_to: string;
  previous_from: string;
  previous_to: string;
  cards: Card[];
  data: DataTime;
};

export function isPeriod(v: unknown): v is Period {
  return typeof v === "string" && (PERIODS as readonly string[]).includes(v);
}

export type Trend = "up" | "down" | "flat";

// The direction of a change. Nothing to compare with is `null` (never a made-up 0%). Up or down is not good or bad: more purchases is not worse.
export function trendOf(pct: number | null): Trend | null {
  if (pct === null) return null;
  if (pct > 0) return "up";
  if (pct < 0) return "down";
  return "flat";
}

// "+25.0%", "-20.0%", "0.0%". A true minus sign is not used: this text sits inside a left-to-right span.
export function changeText(pct: number): string {
  const sign = pct > 0 ? "+" : "";
  return `${sign}${pct.toFixed(1)}%`;
}

// Only cards that compare with a previous period show a change.
export function comparable(card: Card): boolean {
  return card.previous !== null;
}

export type Ranked = { name: string; value: number; documents: number };
export type Breakdown = {
  period: Period;
  date_from: string;
  date_to: string;
  months: { month: string; value: number }[];
  collected_months?: { month: string; value: number }[]; // money collected per month, the same 12 months (added 2026-12-14)
  top_customers: Ranked[];
  top_suppliers: Ranked[];
  customers_truncated: boolean;
  suppliers_truncated: boolean;
  evidence: Evidence[];
  data: DataTime;
};

export type Bar = { month: string; value: number; h: number; current: boolean; peak: boolean; label: boolean };

// The bars of the 12-month chart: heights as fractions of the tallest month (0 to 1), the tallest marked, the last one (this month) marked as the
// current one. Only a few months carry a label so the labels stay readable on a phone: the newest month and every fourth one back from it, plus the
// first, so the gaps between labels are even (counting from the start left two labels touching at the end). A negative month (credit notes above invoices) is drawn as
// zero height here and keeps its true value in the hover text and in the table behind the card.
export function barsOf(months: { month: string; value: number }[]): Bar[] {
  const max = Math.max(0, ...months.map((m) => m.value));
  const peakIndex = max > 0 ? months.findIndex((m) => m.value === max) : -1;
  return months.map((m, i) => ({
    month: m.month,
    value: m.value,
    h: max > 0 && m.value > 0 ? m.value / max : 0,
    current: i === months.length - 1,
    peak: i === peakIndex,
    label: i === 0 || (months.length - 1 - i) % 4 === 0,
  }));
}

// The width of the in-row bar of a top-5 list, in percent of the largest row (never below a sliver for a non-zero value, never above 100).
export function sharePercent(value: number, max: number): number {
  if (max <= 0 || value <= 0) return 0;
  return Math.min(100, Math.max(3, Math.round((value / max) * 100)));
}

// The points of a sparkline: 12 monthly values scaled into a w x h box (y down), the lowest value at the bottom. Empty or all-zero: no line
// (a flat line at zero would look like a real "nothing happened" when the data simply is not there).
export function sparkPoints(values: readonly number[], w: number, h: number): string | null {
  if (values.length < 2 || values.every((v) => v === 0)) return null;
  const lo = Math.min(...values), hi = Math.max(...values);
  const span = hi - lo || 1;
  return values.map((v, i) => `${((i / (values.length - 1)) * w).toFixed(1)},${(h - ((v - lo) / span) * h).toFixed(1)}`).join(" ");
}
