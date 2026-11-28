import { describe, expect, it } from "vitest";
import { barPercent, detailText, eventLabel, pageCount, sparkBars } from "./audit";

describe("detailText", () => {
  it("is empty without detail", () => expect(detailText(null)).toBe(""));
  it("lists keys and values, objects as JSON", () => {
    expect(detailText({ rule: "dup_payment", enabled: false })).toBe("rule: dup_payment, enabled: false");
    expect(detailText({ to: { high_min: 60 } })).toBe('to: {"high_min":60}');
  });
});

describe("barPercent", () => {
  it("zero stays zero, small counts stay visible, the max is 100", () => {
    expect(barPercent(0, 10)).toBe(0);
    expect(barPercent(1, 1000)).toBe(2);
    expect(barPercent(10, 10)).toBe(100);
    expect(barPercent(5, 0)).toBe(0);
  });
});

describe("eventLabel", () => {
  it("falls back to the raw name", () => {
    expect(eventLabel({ login: "Sign in" }, "login")).toBe("Sign in");
    expect(eventLabel({ login: "Sign in" }, "something_new")).toBe("something_new");
  });
});

describe("sparkline and paging", () => {
  it("scales the bars to the busiest day and names it", () => {
    const r = sparkBars([{ key: "2026-11-26", count: 2 }, { key: "2026-11-27", count: 8 }, { key: "2026-11-28", count: 0 }]);
    expect(r.bars.map((b) => b.h)).toEqual([0.25, 1, 0]);
    expect(r.peak).toEqual({ key: "2026-11-27", count: 8 });
  });
  it("has no peak and flat bars when nothing happened", () => {
    expect(sparkBars([{ key: "d", count: 0 }])).toEqual({ bars: [{ key: "d", count: 0, h: 0 }], peak: null });
  });
  it("counts pages, at least one", () => {
    expect(pageCount(0, 25)).toBe(1);
    expect(pageCount(25, 25)).toBe(1);
    expect(pageCount(26, 25)).toBe(2);
  });
});
