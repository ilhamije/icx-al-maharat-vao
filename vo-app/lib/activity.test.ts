import { describe, expect, it } from "vitest";
import { isBuilt } from "./roster";
import { backendNodes } from "./testing/backendRoster";

const built = (k: string) => isBuilt(backendNodes(), k); // the backend says what is built
import { BOX, CHIP, CLUSTER, EDGES, EXAMPLE_ROUTE, MAP, ROUTES, SPECIALISTS, center, chipPos, edgePoints, isPlanned, liveEdges, mirrorLeft, mirrorX, newEvents, pathFor, routeFor, showExampleOffer, toneOf, type ActivityEvent } from "./activity";

const ev = (id: string, type = "sync_run", node = "worker", result = "ok"): ActivityEvent => ({ id, at: "2026-11-28T10:00:00Z", node, type, result, detail: null });

describe("what the map animates", () => {
  it("never animates the history that was already there on the first poll", () => {
    const seen = new Set<string>();
    expect(newEvents(seen, [ev("a"), ev("b")], true)).toEqual([]);
    expect(seen.size).toBe(2);
  });
  it("animates only unseen events afterwards, oldest first", () => {
    const seen = new Set<string>();
    newEvents(seen, [ev("b"), ev("a")], true);
    const fresh = newEvents(seen, [ev("d"), ev("c"), ev("b"), ev("a")], false); // the API lists newest first
    expect(fresh.map((e) => e.id)).toEqual(["c", "d"]);
    expect(newEvents(seen, [ev("d"), ev("c")], false)).toEqual([]); // and never twice
  });
  it("caps a burst", () => {
    const seen = new Set<string>();
    newEvents(seen, [], true);
    const many = Array.from({ length: 20 }, (_, i) => ev(`e${i}`));
    expect(newEvents(seen, many, false)).toHaveLength(6);
  });
  it("never shows a result it does not know as a success", () => {
    expect(toneOf("ok")).toBe("ok");
    expect(toneOf("failed")).toBe("failed");
    expect(toneOf("partial")).toBe("failed");
    expect(toneOf("running")).toBe("info");
    expect(toneOf("approved_and_executed")).toBe("info");
  });
  it("marches the edges only while a sync is running", () => {
    expect(liveEdges(false).size).toBe(0);
    expect([...liveEdges(true)].sort()).toEqual(["source>worker", "worker>mirror"]);
  });
});

describe("the routes", () => {
  it("sends a sync run from the source through the worker to the mirror, a proof from the mirror to the check", () => {
    expect(routeFor(ev("x"))).toEqual(["source", "worker", "mirror"]);
    expect(routeFor(ev("x", "sync_proof", "proof"))).toEqual(["mirror", "proof"]);
  });
  it("ripples at the node for everything else", () => {
    expect(routeFor(ev("x", "finding_decided", "review"))).toEqual(["review"]);
    expect(routeFor(ev("x", "sync_requested", "worker"))).toEqual(["worker"]);
  });
  it("draws a path through the node centres", () => {
    expect(pathFor(["source", "worker"])).toBe(`M ${center("source").x} ${center("source").y} L ${center("worker").x} ${center("worker").y}`);
  });
});

describe("the layout", () => {
  it("has a position for every node an edge or a route touches", () => {
    for (const [a, b] of EDGES) for (const k of [a, b]) expect(k === "specialists" || (SPECIALISTS as readonly string[]).includes(k) || BOX[k]).toBeTruthy();
    for (const k of ["source", "worker", "mirror", "proof", "audit", "review"]) expect(BOX[k]).toBeTruthy();
  });
  it("lists the seven specialists and keeps every unbuilt thing out of the built set", () => {
    expect(SPECIALISTS).toHaveLength(7);
    for (const k of [...SPECIALISTS.filter((x) => x !== "analyst"), "orchestrator", "analytics"]) expect(built(k)).toBe(false);
    expect(built("analyst")).toBe(true); // the chat
  });
});

describe("the chat agent on the map", () => {
  it("routes a question from the mirror to the analyst chip, answered or failed", () => {
    expect(routeFor({ type: "question_asked", node: "analyst" })).toEqual(["mirror", "analyst"]);
    expect(routeFor({ type: "question_failed", node: "analyst" })).toEqual(["mirror", "analyst"]);
  });
  it("finds the centre of a specialist chip, so a packet can travel to it", () => {
    const c = center("analyst");
    expect(Number.isFinite(c.x) && Number.isFinite(c.y)).toBe(true);
    // the packet follows the right-angled connector that is drawn (2026-11-30), not a diagonal: every step is a plain move along x or y
    const steps = pathFor(["mirror", "analyst"]).split(" L ").map((p) => p.replace("M ", "").split(" ").map(Number));
    expect(steps.length).toBeGreaterThan(2);
    for (let i = 0; i + 1 < steps.length; i++) expect(steps[i][0] === steps[i + 1][0] || steps[i][1] === steps[i + 1][1]).toBe(true);
  });
  it("draws the mirror to analyst line as a built connection and the rest of the specialists dark", () => {
    expect(EDGES.some(([a, b]) => a === "mirror" && b === "analyst")).toBe(true);
    expect(built("auditor")).toBe(false);
  });
});

