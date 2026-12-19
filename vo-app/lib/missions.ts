import { ROOMS, type RoomId, type Wing } from "./officeRooms";

// GET /missions and friends (vo-api app/routers/missions.py), the mission engine of the scope's section 07.
export type MissionStatus = "inbox" | "planned" | "in_progress" | "waiting" | "in_review" | "done" | "cancelled";
// The columns of the board, in the scope's order. Cancelled is no column: it is in the list view.
export const COLUMNS: readonly MissionStatus[] = ["inbox", "planned", "in_progress", "waiting", "in_review", "done"];
export const STATUSES: readonly MissionStatus[] = [...COLUMNS, "cancelled"];
// How much of the time is used (the scope's ladder): half at 50 percent, overdue at 100, escalated at 200. Worked out by the API.
export type Clock = "none" | "ok" | "half" | "overdue" | "escalated";
export type Person = { id: string; name: string };
// Where a mission came from. "routine": opened by a routine by itself (the collections follow-up, plans/routines-design.md, 2026-12-18); the
// API sends it but never takes it from a person (MissionIn has no "routine": a person cannot post one).
// "message": made from a messenger message (migration 0019, 2026-12-19).
export const SOURCES = ["manual", "chat", "finding", "routine", "message"] as const;
export type MissionSource = (typeof SOURCES)[number];
export type Mission = {
  id: number;
  title: string;
  department: string;
  status: MissionStatus;
  blocked_reason: string | null;
  owner: Person | null;
  source: MissionSource;
  // the routine that opened it (migration 0018 missions.schedule_id; null for any other source, and once that routine is deleted)
  schedule_id?: number | null;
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
  // the messenger message it was made from: ids only (the conversation is for its members); null once the retention purge deleted it
  message?: { id: number; conversation_id: number; parent_id: number | null } | null;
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
  source?: Exclude<MissionSource, "routine">; // what a person may post (the API refuses "routine" with 422)
  finding_id?: string;
  message_id?: number; // source "message"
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
// The routine that opened a mission ("R-<id>" in its drawer), or null: only a mission whose source is "routine" and whose routine still exists.
export function routineOf(m: Pick<Mission, "source" | "schedule_id">): number | null {
  const id = m.schedule_id;
  return m.source === "routine" && typeof id === "number" && Number.isInteger(id) && id > 0 ? id : null;
}
export const isClosed = (s: MissionStatus): boolean => s === "done" || s === "cancelled";
// Moving a closed routine mission back to an open column. The API refuses it (409) while the routine has opened a newer follow-up for the same
// customer, since only one may be open (plans/routines-design.md, change 2, 2026-12-18), so its refusal is worded for that too.
export function reopensRoutine(m: Pick<Mission, "source" | "status">, to: MissionStatus): boolean {
  return m.source === "routine" && isClosed(m.status) && !isClosed(to);
}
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

// The "By person" view (the brief: "for each person I want to see what his tasks are", SOW R08): one group per owner, worked out from the
// missions already filtered. An owner who is no longer in `people` (switched off, or a role without missions) still gets a group, so no mission
// is hidden. The most pressing person comes first (most overdue, then most open, then by name); missions without an owner come last.
export type PersonGroup = {
  person: Person | null; // null: no owner yet
  open: Mission[]; // overdue first, then the nearest due date, then no due date
  closed: Mission[]; // done or cancelled in the board's window, newest first
  late: number;
  waiting: number;
  blocked: number;
};
const CLOCK_RANK: Record<Clock, number> = { escalated: 0, overdue: 1, half: 2, ok: 3, none: 3 };
const time = (iso: string | null): number => (iso ? new Date(iso).getTime() : Number.POSITIVE_INFINITY);

export function byPerson(items: readonly Mission[], people: readonly Person[]): { groups: PersonGroup[]; idle: Person[] } {
  const by = new Map<string, { person: Person | null; items: Mission[] }>();
  for (const x of items) {
    const key = x.owner ? `p:${x.owner.id}` : "none";
    const g = by.get(key) ?? { person: x.owner, items: [] };
    g.items.push(x);
    by.set(key, g);
  }
  const groups = [...by.values()].map(({ person, items: own }): PersonGroup => {
    const open = own.filter((x) => !isClosed(x.status)).sort((a, b) =>
      CLOCK_RANK[a.clock] - CLOCK_RANK[b.clock] || time(a.due_at) - time(b.due_at) || a.id - b.id);
    const closed = own.filter((x) => isClosed(x.status)).sort((a, b) => time(b.closed_at) - time(a.closed_at) || b.id - a.id);
    return {
      person, open, closed,
      late: open.filter((x) => isLate(x.clock)).length,
      waiting: open.filter((x) => x.status === "waiting").length,
      blocked: open.filter((x) => x.blocked_reason !== null).length,
    };
  });
  groups.sort((a, b) =>
    Number(a.person === null) - Number(b.person === null) || b.late - a.late || b.open.length - a.open.length ||
    (a.person?.name ?? "").localeCompare(b.person?.name ?? ""));
  const busy = new Set(groups.filter((g) => g.open.length > 0).map((g) => g.person?.id));
  return { groups: groups.filter((g) => g.open.length > 0 || g.closed.length > 0), idle: people.filter((p) => !busy.has(p.id)) };
}
