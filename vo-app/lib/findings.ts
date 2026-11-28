import type { Lang } from "./i18n";

export type Severity = "high" | "medium" | "low";
export type Decision = "valid" | "error" | "fraud";

export type Finding = {
  id: string;
  created_at: string;
  source: string;
  rule_code: string;
  layer: 1 | 2 | 3;
  score: number;
  severity: Severity;
  reference: string;
  title_en: string;
  title_ar: string;
  status: "open" | "resolved";
  decision: Decision | null;
  decided_at: string | null;
  ack_count: number;
  acked_by_me: boolean;
};

export type ProposalLine = { account: string; debit: string; credit: string };
export type Proposal = {
  id: string;
  summary: string;
  lines: ProposalLine[];
  state: "draft" | "approved" | "rejected";
  decided_at: string | null;
  decision_comment: string | null;
};

export type FindingDetail = Finding & {
  explanation_en: string;
  explanation_ar: string;
  evidence: { label_en: string; label_ar: string; value: string }[];
  decided_by_name: string | null;
  decision_comment: string | null;
  proposals: Proposal[];
};

export type FindingList = {
  items: Finding[];
  total: number;
  open_counts: Record<Severity, number>;
};

export const SEVERITIES: Severity[] = ["high", "medium", "low"];

export function pick(lang: Lang, en: string, ar: string): string {
  return lang === "ar" ? ar : en;
}

// Debits and credits of an entry must be equal and above zero. No lines = advice only, allowed.
// Amounts are compared as whole cents (integers), so sums like 0.1 + 0.2 cannot misreport a balance.
// Two decimals at most (SAR halalas).
export function toCents(v: string): number | null {
  const s = v.trim();
  if (!/^\d+(\.\d{1,2})?$/.test(s)) return null;
  const [whole, frac = ""] = s.split(".");
  return Number(whole) * 100 + Number(frac.padEnd(2, "0"));
}

export type LineCheck = "ok" | "unbalanced" | "invalid";

export function checkLines(lines: ProposalLine[]): LineCheck {
  if (lines.length === 0) return "ok";
  let debit = 0;
  let credit = 0;
  for (const l of lines) {
    const d = toCents(l.debit || "0");
    const c = toCents(l.credit || "0");
    if (d === null || c === null || l.account.trim() === "") return "invalid";
    debit += d;
    credit += c;
  }
  return debit === credit && debit > 0 ? "ok" : "unbalanced";
}

export function fill(template: string, values: Record<string, string | number>): string {
  return template.replace(/\{(\w+)\}/g, (_, k) => String(values[k] ?? ""));
}
