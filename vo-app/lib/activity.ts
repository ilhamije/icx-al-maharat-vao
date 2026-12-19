import type { Lang } from "./i18n";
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
  demo?: boolean; // a demo instance: the Office page may offer sample activity, marked as such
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
  analytics: { x: 450, y: 170 },
  orchestrator: { x: 640, y: 170 },
  review: { x: 830, y: 170 },
  // the routines' runner (2026-12-18): on the second row, left of the line from the mirror down to the specialist agents; no connector, since it
  // only reads what the briefing reads and leaves reports in the app
  scheduler: { x: 215, y: 170 },
};
// The seven specialist agents are drawn as chips in one box. Which of them is built is not decided here: the API says (see roster.ts).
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
// Connectors that are not a straight line, as right-angled routes (in left-to-right coordinates). The two nodes below the pipeline sit to the right of
// the mirror, so the lines to the specialist agents run down a free corridor on the left of them instead of crossing the drawing diagonally.
// A route is written from the first node to the second; travelling the other way uses it reversed.
export const ROUTES: Record<string, [number, number][]> = {
  "mirror>analyst": [[435, 96], [435, 262], [87, 262], [87, 329]],
  "mirror>analytics": [[525, 96], [525, 170]],
  "orchestrator>specialists": [[715, 226], [715, 272], [500, 272], [500, 285]],
};


// Right-to-left pages read the map from the right: the flow (source, worker, mirror, proof) then runs from right to left. `mirror` flips every
// x about the middle of the drawing. The text is not flipped, only where it sits.
export const mirrorX = (x: number, mirror: boolean, width: number = MAP.width): number => (mirror ? width - x : x);
// The left edge of a box that starts at x and is w wide, once mirrored.
export const mirrorLeft = (x: number, w: number, mirror: boolean, width: number = MAP.width): number => (mirror ? width - (x + w) : x);

export function center(key: string, mirror = false): { x: number; y: number } {
  let c: { x: number; y: number };
  if (key === "specialists") c = { x: CLUSTER.x + CLUSTER.w / 2, y: CLUSTER.y };
  else {
    const chip = (SPECIALISTS as readonly string[]).indexOf(key);
    if (chip >= 0) c = { x: chipPos(chip).x + CHIP.w / 2, y: chipPos(chip).y + CHIP.h / 2 };
    else {
      const b = BOX[key];
      c = { x: b.x + MAP.nodeW / 2, y: b.y + MAP.nodeH / 2 };
    }
  }
  return { x: mirrorX(c.x, mirror), y: c.y };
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

// The points a connector passes through: its own route if it has one, otherwise a straight line between the two centres. Left-to-right coordinates.
export function edgePoints(from: string, to: string): [number, number][] {
  const own = ROUTES[`${from}>${to}`];
  if (own) return own;
  const back = ROUTES[`${to}>${from}`];
  if (back) return [...back].reverse();
  const a = center(from);
  const b = center(to);
  return [[a.x, a.y], [b.x, b.y]];
}

// A dot travels along the same connectors that are drawn, so it never cuts across the drawing either.
export function pathFor(route: string[], mirror = false): string {
  const pts: [number, number][] = [];
  if (route.length === 1) {
    const c = center(route[0]);
    pts.push([c.x, c.y]);
  }
  for (let i = 0; i + 1 < route.length; i++) {
    for (const p of edgePoints(route[i], route[i + 1])) {
      const last = pts[pts.length - 1];
      if (!last || last[0] !== p[0] || last[1] !== p[1]) pts.push(p);
    }
  }
  return pts.map(([x, y], i) => `${i === 0 ? "M" : "L"} ${mirrorX(x, mirror)} ${y}`).join(" ");
}

// "Planned" (not built, drawn dashed, never lit) and "Not running" (built, but switched off or silent) are different things: the first is a promise,
// the second is a problem. The words and the look keep them apart.
export function isPlanned(state: NodeState): boolean {
  return state === "not_built";
}

// An example event for an empty page: only ever offered, never played on its own, and always called an example.
export const EXAMPLE_ROUTE = ["source", "worker", "mirror"];
export const showExampleOffer = (events: readonly unknown[]): boolean => events.length === 0;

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

export function formatClock(iso: string | null, lang: Lang = "en"): string {
  return formatDateTime(iso, lang);
}
