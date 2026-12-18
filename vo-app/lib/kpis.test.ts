import { describe, expect, it } from "vitest";
import { dayLabel, dayTone, duration, num, openDays, stateTone, syncDays, tally, total, type Measure } from "./kpis";

describe("acceptance and KPIs", () => {
  it("is green only for a measure the office really counts", () => {
    expect(stateTone("measured")).toBe("ok");
    expect(stateTone("partial")).toBe("info");
    expect(stateTone("not_built")).toBe("warn");
    expect(stateTone("no_data")).toBe("muted");
    expect(stateTone("off")).toBe("muted");
  });
  it("counts measured, partly measured and not built; empty and switched-off ones are in none of the three", () => {
    const m = (state: Measure["state"]): Measure => ({ key: "voice", state, data: {} });
    expect(tally([m("measured"), m("partial"), m("partial"), m("not_built"), m("no_data"), m("off")])).toEqual({ measured: 1, partial: 2, notBuilt: 1 });
  });
  it("writes an answer time in seconds with one decimal, and in minutes and seconds from a minute", () => {
    expect(duration(0)).toEqual({ value: "0.0", unit: "s" });
    expect(duration(3_240)).toEqual({ value: "3.2", unit: "s" });
    expect(duration(59_940)).toEqual({ value: "59.9", unit: "s" });
    expect(duration(65_000)).toEqual({ value: "1:05", unit: "min" });
    expect(duration(600_000)).toEqual({ value: "10:00", unit: "min" });
  });
  it("labels a sync day without moving it to another day", () => {
    expect(dayLabel("2026-12-17", "en")).toBe("17 Dec");
    expect(dayLabel("2026-12-17", "ar")).toContain("17");
    expect(dayLabel("not a date", "en")).toBe("not a date");
  });
  it("reads numbers defensively", () => {
    expect(num(4)).toBe(4);
    expect(num(null)).toBe(0);
    expect(num("4")).toBe(0);
    expect(total({ management: 3, staff: 2 })).toBe(5);
    expect(total(undefined)).toBe(0);
  });
  it("colours a day of a strip: quiet with nothing to count or before recording began, green when all, amber otherwise", () => {
    expect(dayTone({ date: "2026-12-17", n: null, of: 5 })).toBe("muted");
    expect(dayTone({ date: "2026-12-17", n: 0, of: 0 })).toBe("muted");
    expect(dayTone({ date: "2026-12-17", n: 5, of: 5 })).toBe("ok");
    expect(dayTone({ date: "2026-12-17", n: 3, of: 5 })).toBe("warn");
  });
  it("reads the sync days and the open days into the same strip", () => {
    const sync: Measure = { key: "accuracy", state: "measured", data: { days: [{ date: "2026-12-17", runs: 10, green: 9 }] } };
    const open: Measure = { key: "adoption", state: "partial", data: { days: [{ date: "2026-12-16", opened: null, of: 4 }, { date: "2026-12-17", opened: 3, of: 4 }] } };
    expect(syncDays(sync)).toEqual([{ date: "2026-12-17", n: 9, of: 10 }]);
    expect(openDays(open)).toEqual([{ date: "2026-12-16", n: null, of: 4 }, { date: "2026-12-17", n: 3, of: 4 }]);
    expect(openDays({ key: "adoption", state: "no_data", data: {} })).toEqual([]);
  });
});
