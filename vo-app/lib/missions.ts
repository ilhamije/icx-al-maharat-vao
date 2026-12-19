import { ROOMS, type RoomId, type Wing } from "./officeRooms";

// GET /missions and friends (vo-api app/routers/missions.py), the mission engine of the scope's section 07.
export type MissionStatus = "inbox" | "planned" | "in_progress" | "waiting" | "in_review" | "done" | "cancelled";
// The columns of the board, in the scope's order. Cancelled is no column: it is in the list view.
export const COLUMNS: readonly MissionStatus[] = ["inbox", "planned", "in_progress", "waiting", "in_review", "done"];
export const STATUSES: readonly MissionStatus[] = [...COLUMNS, "cancelled"];
// How much of the time is used (the scope's ladder): half at 50 percent, overdue at 100, escalated at 200. Worked out by the API.
export type Clock = "none" | "ok" | "half" | "overdue" | "escalated";
export type Person = { id: string; name: string };
export type Mission = {
  id: number;
  title: string;
  department: string;
  status: MissionStatus;
  blocked_reason: string | null;
  owner: Person | null;
  source: "manual" | "chat" | "finding";
  reference: string | null;
  due_at: string | null;
  clock: Clock;
  created_at: string;
  closed_at: string | null;
};
export type MissionEvent = { at: string; by: string; kind: string; from_status: MissionStatus | null; to_status: MissionStatus | null; text: string | null };
export type MissionDetail = Mission & {
  detail: string | null;
  evidence_needed: string | null;
  evidence: string | null;
  finding_id: string | null;
  created_by: string;
  events: MissionEvent[];
};
export type Board = { items: Mission[]; people: Person[]; closed_days: number; truncated: boolean };
export type Reminder = { id: number; text: string; due_at: string; due: boolean; mission_id: number | null };
export type Needs = { missions: Mission[]; reminders: Reminder[] };

// What a new mission starts with when it comes from somewhere else (a chat answer, a finding, a mission the chat prepared). The owner comes with
// the name, so the form can show the person before it has read the list of people who may own missions.
export type MissionDraft = {
  title?: string;
  detail?: string;
  department?: RoomId;
  source?: Mission["source"];
  finding_id?: string;
  reference?: string;
  owner?: Person;
  due_at?: string;
  evidence_needed?: string;
};
// What the mission form sends (POST /missions, PATCH /missions/{id}, and the edits of a chat proposal's confirm).
export type MissionValues = {
  title: string;
  department: string;
  owner_id: string | null;
  due_at: string | null;
  detail: string;
  reference: string;
  evidence_needed: string;
};

export const TITLE_MAX = 200;
// Fired on the window when a mission or a reminder was made somewhere else (a confirmed chat proposal, 2026-12-18): the board and the Office's
// "Needs you" read theirs again at once instead of at their next poll.
export const MISSIONS_EVENT = "vo:missions-changed";
export const missionNo = (id: number): string => `M-${id}`;
export const isClosed = (s: MissionStatus): boolean => s === "done" || s === "cancelled";
export const isLate = (c: Clock): boolean => c === "overdue" || c === "escalated";
export const wingOf = (department: string): Wing => ROOMS.find((r) => r.id === department)?.wing ?? "plat";

// What a move must bring with it: the scope's "Done requires the evidence" and "Cancelled (with who and why)".
export function moveNeeds(to: MissionStatus): "evidence" | "reason" | null {
  return to === "done" ? "evidence" : to === "cancelled" ? "reason" : null;
}

// owner: "" everyone, "none" nobody yet, else a person's id.
export type Filters = { q: string; department: string; owner: string; late: boolean };
export const NO_FILTERS: Filters = { q: "", department: "", owner: "", late: false };
export const filtering = (f: Filters): boolean => f.q.trim() !== "" || f.department !== "" || f.owner !== "" || f.late;

export function filterMissions(items: readonly Mission[], f: Filters): Mission[] {
  const q = f.q.trim().toLocaleLowerCase();
  return items.filter((m) =>
    (!f.department || m.department === f.department) &&
    (!f.owner || (f.owner === "none" ? m.owner === null : m.owner?.id === f.owner)) &&
    (!f.late || isLate(m.clock)) &&
    (!q || [m.title, m.reference ?? "", missionNo(m.id)].some((s) => s.toLocaleLowerCase().includes(q))),
  );
}

// The board's counts: open missions, and how many of them are late, blocked or wait for a person.
export function tally(items: readonly Mission[]) {
  const open = items.filter((m) => !isClosed(m.status));
  return {
    open: open.length,
    late: open.filter((m) => isLate(m.clock)).length,
    blocked: open.filter((m) => m.blocked_reason !== null).length,
    waiting: open.filter((m) => m.status === "waiting").length,
  };
}

// A <input type="datetime-local"> holds a wall-clock time without a zone: the viewer's own. The API gets and gives exact moments.
export function toLocalInput(iso: string | null): string {
  if (!iso) return "";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  const p = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}T${p(d.getHours())}:${p(d.getMinutes())}`;
}
export function fromLocalInput(v: string): string | null {
  if (!v) return null;
  const d = new Date(v);
  return Number.isNaN(d.getTime()) ? null : d.toISOString();
}

// A question or a finding's title as a mission's title: one line, cut at a word.
export function titleFrom(text: string): string {
  const one = text.replace(/\s+/g, " ").trim();
  if (one.length <= TITLE_MAX) return one;
  const cut = one.slice(0, TITLE_MAX - 1);
  return `${cut.slice(0, cut.lastIndexOf(" ") > 100 ? cut.lastIndexOf(" ") : cut.length)}…`;
}
