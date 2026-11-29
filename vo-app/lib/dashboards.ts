import type { Evidence, DataTime } from "./chat";

export const PERIODS = ["this_month", "last_month", "this_quarter", "this_year"] as const;
export type Period = (typeof PERIODS)[number];

export type Card = {
  id: "sales" | "purchases" | "receivables" | "payables" | "cash_and_bank";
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
