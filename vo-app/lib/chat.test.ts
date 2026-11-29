import { describe, expect, it } from "vitest";
import { columnsOf, dataNote, historyFor, periodOf, sourceText, type Turn } from "./chat";

describe("history sent to the server", () => {
  it("keeps plain text only and drops failed turns and evidence", () => {
    const turns: Turn[] = [
      { role: "user", content: "a" },
      { role: "assistant", content: "b", reply: { answer: "b", complete: true, evidence: [], data: { state: "ok", data_time: null } } },
      { role: "user", content: "c" },
      { role: "assistant", content: "", error: "failed" },
    ];
    expect(historyFor(turns)).toEqual([
      { role: "user", content: "a" },
      { role: "assistant", content: "b" },
      { role: "user", content: "c" },
    ]);
  });
});

describe("evidence table", () => {
  it("puts the group column first and keeps the rest in order", () => {
    expect(columnsOf([{ with_tax: 1, group: "x", before_tax: 2 }])).toEqual(["group", "with_tax", "before_tax"]);
    expect(columnsOf([])).toEqual([]);
  });
  it("prints the query", () => {
    const t = sourceText({ model: "account.move", domain: [["state", "=", "posted"]], groupby: [], aggregates: ["amount_total_signed:sum"] });
    expect(t).toContain("account.move");
    expect(t).toContain('["state","=","posted"]');
    expect(t).toContain("group by: -");
  });
});

describe("period of a result", () => {
  it("reads the dates a metric was asked for, and nothing else", () => {
    expect(periodOf({ date_from: "2026-11-01", date_to: "2026-11-29" })).toEqual({ from: "2026-11-01", to: "2026-11-29" });
    expect(periodOf({ date_from: "2026-11-01" })).toEqual({ from: "2026-11-01", to: null });
    expect(periodOf({})).toBeNull();
    expect(periodOf({ date_from: "01/11/2026", date_to: 5 })).toBeNull(); // not a date: ignored, never shown
  });
});

describe("data note", () => {
  it("warns when stale, hints when unchecked, shows the time when proven", () => {
    expect(dataNote({ state: "stale", data_time: null })).toBe("stale");
    expect(dataNote({ state: "unproven", data_time: null })).toBe("unproven");
    expect(dataNote({ state: "ok", data_time: "2026-11-29T10:00:00Z" })).toBe("asOf");
    expect(dataNote({ state: "ok", data_time: null })).toBeNull();
    expect(dataNote({ state: "no_data", data_time: null })).toBeNull();
  });
});
