import { describe, expect, it } from "vitest";
import { BOX, SPECIALISTS } from "./activity";
import { DIM_ROW_MAX, PLACES, floorRows } from "./office";
import { AGENT_IDS } from "./officeSim";
import { CONCEPTS, ROSTER, conceptsFor, isBuilt } from "./roster";
import { backendNodes } from "./testing/backendRoster";

describe("one roster: the backend's list is the truth", () => {
  it("the screens list exactly the pieces the backend lists, in its order", () => {
    expect(backendNodes().length).toBeGreaterThan(10); // the parser really read the file
    expect([...ROSTER]).toEqual(backendNodes().map((n) => n.key));
  });
  it("every piece has a place on the Agent activity map (a box or a specialist chip), and nothing else is drawn there", () => {
    expect(new Set([...Object.keys(BOX), ...SPECIALISTS])).toEqual(new Set(ROSTER));
  });
  it("every place on the floor is a piece that exists", () => {
    for (const k of Object.keys(PLACES)) expect((ROSTER as readonly string[]).includes(k), k).toBe(true);
  });
  it("whether a piece is built comes from the nodes it is given, never from a list in the screens", () => {
    const nodes = backendNodes();
    expect(isBuilt(nodes, "analyst")).toBe(true);
    expect(isBuilt(nodes, "orchestrator")).toBe(false);
    expect(isBuilt(nodes, "specialists")).toBe(false); // the pseudo-node of the map is in no list
    expect(isBuilt(nodes, "nonsense")).toBe(false);
    expect(isBuilt(nodes.map((n) => (n.key === "auditor" ? { ...n, built: true } : n)), "auditor")).toBe(true); // flips with the data
  });
});

describe("the floor, worked out from what the backend says is built", () => {
  it("puts every piece in exactly one group, and has room for the dim row", () => {
    const nodes = backendNodes();
    const { lit, extra, dim } = floorRows(nodes);
    expect([...lit, ...extra, ...dim].sort()).toEqual(nodes.map((n) => n.key).sort());
    expect(extra.length + dim.length).toBeLessThanOrEqual(DIM_ROW_MAX);
    for (const k of dim) expect(isBuilt(nodes, k)).toBe(false);
    for (const k of [...lit, ...extra]) expect(isBuilt(nodes, k)).toBe(true);
  });
  it("shows a piece that becomes built but has no place yet, instead of hiding it", () => {
    const nodes = backendNodes().map((n) => (n.key === "auditor" ? { ...n, built: true } : n));
    const { lit, extra, dim } = floorRows(nodes);
    expect(extra).toEqual(["auditor"]);
    expect(dim).not.toContain("auditor");
    expect(lit).not.toContain("auditor");
  });
  it("darkens a place whose piece stops being built", () => {
    const nodes = backendNodes().map((n) => (n.key === "worker" ? { ...n, built: false } : n));
    const { lit, dim } = floorRows(nodes);
    expect(lit).not.toContain("worker");
    expect(dim).toContain("worker");
  });
});

describe("the sample office is a concept, linked to the real pieces", () => {
  it("every sample agent has an entry, and a counterpart is a piece that exists", () => {
    expect(Object.keys(CONCEPTS).sort()).toEqual([...AGENT_IDS].sort());
    for (const id of AGENT_IDS) {
      const piece = CONCEPTS[id].counterpart;
      if (piece) expect((ROSTER as readonly string[]).includes(piece), id).toBe(true);
    }
  });
  it("the mapping Ilham approved on 2026-11-30: Slip reader to Bookkeeper, Reconciler to Auditor, the other two to nothing", () => {
    expect(CONCEPTS.slip.counterpart).toBe("bookkeeper");
    expect(CONCEPTS.recon.counterpart).toBe("auditor");
    expect(CONCEPTS.stmt.counterpart).toBeNull();
    expect(CONCEPTS.rem.counterpart).toBeNull();
  });
  it("finds the sample agents that stand for a piece", () => {
    expect(conceptsFor("bookkeeper")).toEqual(["slip"]);
    expect(conceptsFor("auditor")).toEqual(["recon"]);
    expect(conceptsFor("analyst")).toEqual([]);
  });
  it("only ever stands for pieces that are planned today, so nobody reads a built one as the sample", () => {
    const nodes = backendNodes();
    for (const id of AGENT_IDS) {
      const piece = CONCEPTS[id].counterpart;
      if (piece) expect(isBuilt(nodes, piece), `${id} -> ${piece}`).toBe(false);
    }
  });
});
