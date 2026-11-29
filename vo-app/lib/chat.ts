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
export type ChatReply = { answer: string; complete: boolean; evidence: Evidence[]; data: DataTime };
export type Turn = { role: "user" | "assistant"; content: string; reply?: ChatReply; error?: string };

// What goes back to the server: plain text only. The evidence stays in the browser, so it can never be replayed as a fake result.
export function historyFor(turns: Turn[]): { role: string; content: string }[] {
  return turns.filter((t) => !t.error && t.content.trim()).map((t) => ({ role: t.role, content: t.content }));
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
