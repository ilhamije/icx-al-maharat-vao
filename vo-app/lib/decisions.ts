import { TIME_ZONE } from "./format";
import { messageTitle, type Message } from "./messenger";

// The decision log (SOW S06, "who decided what, when"; 2026-12-19): vo-api app/routers/decisions.py.
export type Person = { id: string; name: string };
export type Decision = {
  id: number;
  text: string;
  decided_by: Person;
  decided_on: string; // YYYY-MM-DD, the office's day (Riyadh)
  standing: boolean; // a standing rule: it holds until withdrawn, for every case like it
  context: string | null;
  mission: { id: number; title: string } | null;
  message: { id: number; conversation_id: number; parent_id: number | null } | null;
  recorded_by: string;
  recorded_at: string;
  withdrawn: { at: string; by: string; reason: string } | null;
};
export type Log = { items: Decision[]; people: Person[]; today: string; truncated: boolean };
export type DecisionDraft = { text?: string; decided_by?: string; decided_on?: string; context?: string; mission_id?: number; message_id?: number };

export const TEXT_MAX = 500;
export const CONTEXT_MAX = 120;
export const DECISIONS_EVENT = "vo:decisions-changed";
export const decisionNo = (id: number): string => `D-${id}`;

export type Show = "holding" | "standing" | "withdrawn" | "all";
export type Filters = { q: string; show: Show; by: string };
export const NO_FILTERS: Filters = { q: "", show: "holding", by: "" };

// The log as the screen shows it: what still holds by default; a search finds the text, the context, the number (D-12) and the mission.
export function filterDecisions(items: readonly Decision[], f: Filters): Decision[] {
  const q = f.q.trim().toLowerCase();
  const no = /^d-?(\d+)$/.exec(q)?.[1]; // "D-12" is that decision only, not every text with a 12 in it
  return items.filter((d) => {
    if (f.show === "holding" && d.withdrawn) return false;
    if (f.show === "standing" && (!d.standing || d.withdrawn)) return false;
    if (f.show === "withdrawn" && !d.withdrawn) return false;
    if (f.by && d.decided_by.id !== f.by) return false;
    if (!q) return true;
    if (no !== undefined) return String(d.id) === no;
    return [d.text, d.context ?? "", d.mission?.title ?? "", d.mission ? `m-${d.mission.id}` : ""].some((s) => s.toLowerCase().includes(q));
  });
}

// The office's day (Riyadh) of a moment, as YYYY-MM-DD: the date a decision taken in a message carries.
export function officeDay(iso: string | Date, timeZone = TIME_ZONE): string {
  const d = typeof iso === "string" ? new Date(iso) : iso;
  return new Intl.DateTimeFormat("en-CA", { timeZone, year: "numeric", month: "2-digit", day: "2-digit" }).format(d);
}

// A decision taken in a messenger message: its words (the whole message when it fits, else its first sentence), whoever wrote it as the one
// who decided, the day it was written. The person recording it reads it and changes what is not right: the author may only have passed it on.
export function decisionDraftOf(x: Message): DecisionDraft {
  const body = x.body.trim();
  return { text: body.length <= TEXT_MAX ? body : messageTitle(body), decided_by: x.author.id, decided_on: officeDay(x.created_at), message_id: x.id };
}
