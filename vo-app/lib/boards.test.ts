import { describe, expect, it } from "vitest";
import { buildTime, changeShort, changeTone, linesOf, reconciledState, type SalesBoard } from "./boards";

const BOARD: SalesBoard = {
  board: "sales", period: "this_quarter", date_from: "2026-10-01", date_to: "2026-12-14", previous_from: "2026-07-01", previous_to: "2026-09-13",
  department: "bi", generated_at: "2026-12-14T09:00:00Z", build_ms: 420,
  total: { value: 8300, previous: 8100, change_pct: 2.5, documents: 7 },
  top_customers: [
    { name: "Al Noor", value: 5000, previous: 4000, change_pct: 25, documents: 2 },
    { name: "Madar", value: 3000, previous: 0, change_pct: null, documents: 1 },
    { name: "Dar Al-Bina", value: 800, previous: 1000, change_pct: -20, documents: 2 },
  ],
  customers_truncated: false, top_share_pct: 97.6,
  months: [],
  stopped: { checked: 4, customers: [
    { name: "Saba", previous_value: 2500, last_invoice: "2026-08-20", days: 116 },
    { name: "Al-Ufuq", previous_value: 600.5, last_invoice: null, days: null },
  ], dates_read: true },
  checks: { months_add_up: true }, not_available: ["items", "margins", "regions"], evidence: [],
  data: { state: "ok", data_time: "2026-12-14T08:00:00Z" },
  proof: { checked_at: "2026-12-14T08:00:00Z", level: "light", checks: ["counts", "trial_balance"], models: 5, tb_cells: 412 },
};

describe("the insight board", () => {
  it("says reconciled only when the copy passed its proof and the board's own months add up", () => {
    expect(reconciledState(BOARD)).toBe("reconciled");
    expect(reconciledState({ ...BOARD, checks: { months_add_up: false } })).toBe("not_adding_up");
    expect(reconciledState({ ...BOARD, data: { state: "stale", data_time: null } })).toBe("stale");
    expect(reconciledState({ ...BOARD, data: { state: "unproven", data_time: null } })).toBe("unproven");
  });

  it("marks a change up, down or level, and nothing to compare as no mark at all", () => {
    expect(changeTone(12)).toBe("up");
    expect(changeTone(-4)).toBe("down");
    expect(changeTone(0)).toBe("flat");
    expect(changeTone(null)).toBeNull();
    expect(changeShort(3.44)).toBe("3.4%");
    expect(changeShort(-12.4)).toBe("12%");
    expect(changeShort(0)).toBe("0.0%");
  });

  it("writes only the lines whose figures exist, from the figures", () => {
    expect(linesOf(BOARD)).toEqual([
      { key: "salesUp", pct: 2.5 },
      { key: "topShare", n: 3, pct: 97.6 },
      { key: "rise", name: "Al Noor", pct: 25 },
      { key: "fall", name: "Dar Al-Bina", pct: 20 },
      { key: "stopped", n: 2, checked: 4, value: 3100.5 },
    ]);
  });

  it("says when there is nothing to compare and when nobody stopped buying", () => {
    const quiet: SalesBoard = { ...BOARD, total: { ...BOARD.total, change_pct: null }, top_share_pct: null,
      top_customers: [{ name: "Madar", value: 3000, previous: 0, change_pct: null, documents: 1 }],
      stopped: { checked: 3, customers: [], dates_read: true } };
    expect(linesOf(quiet)).toEqual([{ key: "salesNoCompare" }, { key: "noneStopped", checked: 3 }]);
    expect(linesOf({ ...quiet, stopped: { checked: 0, customers: [], dates_read: true } })).toEqual([{ key: "salesNoCompare" }]);
  });

  it("writes the build time as the scope of work's head line does", () => {
    expect(buildTime(40)).toBe("0.1 s");
    expect(buildTime(420)).toBe("0.4 s");
    expect(buildTime(2400)).toBe("2 s");
    expect(buildTime(168_000)).toBe("2 m 48 s");
  });
});
