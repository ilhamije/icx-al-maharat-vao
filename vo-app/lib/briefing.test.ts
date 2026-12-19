import { describe, expect, it } from "vitest";
import { CHANNELS, footState, headlinesOf, type Briefing } from "./briefing";

const B: Briefing = {
  number: "EB-2026-12-14", date: "2026-12-14", tz: "Asia/Riyadh", generated_at: "2026-12-14T04:30:00Z",
  date_from: "2026-12-01", date_to: "2026-12-14", previous_from: "2026-11-01", previous_to: "2026-11-14",
  sales: { value: 10000, with_tax: 11500, previous: 8000, change_pct: 25 },
  collected: { value: 9200, previous: 7000, change_pct: 31.4, of_invoiced_pct: 80 },
  receivables: { open: 12000, overdue: 5000, top_debtors: 10, top_debtors_share_pct: 61, more_debtors: true },
  findings: { high: 2, medium: 1, low: 0, proposals_waiting: 1, decisions: [] },
  evidence: [], data: { state: "ok", data_time: "2026-12-14T04:28:00Z" },
  proof: { checked_at: "2026-12-14T04:28:00Z", level: "light", checks: ["counts"], models: 5, tb_cells: 400 },
};

describe("the daily briefing", () => {
  it("writes the headlines from the figures, in the scope of work's order", () => {
    expect(headlinesOf(B)).toEqual([
      { key: "salesUp", value: 10000, pct: 25 },
      { key: "collected", value: 9200, pct: 80 },
      { key: "overdue", value: 5000, n: 10, pct: 61 },
      { key: "highOpen", n: 2 },
      { key: "proposals", n: 1 },
    ]);
  });

  it("leaves out what the figures do not say instead of inventing it", () => {
    const quiet: Briefing = {
      ...B,
      sales: { ...B.sales, change_pct: null },
      collected: { ...B.collected, of_invoiced_pct: null },
      receivables: { ...B.receivables, overdue: 0, top_debtors_share_pct: null, top_debtors: 0 },
      findings: { ...B.findings, high: 0, proposals_waiting: 0 },
    };
    expect(headlinesOf(quiet)).toEqual([
      { key: "salesNoCompare", value: 10000 }, { key: "collectedOnly", value: 9200 }, { key: "noOverdue" }, { key: "noHigh" },
    ]);
    // one debtor holding everything is no "concentration" sentence
    const one = { ...B, receivables: { ...B.receivables, top_debtors: 1, top_debtors_share_pct: 100 } };
    expect(headlinesOf(one)[2]).toEqual({ key: "overdueOnly", value: 5000 });
    expect(headlinesOf({ ...B, sales: { ...B.sales, change_pct: -4.2 } })[0]).toEqual({ key: "salesDown", value: 10000, pct: 4.2 });
  });

  it("says reconciled only after a passed proof", () => {
    expect(footState(B)).toBe("reconciled");
    expect(footState({ ...B, data: { state: "stale", data_time: null } })).toBe("stale");
    expect(footState({ ...B, data: { state: "unproven", data_time: null } })).toBe("unproven");
    expect(footState({ ...B, proof: { checked_at: null, level: null, checks: [], models: null, tb_cells: null } })).toBe("unproven");
  });

  it("claims only the page, printing and the morning routine (in the app, 2026-12-18) as built delivery channels", () => {
    expect(CHANNELS.filter((c) => c.built).map((c) => c.key)).toEqual(["page", "pdf", "schedule"]);
  });
});
