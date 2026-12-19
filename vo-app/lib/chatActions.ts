import type { ActionState, ProposedAction } from "./chat";
import type { MissionDraft } from "./missions";
import { ROOMS } from "./officeRooms";

// The card of a mission or a reminder the chat prepared (plans/chat-actions-design.md, 2026-12-18): which state it shows, where its result
// opens, what a refused confirm means, and what the mission form starts with. Pure, so the rules are tested without a screen.

const STATES: readonly ActionState[] = ["proposed", "confirmed", "dismissed", "expired", "failed"];

// A proposal nobody answered lapses after 7 days. The server says so on a confirm (410); the card shows it already, so nobody taps a dead button.
export function shownState(a: Pick<ProposedAction, "state" | "expires_at">, now: Date = new Date()): ActionState {
  if (a.state !== "proposed") return a.state;
  const end = new Date(a.expires_at).getTime();
  return Number.isFinite(end) && end <= now.getTime() ? "expired" : "proposed";
}

// Where a confirmed card points: a mission opens in its drawer on the board; a reminder is listed under the board ("My reminders"), which has no
// address of its own. Anything that is not "M-<n>" or "R-<n>" gives no link rather than a wrong one.
export function resultOf(ref: string | null | undefined): { no: string; kind: "mission" | "reminder"; href: string } | null {
  const m = ref?.match(/^([MR])-(\d+)$/);
  if (!m) return null;
  return m[1] === "M" ? { no: m[0], kind: "mission", href: `/missions?m=${m[2]}` } : { no: m[0], kind: "reminder", href: "/missions" };
}

type Loose = Record<string, unknown>;
const obj = (v: unknown): Loose | null => (typeof v === "object" && v !== null && !Array.isArray(v) ? (v as Loose) : null);

// The server's refusals of a confirm or a dismiss: 404 not this person's proposal (or gone with its conversation), 409 already decided (a double
// tap never makes two), 410 lapsed, 403 the person's role no longer allows it, 422 a value it does not accept (a time in the past, an owner who
// cannot own missions), 503 with code "actions_off" the office switched chat actions off (VO_CHAT_ACTIONS_ENABLED, 2026-12-18). Anything else,
// another 503 included (a server that is down), is a failure to try again.
export type Refusal = "gone" | "decided" | "expired" | "notAllowed" | "invalid" | "off" | "failed";
export function refusalOf(status: number, body?: unknown): Refusal {
  if (status === 404) return "gone";
  if (status === 409) return "decided";
  if (status === 410) return "expired";
  if (status === 403) return "notAllowed";
  if (status === 422) return "invalid";
  if (status === 503 && obj(obj(body)?.detail)?.code === "actions_off") return "off";
  return "failed";
}
const isState = (v: unknown): v is ActionState => typeof v === "string" && (STATES as readonly string[]).includes(v);
const posInt = (v: unknown): number | null => (typeof v === "number" && Number.isInteger(v) && v > 0 ? v : null);

// The action as the server now has it, read from its answer wherever the answer put it: the action itself, under `action`, or in a refusal's
// `detail` (409 "already decided" carries the current state). The contract fixes the fields, not the nesting, so the card reads all of them.
// The summary is taken too when it is there: after an edit it holds the values that were really saved.
// The full card nested under `action` is read first: the server's 409 is {detail: {code, state, action: {...the card...}}}, and the flat
// `detail` has the state but not result_ref or the summary (fixed 2026-12-18 after the review: a card confirmed in another tab showed
// "Created" with no number).
function updated(before: ProposedAction, body: unknown): ProposedAction | null {
  const b = obj(body);
  if (!b) return null;
  const detail = obj(b.detail);
  for (const c of [obj(detail?.action), obj(b.action), detail, b]) {
    if (!c || !isState(c.state)) continue;
    const mission = posInt(b.mission_id) ?? posInt(c.mission_id);
    const reminder = posInt(b.reminder_id) ?? posInt(c.reminder_id);
    const made = mission ? `M-${mission}` : reminder ? `R-${reminder}` : null;
    const summary = obj(c.summary);
    return {
      ...before,
      state: c.state,
      result_ref: typeof c.result_ref === "string" ? c.result_ref : made ?? before.result_ref,
      ...(summary ? { summary: summary as ProposedAction["summary"] } : {}),
    };
  }
  return null;
}

// The card's action after the server answered a confirm or a dismiss with success. When the answer says no state (it should), the step that was
// asked for is taken as done: the server answered 2xx, so it happened.
export function afterDecision(before: ProposedAction, step: "confirm" | "dismiss", body: unknown): ProposedAction {
  return updated(before, body) ?? { ...before, state: step === "confirm" ? "confirmed" : "dismissed" };
}

// The card's action after a refusal: 410 means it lapsed; 409 carries the state somebody else (or another tab) already gave it. Other refusals
// change nothing on the card; they only show a message.
export function afterRefusal(before: ProposedAction, status: number, body: unknown): ProposedAction {
  if (status === 410) return { ...before, state: "expired" };
  if (status === 409) return updated(before, body) ?? before;
  return before;
}

// What the mission form starts with when the person edits a mission proposal before confirming it. A department the board does not know is left
// for the person to choose rather than sent back unchecked.
export function actionDraft(a: ProposedAction): MissionDraft {
  const s = a.summary;
  return {
    source: "chat",
    title: s.title,
    detail: s.details,
    department: ROOMS.find((r) => r.id === s.department)?.id,
    owner: s.owner_id ? { id: s.owner_id, name: s.owner ?? "" } : undefined,
    due_at: s.due_at,
    reference: s.reference,
    evidence_needed: s.proof_needed,
  };
}