describe("the map in a right-to-left page", () => {
  it("flips every x about the middle and leaves y alone", () => {
    for (const key of [...Object.keys(BOX), ...SPECIALISTS, "specialists"]) {
      expect(MAP.width - center(key, true).x).toBeCloseTo(center(key, false).x);
      expect(center(key, true).y).toBe(center(key, false).y);
    }
  });
  it("runs the flow from the right: the source is right of the proof", () => {
    expect(center("source", true).x).toBeGreaterThan(center("proof", true).x);
    expect(center("source", false).x).toBeLessThan(center("proof", false).x);
  });
  it("flips a box by its own width, and a path by its points", () => {
    expect(mirrorLeft(10, 150, true)).toBe(MAP.width - 160);
    expect(mirrorLeft(10, 150, false)).toBe(10);
    expect(mirrorX(100, true)).toBe(MAP.width - 100);
    expect(pathFor(["source", "worker"], true)).toContain(`M ${center("source", true).x}`);
  });
});

// ---- the connectors ----
type Rect = { x: number; y: number; w: number; h: number; id: string };
const nodeRects = (): Rect[] => [
  ...Object.entries(BOX).map(([id, b]) => ({ id, x: b.x, y: b.y, w: MAP.nodeW, h: MAP.nodeH })),
];
const inside = (r: Rect, x: number, y: number) => x > r.x && x < r.x + r.w && y > r.y && y < r.y + r.h;
const sample = (pts: [number, number][]): [number, number][] => {
  const out: [number, number][] = [];
  for (let i = 0; i + 1 < pts.length; i++) {
    const [x1, y1] = pts[i];
    const [x2, y2] = pts[i + 1];
    const n = Math.max(1, Math.round(Math.hypot(x2 - x1, y2 - y1) / 2));
    for (let k = 1; k < n; k++) out.push([x1 + ((x2 - x1) * k) / n, y1 + ((y2 - y1) * k) / n]);
  }
  return out;
};

describe("the connectors of the map", () => {
  it("every route is made of horizontal and vertical segments only (no diagonal across the drawing)", () => {
    for (const [name, pts] of Object.entries(ROUTES)) {
      for (let i = 0; i + 1 < pts.length; i++) expect(pts[i][0] === pts[i + 1][0] || pts[i][1] === pts[i + 1][1], `${name} segment ${i}`).toBe(true);
    }
  });
  it("no route passes through a node that is not at one of its ends", () => {
    for (const [name, pts] of Object.entries(ROUTES)) {
      const [from, to] = name.split(">");
      for (const r of nodeRects()) {
        if (r.id === from || r.id === to) continue;
        for (const [x, y] of sample(pts)) expect(inside(r, x, y), `${name} crosses ${r.id}`).toBe(false);
      }
    }
  });
  it("a route into the specialist agents stays out of the box until its last step, and ends on a chip or the box edge", () => {
    const [x, y] = ROUTES["mirror>analyst"].at(-1)!;
    expect(x).toBe(chipPos(0).x + CHIP.w / 2); // the Analyst chip, the first one
    expect(y).toBe(chipPos(0).y);
    expect(ROUTES["orchestrator>specialists"].at(-1)).toEqual([CLUSTER.x + CLUSTER.w / 2, CLUSTER.y]);
  });
  it("starts on the bottom edge of the node it leaves", () => {
    expect(ROUTES["mirror>analyst"][0][1]).toBe(BOX.mirror.y + MAP.nodeH);
    expect(ROUTES["mirror>analytics"][0][1]).toBe(BOX.mirror.y + MAP.nodeH);
    expect(ROUTES["orchestrator>specialists"][0][1]).toBe(BOX.orchestrator.y + MAP.nodeH);
  });
  it("uses a route when there is one, in either direction, and a straight line between centres when there is not", () => {
    expect(edgePoints("mirror", "analyst")).toEqual(ROUTES["mirror>analyst"]);
    expect(edgePoints("analyst", "mirror")).toEqual([...ROUTES["mirror>analyst"]].reverse());
    expect(edgePoints("source", "worker")).toEqual([[center("source").x, center("source").y], [center("worker").x, center("worker").y]]);
  });
  it("sends a dot along the drawn connectors, mirrored in a right-to-left page", () => {
    expect(pathFor(["mirror", "analyst"])).toBe("M 435 96 L 435 262 L 87 262 L 87 329");
    expect(pathFor(["mirror", "analyst"], true)).toBe(`M ${MAP.width - 435} 96 L ${MAP.width - 435} 262 L ${MAP.width - 87} 262 L ${MAP.width - 87} 329`);
    expect(pathFor(["worker"])).toBe(`M ${center("worker").x} ${center("worker").y}`); // one piece: a ripple, a single point
  });
});

describe("planned and not running", () => {
  it("only a piece that is not built is planned; a built piece that is off is not", () => {
    expect(isPlanned("not_built")).toBe(true);
    for (const s of ["off", "quiet", "ok", "running", "attention"] as const) expect(isPlanned(s)).toBe(false);
  });
});

describe("the example event", () => {
  it("is offered only on an empty page, and runs along a real route of the map", () => {
    expect(showExampleOffer([])).toBe(true);
    expect(showExampleOffer([{}])).toBe(false);
    for (const k of EXAMPLE_ROUTE) expect(built(k)).toBe(true);
  });
});
