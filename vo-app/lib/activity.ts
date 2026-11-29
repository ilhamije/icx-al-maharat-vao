import { formatDateTime } from "./format";

// The Agent activity screen: types, the map layout and the rules for what is animated.
// Nothing here invents activity: the map lights only what GET /activity reports, and an animation plays only for an event that arrived
// after the page was opened (never for the history that was already there).

export type NodeState = "running" | "ok" | "attention" | "quiet" | "off" | "not_built";

export type ActivityNode = { key: string; built: boolean; state: NodeState; last_at: string | null; count: number };
export type ActivityEvent = {
  process?: string | null;
  id: string;
  at: string;
  node: string;
  type: string;
  result: string; // ok | partial | failed | running | info
  detail: Record<string, unknown> | null;
};
export type Attention = { key: string; count: number | null; path: string };
export type Activity = {
  generated_at: string;
  window_hours: number;
  detail: boolean;
  running: boolean;
  nodes: ActivityNode[];
  events: ActivityEvent[];
  attention: Attention[];
};

// The map, in its own coordinates. Specialists are drawn as chips inside one box, since there are seven of them.
export const MAP = { width: 1000, height: 400, nodeW: 150, nodeH: 56 };
export const BOX: Record<string, { x: number; y: number }> = {
  source: { x: 10, y: 40 },
  worker: { x: 215, y: 40 },
  mirror: { x: 420, y: 40 },
  proof: { x: 625, y: 40 },
  audit: { x: 830, y: 40 },
  analytics: { x: 420, y: 170 },
  orchestrator: { x: 625, y: 170 },
  review: { x: 830, y: 170 },
};
export const SPECIALISTS = ["analyst", "auditor", "fraud_watch", "compliance", "advisor", "bookkeeper", "visualiser"] as const;
export const CLUSTER = { x: 10, y: 285, w: 980, h: 100 };
export const CHIP = { w: 126, h: 40, gap: 12 };

export function chipPos(i: number): { x: number; y: number } {
  return { x: CLUSTER.x + 14 + i * (CHIP.w + CHIP.gap), y: CLUSTER.y + 44 };
}

// (from, to) pairs of the map. Edges to or from something not built are drawn dashed and never animated.
export const EDGES: [string, string][] = [
  ["source", "worker"],
  ["worker", "mirror"],
  ["mirror", "proof"],
  ["proof", "audit"],
  ["mirror", "analyst"], // the chat reads the mirror directly: there is no analytics database yet
  ["mirror", "analytics"],
  ["analytics", "orchestrator"],
  ["orchestrator", "specialists"],
  ["orchestrator", "review"],
];
export const BUILT_NODES = new Set(["source", "worker", "mirror", "proof", "audit", "review", "analyst"]); // analyst = the chat (2026-11-29)

export function center(key: string): { x: number; y: number } {
  if (key === "specialists") return { x: CLUSTER.x + CLUSTER.w / 2, y: CLUSTER.y };
  const chip = (SPECIALISTS as readonly string[]).indexOf(key);
  if (chip >= 0) return { x: chipPos(chip).x + CHIP.w / 2, y: chipPos(chip).y + CHIP.h / 2 };
  const b = BOX[key];
  return { x: b.x + MAP.nodeW / 2, y: b.y + MAP.nodeH / 2 };
}

// Where an event travels. One node = a ripple there; two or more = a packet along the route.
export function routeFor(e: Pick<ActivityEvent, "type" | "node">): string[] {
  switch (e.type) {
    case "sync_run":
      return ["source", "worker", "mirror"];
    case "sync_proof":
      return ["mirror", "proof"];
    case "question_asked":
    case "question_failed":
      return ["mirror", "analyst"]; // a question reads the mirror and the analyst answers
    default:
      return [e.node];
  }
}

export function pathFor(route: string[]): string {
  return route.map((k, i) => `${i === 0 ? "M" : "L"} ${center(k).x} ${center(k).y}`).join(" ");
}

export type Fx = { id: string; route: string[]; tone: "ok" | "failed" | "info" };

export function toneOf(result: string): Fx["tone"] {
  if (result === "ok") return "ok";
  if (result === "failed" || result === "partial") return "failed";
  return "info"; // "running", "info" and any word we do not know: neutral, never green
}

const MAX_PER_POLL = 6;

// The events to animate now. The first poll only records what is already there. Later polls return the unseen events, oldest first,
// at most a handful, so a long gap does not turn into a burst.
export function newEvents(seen: Set<string>, events: ActivityEvent[], first: boolean): ActivityEvent[] {
  const fresh = events.filter((e) => !seen.has(e.id));
  for (const e of events) seen.add(e.id);
  if (first) return [];
  return fresh.slice(0, MAX_PER_POLL).reverse();
}

// The edges that "march" while a sync is running.
export function liveEdges(running: boolean): Set<string> {
  return running ? new Set(["source>worker", "worker>mirror"]) : new Set();
}

export function stateRank(s: NodeState): number {
  return ["attention", "running", "ok", "quiet", "off", "not_built"].indexOf(s);
}

export function formatClock(iso: string | null): string {
  return formatDateTime(iso, "en");
}
