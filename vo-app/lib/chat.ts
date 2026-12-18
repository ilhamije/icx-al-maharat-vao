// `buckets`: the aging metrics run one query per age bucket; each bucket is the base filter (`domain`) plus its own due-date filter.
export type Source = { model: string; domain: unknown[]; groupby: string[]; aggregates: string[]; buckets?: Record<string, unknown[]> };
export type Evidence = {
  metric: string;
  title: string;
  params: Record<string, unknown>;
  note: string;
  truncated: boolean;
  rows: Record<string, string | number>[];
  source: Source;
};
export type DataTime = { state: "no_data" | "unproven" | "ok" | "stale"; data_time: string | null };
// What the screen shows for one answer. The server also stores it with the message, so an old conversation shows its figures again.
// `stopped`: why an incomplete answer stopped early, the step cap or the spend cap (absent on answers stored before 2026-12-14).
export type Stopped = "steps" | "spend";
// One tool call of an answer (the scope's S02 "tool rows"), failed ones too. `evidence` points at its result; none when it failed.
export type ToolCall = { tool: string; ok: boolean; ms: number; rows: number | null; evidence: number | null };
// `department`: the room that answered (the routing line). `calls`: absent on answers stored before 2026-12-14.
export type Reply = { answer: string; complete: boolean; stopped?: Stopped | null; department?: string; calls?: ToolCall[]; evidence: Evidence[]; data: DataTime };
export type ChatReply = Reply & { session_id: string; title: string };
export type Turn = { role: "user" | "assistant"; content: string; reply?: Reply; error?: string };

// Conversations are private to their owner and stored on the server (plan: stored history, decided 2026-11-30). The server reads the history
// itself, so the browser sends only the new question and the session id; nothing the browser holds can plant an earlier turn.
export type SessionSummary = { id: string; title: string; created_at: string; updated_at: string; message_count: number };
export type StoredMessage = {
  role: "user" | "assistant";
  content: string;
  reply: { evidence: Evidence[]; complete: boolean; stopped?: Stopped | null; department?: string; calls?: ToolCall[]; data: DataTime } | null;
  at: string;
};
export type SessionDetail = SessionSummary & { messages: StoredMessage[] };

// A stored conversation as the screen's turns. An assistant message without its stored figures is shown as plain text.
export function turnsFrom(messages: StoredMessage[]): Turn[] {
  return messages.map((m) =>
    m.role === "assistant" && m.reply
      ? {
          role: "assistant",
          content: m.content,
          reply: {
            answer: m.content,
            complete: m.reply.complete,
            ...(m.reply.stopped ? { stopped: m.reply.stopped } : {}),
            ...(m.reply.department ? { department: m.reply.department } : {}),
            ...(m.reply.calls ? { calls: m.reply.calls } : {}),
            evidence: m.reply.evidence,
            data: m.reply.data,
          },
        }
      : { role: m.role, content: m.content },
  );
}

// The text in the conversation menu. A conversation that has no question yet has no title.
export function sessionLabel(s: SessionSummary, untitled: string): string {
  return s.title.trim() || untitled;
}

// The columns of an evidence table, in the order the rows list them (the group column first).
// Fields written for the model, not for the table: "direction" says in English which way an open balance goes (the screen shows the sign and the note).
const MODEL_ONLY = ["direction"];

export function columnsOf(rows: Record<string, string | number>[]): string[] {
  const seen: string[] = [];
  for (const r of rows) for (const k of Object.keys(r)) if (!seen.includes(k) && !MODEL_ONLY.includes(k)) seen.push(k);
  return seen.sort((a, b) => (a === "group" ? -1 : b === "group" ? 1 : 0));
}

// The period a result was asked for, when it was asked for one: the heading of an evidence panel shows it, so "Sales" for this month and "Sales"
// for the previous month can be told apart. Anything that is not a plain YYYY-MM-DD date is ignored.
export function periodOf(params: Record<string, unknown>): { from: string | null; to: string | null } | null {
  const ok = (v: unknown): v is string => typeof v === "string" && /^\d{4}-\d{2}-\d{2}$/.test(v);
  const from = ok(params.date_from) ? params.date_from : null;
  const to = ok(params.date_to) ? params.date_to : null;
  return from || to ? { from, to } : null;
}

