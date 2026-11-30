import { fill } from "./findings";
import type { Messages } from "./i18n";
import type { AgentId, Doc, Entry, EntryParams, QItem } from "./officeSim";

export type SimText = Messages["office"]["sim"];

// Numbers use Latin digits in both languages (the rest of the app does too).
export const money = (n: number): string => n.toLocaleString("en-US");

const cust = (s: SimText, i: number | undefined): string => s.customers[(i ?? 0) % s.customers.length];

export function docLabel(s: SimText, kind: AgentId, p: EntryParams): string {
  return fill(s.label[kind], { amt: money(p.amt ?? 0), cust: cust(s, p.cust) });
}

export function docShort(s: SimText, d: Pick<Doc, "kind" | "amt">): string {
  return fill(s.short[d.kind], { amt: money(d.amt) });
}

function vars(s: SimText, p: EntryParams): Record<string, string | number> {
  return { amt: money(p.amt ?? 0), paid: money((p.amt ?? 0) - 50), cust: cust(s, p.cust), inv: p.inv ?? "", n: p.n ?? 0, dy: p.dy ?? 0,
    what: p.what ? (s.kinds as Record<string, string>)[p.what]?.toLowerCase() ?? p.what : "" };
}

// One line of the audit wall, in the language of the page. The same entry can be shown in either language.
export function entryText(s: SimText, e: Pick<Entry, "code" | "p">): string {
  const kind = e.p.kind ?? "slip";
  const v = vars(s, e.p);
  switch (e.code) {
    case "reading":
      return fill(s.entries.reading, { label: docLabel(s, kind, e.p) });
    case "detail":
      return fill(s.readDetail[kind], v);
    case "post":
    case "appr":
    case "exc": {
      const key = `${e.code}_${kind}` as keyof SimText["entries"];
      return fill(s.entries[key] ?? s.entries.reading, v);
    }
    default:
      return fill(s.entries[e.code], v);
  }
}

export function queueNote(s: SimText, q: QItem): string {
  const v = vars(s, { amt: q.amt, cust: q.cust, inv: q.inv, n: q.n, dy: q.dy });
  if (q.type === "exc") return fill(q.from === "slip" ? s.notes.exc_slip : s.notes.exc_recon, v);
  return fill(s.notes[q.kind === "payment" ? "payment" : q.kind === "statement" ? "statement" : "reminder"], v);
}

export function queueTitle(s: SimText, q: QItem): string {
  const who = cust(s, q.cust);
  if (q.kind === "payment" || q.kind === "exception") return `${money(q.amt)} · ${who}`;
  return `${s.kinds[q.kind]} · ${who}`;
}
