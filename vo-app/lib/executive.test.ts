import { describe, expect, it } from "vitest";
import { change, chartLines, compareRows, execMissingOf, type ExecMonth } from "./executive";

const m = (sales: number, purchases: number): ExecMonth => ({ month: "2026-01", sales, purchases, collected: 0, in_period: false });

describe("the executive dashboard", () => {
  it("draws sales and purchases on one scale from zero", () => {
    expect(chartLines([m(0, 0), m(100, 50), m(200, 100)], 100, 50)).toEqual({
      sales: "0.0,50.0 50.0,25.0 100.0,0.0",
      purchases: "0.0,50.0 50.0,37.5 100.0,25.0",
      top: 200,
    });
  });

  it("draws nothing for nothing, and a negative month (refunds larger than bills) at zero", () => {
    expect(chartLines([m(0, 0), m(0, 0)], 100, 50)).toBeNull();
    expect(chartLines([m(5, 0)], 100, 50)).toBeNull();
    expect(chartLines([m(100, -20), m(100, 0)], 100, 50)?.purchases).toBe("0.0,50.0 100.0,50.0");
  });

  it("works out a change like the API: nothing to compare with is none", () => {
    expect(change(150, 100)).toBe(50);
    expect(change(5, 4)).toBe(25);
    expect(change(5, 0)).toBeNull();
    expect(change(0, 4)).toBe(-100);
  });

  it("compares money and counts, in the table's order", () => {
    const money = (value: number, previous: number, count: number, previous_count: number) =>
      ({ value, previous, change_pct: previous ? Math.round(((value - previous) / previous) * 1000) / 10 : null, count, previous_count });
    const rows = compareRows({ sales: money(1000, 800, 5, 4), purchases: money(300, 250, 2, 2), collected: money(920, 0, 6, 0) });
    expect(rows.map((r) => [r.key, r.money, r.now, r.then, r.pct])).toEqual([
      ["sales", true, 1000, 800, 25], ["invoices", false, 5, 4, 25], ["purchases", true, 300, 250, 20], ["bills", false, 2, 2, 0],
      ["collected", true, 920, 0, null], ["payments", false, 6, 0, null],
    ]);
  });

  it("names only what it knows is missing", () => {
    expect(execMissingOf({ not_available: ["regions", "new_thing", "margin"] })).toEqual(["margin", "regions"]);
  });
});
