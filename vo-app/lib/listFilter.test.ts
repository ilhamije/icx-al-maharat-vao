import { describe, expect, it } from "vitest";
import { filterRows, matches, norm } from "./listFilter";

describe("norm", () => {
  it("ignores case, Arabic marks and Latin accents", () => {
    expect(norm("Sync")).toBe("sync");
    expect(norm("مُحاسِب")).toBe("محاسب");
    expect(norm("Café")).toBe("cafe");
  });
});

describe("matches", () => {
  it("matches every word, in any order", () => {
    expect(matches("Sync worker, last run failed", "failed sync")).toBe(true);
    expect(matches("Sync worker", "failed sync")).toBe(false);
  });
  it("an empty query matches everything", () => {
    expect(matches("anything", "   ")).toBe(true);
  });
  it("finds Arabic text with or without marks", () => {
    expect(matches("المحاسب", "مُحاسب")).toBe(true);
  });
});

describe("filterRows", () => {
  const rows = [
    { name: "Sync", state: "running" },
    { name: "Proof", state: "ok" },
    { name: "Sync repair", state: "ok" },
  ];
  const text = (r: { name: string }) => r.name;
  const state = (r: { state: string }) => r.state;
  it("filters by text and by status together", () => {
    expect(filterRows(rows, "sync", "ok", text, state).map((r) => r.name)).toEqual(["Sync repair"]);
  });
  it("an empty status means all", () => {
    expect(filterRows(rows, "", "", text, state)).toHaveLength(3);
  });
  it("does not change the list it was given", () => {
    const copy = [...rows];
    filterRows(rows, "x", "", text, state);
    expect(rows).toEqual(copy);
  });
});
