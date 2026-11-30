import { describe, expect, it } from "vitest";
import { routeFor } from "./activity";
import { ROSTER } from "./roster";
import { FLOOR, LINKS, PLACES, SAMPLE_NODES, defaultModeFor, effectiveMode, floorCenter, floorLeft, floorPath, floorX, isSample, mergeFeed, modeKey, parseMode, sampleEvent, wallEvents } from "./office";

const ev = (id: string, at: string) => ({ id, at, node: "worker", type: "sync_run", result: "ok", detail: null });

describe("view mode", () => {
  it("reads only a valid saved choice, anything else means nothing was chosen", () => {
    expect(parseMode(null)).toBeNull();
    expect(parseMode("list")).toBe("list");
    expect(parseMode("floor")).toBe("floor");
    expect(parseMode("anything else")).toBeNull();
  });
  it("starts on the List for whoever decides findings, and on the floor for everybody else", () => {
    expect(defaultModeFor(["view_dashboards", "view_findings", "decide_findings"])).toBe("list"); // reviewer
    expect(defaultModeFor(["view_dashboards", "view_findings", "read_audit_summary"])).toBe("floor"); // management
    expect(defaultModeFor(["view_dashboards", "view_findings", "read_audit_log"])).toBe("floor"); // auditor
  });
  it("keeps the saved choice per person", () => {
    expect(modeKey("a")).not.toBe(modeKey("b"));
  });
  it("shows the floor only when there is room, and never overwrites the choice", () => {
    expect(effectiveMode("floor", true)).toBe("floor");
    expect(effectiveMode("floor", false)).toBe("list");
    expect(effectiveMode("list", true)).toBe("list");
  });
});

describe("the floor", () => {
  it("has places only for pieces that exist (which of them are lit is decided by the API: see roster.test.ts)", () => {
    for (const k of Object.keys(PLACES)) expect((ROSTER as readonly string[]).includes(k), k).toBe(true);
  });
  it("draws a link only between built pieces", () => {
    expect(LINKS.length).toBeGreaterThan(0);
    for (const [a, b] of LINKS) {
      expect(a in PLACES && b in PLACES).toBe(true);
    }
  });
  it("turns a route into a path through the places it names", () => {
    expect(floorPath(["source", "worker"])).toBe(`M ${PLACES.source.x} ${PLACES.source.y} L ${PLACES.worker.x} ${PLACES.worker.y}`);
    expect(floorCenter("analyst")).toEqual({ x: PLACES.analyst.x, y: PLACES.analyst.y });
  });
});

describe("the floor in a right-to-left page", () => {
  it("flips where things sit about the middle, so the flow runs right to left", () => {
    expect(floorX(110, false)).toBe(110);
    expect(floorX(110, true)).toBe(FLOOR.width - 110);
    expect(floorLeft(20, 140, true)).toBe(FLOOR.width - 160); // a box that began at 20 and was 140 wide now ends at the same distance from the right edge
    expect(floorCenter("source", true).x).toBeGreaterThan(floorCenter("proof", true).x); // source on the right, proof on the left
    expect(floorCenter("source", false).x).toBeLessThan(floorCenter("proof", false).x);
  });
  it("flipping twice gives the original, and y never changes", () => {
    for (const k of Object.keys(PLACES)) {
      expect(FLOOR.width - floorCenter(k, true).x).toBe(floorCenter(k, false).x);
      expect(floorCenter(k, true).y).toBe(floorCenter(k, false).y);
    }
    expect(floorPath(["source", "worker"], true)).toBe(`M ${FLOOR.width - PLACES.source.x} ${PLACES.source.y} L ${FLOOR.width - PLACES.worker.x} ${PLACES.worker.y}`);
  });
});

describe("sample activity", () => {
  it("is marked in its id and is deterministic", () => {
    const a = sampleEvent(3, "2026-11-30T09:00:00Z");
    expect(isSample(a)).toBe(true);
    expect(a).toEqual(sampleEvent(3, "2026-11-30T09:00:00Z"));
    expect(isSample({ id: "audit:7" })).toBe(false);
    expect(isSample({ id: "run:7" })).toBe(false);
  });
  it("only ever plays on pieces that are built, along routes the floor can draw", () => {
    for (let n = 0; n < 14; n++) {
      const e = sampleEvent(n, "2026-11-30T09:00:00Z");
      expect(SAMPLE_NODES.has(e.node)).toBe(true);
      for (const k of routeFor(e)) expect(k in PLACES).toBe(true);
    }
  });
  it("cycles through its events and handles a negative counter", () => {
    expect(sampleEvent(0, "x").type).toBe(sampleEvent(7, "x").type);
    expect(sampleEvent(-1, "x").id).toBe("sample:-1");
  });
});

describe("the wall", () => {
  it("merges real and sample events newest first and caps the list", () => {
    const real = [ev("run:1", "2026-11-30T09:00:00Z"), ev("run:2", "2026-11-30T08:00:00Z")];
    const sample = [ev("sample:5", "2026-11-30T09:30:00Z")];
    expect(mergeFeed(real, sample, 10).map((e) => e.id)).toEqual(["sample:5", "run:1", "run:2"]);
    expect(mergeFeed(real, sample, 2).map((e) => e.id)).toEqual(["sample:5", "run:1"]);
  });
  it("shows the newest few with the newest at the bottom", () => {
    const feed = [ev("c", "3"), ev("b", "2"), ev("a", "1")];
    expect(wallEvents(feed, 2).map((e) => e.id)).toEqual(["b", "c"]);
  });
});
