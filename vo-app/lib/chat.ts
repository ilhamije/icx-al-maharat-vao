export type Source = { model: string; domain: unknown[]; groupby: string[]; aggregates: string[] };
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
export type Reply = { answer: string; complete: boolean; evidence: Evidence[]; data: DataTime };
export type ChatReply = Reply & { session_id: string; title: string };
export type Turn = { role: "user" | "assistant"; content: string; reply?: Reply; error?: string };

// Conversations are private to their owner and stored on the server (plan: stored history, decided 2026-11-30). The server reads the history
// itself, so the browser sends only the new question and the session id; nothing the browser holds can plant an earlier turn.
export type SessionSummary = { id: string; title: string; created_at: string; updated_at: string; message_count: number };
export type StoredMessage = {
  role: "user" | "assistant";
  content: string;
  reply: { evidence: Evidence[]; complete: boolean; data: DataTime } | null;
  at: string;
};
export type SessionDetail = SessionSummary & { messages: StoredMessage[] };

// A stored conversation as the screen's turns. An assistant message without its stored figures is shown as plain text.
export function turnsFrom(messages: StoredMessage[]): Turn[] {
  return messages.map((m) =>
    m.role === "assistant" && m.reply
      ? { role: "assistant", content: m.content, reply: { answer: m.content, complete: m.reply.complete, evidence: m.reply.evidence, data: m.reply.data } }
      : { role: m.role, content: m.content },
  );
}

// The text in the conversation menu. A conversation that has no question yet has no title.
export function sessionLabel(s: SessionSummary, untitled: string): string {
  return s.title.trim() || untitled;
}

// The columns of an evidence table, in the order the rows list them (the group column first).
export function columnsOf(rows: Record<string, string | number>[]): string[] {
  const seen: string[] = [];
  for (const r of rows) for (const k of Object.keys(r)) if (!seen.includes(k)) seen.push(k);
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
export type GroupKind = "all" | "nopartner" | "month" | "text";
export function groupKind(value: string | number, by: string | undefined): GroupKind {
  if (value === "all") return "all";
  if (value === "(no partner)") return "nopartner";
  if (by === "month" && typeof value === "string" && /^\d{4}-\d{2}$/.test(value)) return "month";
  return "text"; // a customer, a supplier, anything else: shown exactly as it came
}

// The query as the plain text a person can read and copy.
export function sourceText(s: Source): string {
  return `${s.model}\nfilter: ${JSON.stringify(s.domain)}\ngroup by: ${s.groupby.join(", ") || "-"}\nsum: ${s.aggregates.join(", ")}`;
}

// Which note to show above an answer: a stale copy is a warning, an unchecked one is a hint, a proven one shows its time.
export function dataNote(d: DataTime): "stale" | "unproven" | "asOf" | null {
  if (d.state === "stale") return "stale";
  if (d.state === "unproven") return "unproven";
  return d.state === "ok" && d.data_time ? "asOf" : null;
}
