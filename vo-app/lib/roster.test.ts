import { describe, expect, it } from "vitest";
import { BOX, SPECIALISTS } from "./activity";
import { ROSTER, isBuilt } from "./roster";
import { backendNodes } from "./testing/backendRoster";

describe("one roster: the backend's list is the truth", () => {
  it("the screens list exactly the pieces the backend lists, in its order", () => {
    expect(backendNodes().length).toBeGreaterThan(10); // the parser really read the file
    expect([...ROSTER]).toEqual(backendNodes().map((n) => n.key));
  });
  it("every piece has a place on the Agent activity map (a box or a specialist chip), and nothing else is drawn there", () => {
    expect(new Set([...Object.keys(BOX), ...SPECIALISTS])).toEqual(new Set(ROSTER));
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
