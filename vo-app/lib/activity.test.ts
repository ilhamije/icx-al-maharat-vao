import { describe, expect, it } from "vitest";
import { BOX, BUILT_NODES, EDGES, SPECIALISTS, center, liveEdges, newEvents, pathFor, routeFor, toneOf, type ActivityEvent } from "./activity";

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
    for (const k of [...SPECIALISTS.filter((x) => x !== "analyst"), "orchestrator", "analytics"]) expect(BUILT_NODES.has(k)).toBe(false);
    expect(BUILT_NODES.has("analyst")).toBe(true); // the chat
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
    expect(pathFor(["mirror", "analyst"])).toMatch(/^M [\d.]+ [\d.]+ L [\d.]+ [\d.]+$/);
  });
  it("draws the mirror to analyst line as a built connection and the rest of the specialists dark", () => {
    expect(EDGES.some(([a, b]) => a === "mirror" && b === "analyst")).toBe(true);
    expect(BUILT_NODES.has("auditor")).toBe(false);
  });
});
