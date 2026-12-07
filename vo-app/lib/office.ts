import { EDGES, type ActivityEvent } from "./activity";

// The Office page: the floor (a picture of what the system really did) next to the chat and the queue of things that need a person.
// Rule carried over from Agent activity: every moving dot is an event that happened. The one exception is SAMPLE activity, offered only on a
// demo instance (the API says so), drawn with a "sample" mark everywhere, and never mixed up with a real event.

export type OfficeMode = "floor" | "list";
// The saved choice belongs to a person, not to a browser: two people on one computer do not overwrite each other.
export const modeKey = (userId: string): string => `vo_office_mode:${userId}`;
export const MIN_FLOOR_WIDTH = 1230; // the drawing is 1000 units wide: below this window width its 13-unit text would print under 12 px, so the List is shown instead

export function parseMode(v: string | null | undefined): OfficeMode | null {
  return v === "list" || v === "floor" ? v : null;
}

// Who starts where. Someone who decides findings works the queue every day, so the List is their start (2026-11-30); the others, who look in to
// see how the office is doing, start on the floor. A choice they made themselves always wins over this.
export function defaultModeFor(capabilities: readonly string[]): OfficeMode {
  return capabilities.includes("decide_findings") ? "list" : "floor";
}

// What is actually shown: the floor only when there is room for it.
export function effectiveMode(mode: OfficeMode, wideEnough: boolean): OfficeMode {
  return wideEnough ? mode : "list";
}

export type Shape = "circle" | "square" | "triangle" | "diamond";
export type Place = { x: number; y: number; shape: Shape; agent: boolean };

export const FLOOR = { width: 1000, height: 540 };

// Only the pieces that are built have a place that can light up. `agent` = it does work on its own and gets a face (the others are places).
export const PLACES: Record<string, Place> = {
  source: { x: 110, y: 95, shape: "square", agent: false },
  worker: { x: 320, y: 95, shape: "circle", agent: true },
  mirror: { x: 530, y: 95, shape: "square", agent: false },
  proof: { x: 740, y: 95, shape: "triangle", agent: true },
  analyst: { x: 320, y: 250, shape: "diamond", agent: true },
  review: { x: 530, y: 250, shape: "circle", agent: true },
  audit: { x: 740, y: 250, shape: "square", agent: false },
};

// What the floor draws, worked out from what the API says is built (never from a list kept here):
//  lit   = built pieces that have a place on the floor, drawn as agents or places that can light up;
//  extra = built pieces the floor has no place for yet (a new agent): drawn as small chips that DO show their state, so a new piece is never hidden;
//  dim   = pieces that are not built: drawn dim and dashed, never lit (same rule as the activity map).
export const DIM_ROW_MAX = 8; // how many chips the bottom row has room for
export function floorRows(nodes: readonly { key: string; built: boolean }[]): { lit: string[]; extra: string[]; dim: string[] } {
  const lit = Object.keys(PLACES).filter((k) => nodes.some((n) => n.key === k && n.built));
  const extra = nodes.filter((n) => n.built && !(n.key in PLACES)).map((n) => n.key);
  const dim = nodes.filter((n) => !n.built).map((n) => n.key);
  return { lit, extra, dim };
}
export const WALL = { x: 20, y: 400, w: 960, h: 125, lines: 4 };

// Right-to-left pages read the floor from the right, so everything is placed mirrored about the middle (the text itself is not flipped).
export const floorX = (x: number, mirror: boolean): number => (mirror ? FLOOR.width - x : x);
export const floorLeft = (x: number, w: number, mirror: boolean): number => (mirror ? FLOOR.width - (x + w) : x);

export function floorCenter(key: string, mirror = false): { x: number; y: number } {
  const p = PLACES[key];
  return { x: floorX(p.x, mirror), y: p.y };
}

export function floorPath(route: string[], mirror = false): string {
  return route.filter((k) => k in PLACES).map((k, i) => `${i === 0 ? "M" : "L"} ${floorX(PLACES[k].x, mirror)} ${PLACES[k].y}`).join(" ");
}

// The links drawn between built places (the activity map's edges, minus anything that touches a piece that is not built).
export const LINKS: [string, string][] = EDGES.filter(([a, b]) => a in PLACES && b in PLACES); // a link is drawn only when both ends are lit (see OfficeFloor)

// ---- sample activity (demo instance only) ----------------------------------------------------------------------------------------

type SampleTemplate = Pick<ActivityEvent, "node" | "type" | "result" | "detail">;
const SAMPLE_CYCLE: SampleTemplate[] = [
  { node: "worker", type: "sync_run", result: "ok", detail: { run_kind: "light" } },
  { node: "proof", type: "sync_proof", result: "ok", detail: null },
  { node: "analyst", type: "question_asked", result: "ok", detail: null },
  { node: "review", type: "finding_created", result: "info", detail: { demo: true } },
  { node: "review", type: "finding_decided", result: "info", detail: null },
  { node: "worker", type: "sync_run", result: "partial", detail: { run_kind: "light" } },
  { node: "review", type: "proposal_approved", result: "info", detail: null },
];

export const SAMPLE_PREFIX = "sample:";

export function isSample(e: Pick<ActivityEvent, "id">): boolean {
  return e.id.startsWith(SAMPLE_PREFIX);
}

// The n-th sample event. Deterministic, so a test can say exactly what the floor will play.
export function sampleEvent(n: number, at: string): ActivityEvent {
  const t = SAMPLE_CYCLE[((n % SAMPLE_CYCLE.length) + SAMPLE_CYCLE.length) % SAMPLE_CYCLE.length];
  return { id: `${SAMPLE_PREFIX}${n}`, at, process: null, ...t };
}

export const SAMPLE_NODES = new Set(SAMPLE_CYCLE.map((t) => t.node));

// Real and sample events in one list, newest first, capped. Sample events keep their mark through their id.
export function mergeFeed(real: ActivityEvent[], sample: ActivityEvent[], limit: number): ActivityEvent[] {
  return [...real, ...sample].sort((a, b) => Date.parse(b.at) - Date.parse(a.at)).slice(0, limit);
}

// The newest `max` events, oldest first, so the newest line sits at the bottom of the wall.
export function wallEvents(feed: ActivityEvent[], max: number): ActivityEvent[] {
  return feed.slice(0, max).reverse();
}
