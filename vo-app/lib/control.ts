// The control tower (SOW S15), as GET /control-tower sends it (vo-api app/control.py, app/spend.py). Counts, states and money only.
import { formatMoney } from "./format";

export type Level = "shadow" | "suggest" | "draft" | "approve_then_act" | "act" | "locked" | "off";
export type HealthState = "ok" | "warn" | "bad" | "off" | "none" | "unknown";
export type Tone = "ok" | "warn" | "bad" | "info" | "muted";

export type Pause = { paused: boolean; by: string | null; at: string | null };
export type ApprovalItem = { id: string; created_at: string; finding_id: string; reference: string; title_en: string; title_ar: string; demo: boolean };
export type Autonomy = { action: string; level: Level; evidence: Record<string, number | string> };
export type Health = { key: string; state: HealthState; at: string | null; value: number | null };
// Every amount is in riyals: the API converts what Anthropic bills (US dollars) at the riyal's fixed rate, which it sends as `sar_per_usd`.
export type DepartmentSpend = { department: string; cap: number; spent: number; percent: number | null; calls: number; blocked: boolean };
export type Spend = {
  currency: "SAR";
  billed_in: "USD";
  sar_per_usd: number;
  tz: string;
  prices_as_of: string;
  month: { start: string; end: string; spent: number; calls: number; failed: number };
  today: { spent: number; cap: number; percent: number | null; blocked: boolean; resets_at: string };
  departments: DepartmentSpend[];
  models: { model: string; spent: number; calls: number; input_tokens: number; output_tokens: number }[];
  people: { user_id: string; name: string; spent: number; calls: number }[];
  days: { date: string; spent: number }[];
};
export type ControlTower = {
  generated_at: string;
  paused: Pause;
  approvals: { waiting: number; items: ApprovalItem[] | null };
  autonomy: Autonomy[];
  health: Health[];
  spend: Spend;
};

// The SOW's colours for a level: Act green, Approve-then-act amber, Draft and Suggest blue, Locked red; off and shadow are quiet.
export function levelTone(level: Level): Tone {
  if (level === "act") return "ok";
  if (level === "approve_then_act") return "warn";
  if (level === "draft" || level === "suggest") return "info";
  if (level === "locked") return "bad";
  return "muted";
}

// A health line: green tick, amber or red mark, or quiet when the part is switched off, not built or not read by the app.
export function healthTone(state: HealthState): Tone {
  if (state === "ok" || state === "warn" || state === "bad") return state;
  return "muted";
}

// Riyals of model usage, written like every other amount in the app ("SAR 2.50"), and "< SAR 0.01" for a little more than nothing (a question
// costs a few halalas). Never dollars on screen (Ilham, 2026-12-14).
export function formatSpend(amount: number, lang: "en" | "ar"): string {
  if (amount > 0 && amount < 0.01) return `< ${formatMoney(0.01, "SAR", lang)}`;
  return formatMoney(amount, "SAR", lang);
}

// The spend inside a sentence, isolated (FSI ... PDI) so the bidi order of an Arabic line cannot join the riyal amount to the count after it
// (found 19 Dec 2026: "< SAR 0.01 of SAR 225.00 · 3 questions" came out in Arabic as "...225.00 3 · SAR", which reads like a cap of 3,225).
export function spendText(amount: number, lang: "en" | "ar"): string {
  return `\u2068${formatSpend(amount, lang)}\u2069`;
}

// The width of a spend bar, 0 to 100 (a cap passed by the last call shows a full bar, not a longer one).
export function barPercent(percent: number | null): number {
  if (percent === null || !Number.isFinite(percent)) return 0;
  return Math.max(0, Math.min(100, percent));
}

// The bar's colour: calm under 80% of the cap, amber from 80%, red when the cap is reached.
export function spendTone(d: Pick<DepartmentSpend, "percent" | "blocked">): Tone {
  if (d.blocked) return "bad";
  return (d.percent ?? 0) >= 80 ? "warn" : "info";
}
