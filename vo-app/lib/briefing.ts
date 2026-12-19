// The daily executive briefing (SOW S17), as GET /briefing sends it (vo-api app/briefing.py, app/routers/briefing.py). Figures only: the
// headlines below are sentences filled in from the figures by code, never written by a model.
import type { Proof } from "./boards";
import type { DataTime, Evidence } from "./chat";

export type Money = { value: number; previous: number; change_pct: number | null };
export type Decision = { finding_id: string; title_en: string; title_ar: string; reference: string; score: number; created_at: string; demo: boolean };
export type Briefing = {
  number: string;
  date: string;
  tz: string;
  generated_at: string;
  date_from: string;
  date_to: string;
  previous_from: string;
  previous_to: string;
  sales: Money & { with_tax: number };
  collected: Money & { of_invoiced_pct: number | null };
  receivables: { open: number; overdue: number; top_debtors: number; top_debtors_share_pct: number | null; more_debtors: boolean };
  findings: { high: number; medium: number; low: number; proposals_waiting: number; decisions: Decision[] | null };
  evidence: Evidence[];
  data: DataTime;
  proof: Proof;
};

// One headline: a message key and the values to fill in. Money stays a number here; the screen formats it.
export type Headline =
  | { key: "salesUp" | "salesDown"; value: number; pct: number }
  | { key: "salesFlat" | "salesNoCompare"; value: number }
  | { key: "collected"; value: number; pct: number }
  | { key: "collectedOnly"; value: number }
  | { key: "overdue"; value: number; n: number; pct: number }
  | { key: "overdueOnly"; value: number }
  | { key: "noOverdue" }
  | { key: "highOpen"; n: number }
  | { key: "noHigh" }
  | { key: "proposals"; n: number };

// The SOW's three headline subjects in its order (collections, the business, control), as far as the figures go: sales, money in, money owed,
// and the checks. A line is left out rather than written about a figure that is not there.
export function headlinesOf(b: Briefing): Headline[] {
  const out: Headline[] = [];
  const s = b.sales;
  if (s.change_pct === null) out.push({ key: "salesNoCompare", value: s.value });
  else if (s.change_pct > 0) out.push({ key: "salesUp", value: s.value, pct: s.change_pct });
  else if (s.change_pct < 0) out.push({ key: "salesDown", value: s.value, pct: Math.abs(s.change_pct) });
  else out.push({ key: "salesFlat", value: s.value });
  const c = b.collected;
  out.push(c.of_invoiced_pct === null ? { key: "collectedOnly", value: c.value } : { key: "collected", value: c.value, pct: c.of_invoiced_pct });
  const r = b.receivables;
  if (r.overdue <= 0) out.push({ key: "noOverdue" });
  else if (r.top_debtors_share_pct !== null && r.top_debtors > 1) out.push({ key: "overdue", value: r.overdue, n: r.top_debtors, pct: r.top_debtors_share_pct });
  else out.push({ key: "overdueOnly", value: r.overdue });
  out.push(b.findings.high > 0 ? { key: "highOpen", n: b.findings.high } : { key: "noHigh" });
  if (b.findings.proposals_waiting > 0) out.push({ key: "proposals", n: b.findings.proposals_waiting });
  return out;
}

// The footer's first words: reconciled only after a passed proof; otherwise what is known about the copy.
export function footState(b: Pick<Briefing, "data" | "proof">): "reconciled" | "stale" | "unproven" {
  if (b.data.state === "stale") return "stale";
  return b.data.state === "ok" && b.proof.checked_at ? "reconciled" : "unproven";
}

// The SOW's delivery channels and whether each exists today. The page, printing it, and (since 2026-12-18, plans/routines-design.md) a routine
// that leaves a frozen copy in Reports every morning once a manager approved it. Nothing is sent outside the app.
export const CHANNELS = [
  { key: "page", built: true },
  { key: "pdf", built: true },
  { key: "voice", built: false },
  { key: "messenger", built: false },
  { key: "whatsapp", built: false },
  { key: "schedule", built: true },
] as const;