// What a value in the "group" column is, so the screen can word it in the language of the page: the API sends "all" for an ungrouped total and
// "(no partner)" for lines without a customer or supplier, both in English; a month arrives as YYYY-MM.
// An aging result is grouped by age bucket (its group_by is "bucket" or left out): the bucket ids are words for the screen to translate.
export type GroupKind = "all" | "nopartner" | "month" | "bucket" | "text";
export const BUCKETS = ["not_due", "1_30", "31_60", "61_90", "over_90", "no_due_date"] as const;
export function groupKind(value: string | number, by: string | undefined): GroupKind {
  if (value === "all") return "all";
  if (value === "(no partner)") return "nopartner";
  if (by === "month" && typeof value === "string" && /^\d{4}-\d{2}$/.test(value)) return "month";
  if (by === "bucket" && typeof value === "string" && (BUCKETS as readonly string[]).includes(value)) return "bucket";
  return "text"; // a customer, a supplier, anything else: shown exactly as it came
}

// The query as the plain text a person can read and copy.
export function sourceText(s: Source): string {
  const base = `${s.model}\nfilter: ${JSON.stringify(s.domain)}\ngroup by: ${s.groupby.join(", ") || "-"}\nsum: ${s.aggregates.join(", ")}`;
  const parts = Object.entries(s.buckets ?? {}).map(([k, d]) => `  ${k}: filter + ${JSON.stringify(d)}`);
  return parts.length ? `${base}\none query per bucket:\n${parts.join("\n")}` : base;
}

// Which note to show above an answer: a stale copy is a warning, an unchecked one is a hint, a proven one shows its time.
export function dataNote(d: DataTime): "stale" | "unproven" | "asOf" | null {
  if (d.state === "stale") return "stale";
  if (d.state === "unproven") return "unproven";
  return d.state === "ok" && d.data_time ? "asOf" : null;
}

// The spend caps (vo-api app/spend.py): a monthly cap per department and an office-wide daily cap. GET /chat/status says whether one stops new
// questions now (no amounts: those are for management, on GET /spend); POST /chat answers 429 with the same facts when a cap is reached.
export type SpendCap = "department_monthly" | "office_daily";
export type SpendState = { blocked: boolean; cap: SpendCap | null; resets_at: string | null };
export const OPEN_SPEND: SpendState = { blocked: false, cap: null, resets_at: null };

// The state from a 429 body, or null when the body is not a spend refusal.
export function spendRefusal(body: unknown): SpendState | null {
  const d = (body as { detail?: { code?: unknown; cap?: unknown; resets_at?: unknown } } | null)?.detail;
  if (!d || d.code !== "spend_cap") return null;
  const cap = d.cap === "department_monthly" || d.cap === "office_daily" ? d.cap : null;
  return { blocked: true, cap, resets_at: typeof d.resets_at === "string" ? d.resets_at : null };
}

// Which sentence explains a reached cap: this month's limit, or today's.
export function spendMessageKey(s: SpendState): "spendMonthly" | "spendDaily" | null {
  if (!s.blocked) return null;
  return s.cap === "office_daily" ? "spendDaily" : "spendMonthly";
}

// How long a tool call took, as the scope writes it: "0.4 s", "12 s"; under a tenth of a second is "< 0.1 s".
export function formatSeconds(ms: number): string {
  if (ms < 100) return "< 0.1 s";
  const s = ms / 1000;
  return `${s < 10 ? s.toFixed(1) : Math.round(s)} s`;
}

// What a tool row says it read: the Odoo model and the period (or the as-of date). Plain words for the row; the full query stays in the evidence.
export function toolTarget(e: Evidence | undefined): { model: string; from: string | null; to: string | null; asOf: string | null } | null {
  if (!e) return null;
  const p = periodOf(e.params);
  const asOf = typeof e.params.as_of === "string" && /^\d{4}-\d{2}-\d{2}$/.test(e.params.as_of) ? e.params.as_of : null;
  return { model: e.source.model, from: p?.from ?? null, to: p?.to ?? null, asOf };
}
