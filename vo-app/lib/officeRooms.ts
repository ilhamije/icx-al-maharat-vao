import type { ActivityNode, Attention, NodeState } from "./activity";
import { canOpen } from "./screens";
import type { CardStatus } from "./officeState";

// The floor of the Office: the 19 departments of the scope of work (Al-Maharat-Virtual-Office-Scope-of-Work_december.html, section 05), in its
// five wings and its order. A room is lit only by the real pieces of the system that serve it today (GET /activity nodes); a room with no
// built piece is "planned" and never looks busy. Which pieces serve which room is decided here (2026-12-14), from what each piece does:
//  - Strategy & BI: the Analyst (Ask the Accountant answers from fixed, proven metrics: the read-only start of that department);
//  - Audit & Compliance (Odoo Guardian): the review of findings and the audit log;
//  - IT & Odoo Steward: the sync worker, the mirror and the proof (platform health: is the copy of Odoo complete and equal to the source);
//  - Mission Office: the scheduler, which runs the approved routines on their days and times (plans/routines-design.md, 2026-12-18).
// Every other room has no piece yet. When the API lists a new piece, it is added to its room here; a piece in no room still shows on the
// System activity page (/activity), so nothing built is ever hidden.

export type Wing = "cmd" | "rev" | "sup" | "fin" | "plat";
export type RoomId =
  | "exec" | "sec" | "bi"
  | "sales" | "care" | "coll" | "mkt" | "content"
  | "proc" | "imp" | "inv" | "del"
  | "acct" | "audit" | "treas"
  | "hr" | "legal" | "it" | "pmo";

export const WINGS: readonly Wing[] = ["cmd", "rev", "sup", "fin", "plat"];

// icon: the scope of work's own icon for the department (components/Icon.tsx)
export const ROOMS: readonly { id: RoomId; wing: Wing; icon: string; pieces: readonly string[] }[] = [
  { id: "exec", icon: "briefcase", wing: "cmd", pieces: [] },
  { id: "sec", icon: "pen", wing: "cmd", pieces: [] },
  { id: "bi", icon: "chart", wing: "cmd", pieces: ["analyst"] },
  { id: "sales", icon: "tag", wing: "rev", pieces: [] },
  { id: "care", icon: "headset", wing: "rev", pieces: [] },
  { id: "coll", icon: "coin", wing: "rev", pieces: [] },
  { id: "mkt", icon: "megaphone", wing: "rev", pieces: [] },
  { id: "content", icon: "pen", wing: "rev", pieces: [] },
  { id: "proc", icon: "cart", wing: "sup", pieces: [] },
  { id: "imp", icon: "ship", wing: "sup", pieces: [] },
  { id: "inv", icon: "warehouse", wing: "sup", pieces: [] },
  { id: "del", icon: "truck", wing: "sup", pieces: [] },
  { id: "acct", icon: "file", wing: "fin", pieces: [] },
  { id: "audit", icon: "shield", wing: "fin", pieces: ["review", "audit"] },
  { id: "treas", icon: "cash", wing: "fin", pieces: [] },
  { id: "hr", icon: "users", wing: "plat", pieces: [] },
  { id: "legal", icon: "scale", wing: "plat", pieces: [] },
  { id: "it", icon: "server", wing: "plat", pieces: ["worker", "mirror", "proof"] },
  { id: "pmo", icon: "board", wing: "plat", pieces: ["scheduler"] },
];

export type Room = {
  id: RoomId;
  wing: Wing;
  icon: string;
  status: CardStatus; // the most pressing state of its built pieces; "planned" when none is built
  built: string[]; // the built pieces that serve it, in the API's order
  lastAt: string | null; // the newest event of those pieces
  count: number; // their events in the window
};

const STATUS: Record<NodeState, CardStatus> = {
  running: "working",
  attention: "attention",
  ok: "ok",
  quiet: "quiet",
  off: "off",
  not_built: "planned",
};
// What a room shows when its pieces differ: a problem first, then work going on, then the calm states.
const RANK: CardStatus[] = ["attention", "working", "ok", "quiet", "off", "planned"];

export function roomCards(nodes: readonly ActivityNode[]): Room[] {
  return ROOMS.map((r) => {
    const mine = nodes.filter((n) => n.built && r.pieces.includes(n.key));
    const status = mine.length === 0
      ? "planned"
      : mine.map((n) => STATUS[n.state] ?? "quiet").sort((a, b) => RANK.indexOf(a) - RANK.indexOf(b))[0];
    const lastAt = mine.map((n) => n.last_at).filter((x): x is string => !!x).sort().pop() ?? null;
    return { id: r.id, wing: r.wing, icon: r.icon, status, built: mine.map((n) => n.key), lastAt, count: mine.reduce((s, n) => s + n.count, 0) };
  });
}

// The room a piece of the system serves (for the live feed: "IT & Odoo Steward: the copy of Odoo ran"). null for a piece in no room.
export function roomOf(pieceKey: string): { id: RoomId; wing: Wing } | null {
  const r = ROOMS.find((x) => x.pieces.includes(pieceKey));
  return r ? { id: r.id, wing: r.wing } : null;
}

// "Good morning" and so on, by the hour in the viewer's own time zone (times are shown in the user's zone, decided 2026-12-03).
export type DayPart = "morning" | "afternoon" | "evening";
export function dayPart(now: Date): DayPart {
  const h = now.getHours();
  return h >= 5 && h < 12 ? "morning" : h >= 12 && h < 17 ? "afternoon" : "evening";
}

// The first word of a full name, for the greeting; the e-mail's name part when there is no name.
export function firstName(fullName: string, email: string): string {
  return fullName.trim().split(/\s+/)[0] || email.split("@")[0] || "";
}

// "Needs you": the attention items this person can act on. A waiting finding opens My queue for someone who decides findings, else the findings
// list; anything the role cannot open is left out. The count is the number of things (a finding count counts each finding; an item without a
// count, such as "the copy is out of date", counts as one).
export function needsYou(attention: readonly Attention[], caps: readonly string[]): Attention[] {
  const openPath = caps.includes("decide_findings") ? "/review" : "/alerts";
  return attention.map((x) => (x.key === "review_open" ? { ...x, path: openPath } : x)).filter((x) => canOpen(caps, x.path));
}
export const needsCount = (items: readonly Attention[]): number => items.reduce((s, x) => s + (x.count ?? 1), 0);
