import type { ActivityEvent } from "./activity";

// Small shared states of the Office (scope of work, S01). What lights a room is in officeRooms.ts; this file holds the words both sides use.
// (Until 2026-12-14 this was officeAgents.ts, with the agent cards of the earlier Office design; the cards went with that design.)

// How a room or a piece reads at a glance. "planned" is a piece the backend lists as not built: it never looks busy.
export type CardStatus = "working" | "attention" | "ok" | "quiet" | "off" | "planned";

// The recent events of one piece, newest first (the API sends them newest first already).
export const eventsOf = (events: readonly ActivityEvent[], key: string, max = 8): ActivityEvent[] => events.filter((e) => e.node === key).slice(0, max);

// The sync state the labels use. The API says no_data | unproven | ok | stale.
export type SyncView = "fresh" | "unproven" | "stale" | "never";
export function syncView(state: string | null | undefined): SyncView | null {
  switch (state) {
    case "ok": return "fresh";
    case "unproven": return "unproven";
    case "stale": return "stale";
    case "no_data": return "never";
    default: return null; // not read yet, or the read failed: say nothing rather than claim a state
  }
}
