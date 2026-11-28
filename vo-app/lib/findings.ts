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
  rule_name_en: string | null; // the friendly name of the check (same catalogue as the Rules screen)
  rule_name_ar: string | null;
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

export type EvidenceItem = { label_en: string; label_ar: string; value: string; kind: "text" | "amount"; currency: string | null };
export type SeenBy = { name: string; at: string; me: boolean };

export type FindingDetail = Finding & {
  explanation_en: string;
  explanation_ar: string;
  evidence: EvidenceItem[];
  currency: string;
  res_model: string | null;
  res_id: number | null;
  seen_by: SeenBy[];
  decided_by_name: string | null;
  decision_comment: string | null;
  proposals: Proposal[];
};

export type FindingList = {
  items: Finding[];
  total: number;
  has_demo: boolean;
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

export type Totals = { debit: number; credit: number; diff: number; balanced: boolean };

// Totals of an entry in whole cents; lines that are not numbers count as zero (checkLines reports them separately).
export function totalsOf(lines: ProposalLine[]): Totals {
  let debit = 0;
  let credit = 0;
  for (const l of lines) {
    debit += toCents(l.debit || "0") ?? 0;
    credit += toCents(l.credit || "0") ?? 0;
  }
  return { debit: debit / 100, credit: credit / 100, diff: Math.abs(debit - credit) / 100, balanced: debit === credit && debit > 0 };
}

// The sort keys the API accepts, and the list filters kept in the address bar.
export const SORTS = ["score_desc", "score_asc", "date_desc", "date_asc"] as const;
export type Sort = (typeof SORTS)[number];
export type Filters = { q: string; severity: Severity | "all"; state: "open" | "resolved" | "all"; sort: Sort; rule: string };
export const NO_FILTERS: Filters = { q: "", severity: "all", state: "open", sort: "score_desc", rule: "" };

export function filtersFromQuery(get: (k: string) => string | null): Filters {
  const sev = get("severity");
  const st = get("state");
  const sort = get("sort");
  return {
    q: (get("q") ?? "").slice(0, 200),
    severity: sev === "high" || sev === "medium" || sev === "low" ? sev : "all",
    state: st === "resolved" || st === "all" ? st : "open",
    sort: (SORTS as readonly string[]).includes(sort ?? "") ? (sort as Sort) : "score_desc",
    rule: /^[a-z0-9_]{1,64}$/.test(get("rule") ?? "") ? (get("rule") as string) : "",
  };
}

// Only what differs from the defaults goes into the address, so a clean list has a clean URL.
export function filtersToQuery(f: Filters, selected: string | null): string {
  const qs = new URLSearchParams();
  if (f.q.trim()) qs.set("q", f.q.trim());
  if (f.severity !== "all") qs.set("severity", f.severity);
  if (f.state !== "open") qs.set("state", f.state);
  if (f.sort !== "score_desc") qs.set("sort", f.sort);
  if (f.rule) qs.set("rule", f.rule);
  if (selected) qs.set("f", selected);
  return qs.toString();
}

export function filtersActive(f: Filters): boolean {
  return f.q.trim() !== "" || f.severity !== "all" || f.state !== "open" || f.rule !== "";
}

export function fill(template: string, values: Record<string, string | number>): string {
  return template.replace(/\{(\w+)\}/g, (_, k) => String(values[k] ?? ""));
}
