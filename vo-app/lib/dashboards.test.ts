import { describe, expect, it } from "vitest";
import { barsOf, changeText, comparable, isPeriod, sharePercent, trendOf, type Card, sparkPoints } from "./dashboards";

describe("change", () => {
  it("has a direction only when there is something to compare with", () => {
    expect(trendOf(null)).toBeNull();
    expect(trendOf(25)).toBe("up");
    expect(trendOf(-20)).toBe("down");
    expect(trendOf(0)).toBe("flat");
  });
  it("is written with its sign and one decimal", () => {
    expect(changeText(25)).toBe("+25.0%");
    expect(changeText(-20)).toBe("-20.0%");
    expect(changeText(0)).toBe("0.0%");
    expect(changeText(3.14159)).toBe("+3.1%");
  });
});

describe("periods and cards", () => {
  it("accepts only the four known periods", () => {
    expect(isPeriod("this_month")).toBe(true);
    expect(isPeriod("last_decade")).toBe(false);
    expect(isPeriod(null)).toBe(false);
  });
  it("compares only the cards that carry a previous figure", () => {
    const c = (previous: number | null): Card => ({ id: "sales", value: 1, previous, change_pct: null, evidence: [], caveat: null });
    expect(comparable(c(0))).toBe(true);
    expect(comparable(c(null))).toBe(false);
  });
});

describe("12-month bars", () => {
  const months = [
    { month: "2026-09", value: 100 },
    { month: "2026-10", value: 0 },
    { month: "2026-11", value: 400 },
  ];
  it("scales to the tallest month, marks the peak and the current month", () => {
    const b = barsOf(months);
    expect(b.map((x) => x.h)).toEqual([0.25, 0, 1]);
    expect(b.map((x) => x.peak)).toEqual([false, false, true]);
    expect(b.map((x) => x.current)).toEqual([false, false, true]);
  });
  it("draws a month with no sales or a negative total as zero height, and keeps its value", () => {
    const b = barsOf([{ month: "2026-01", value: -50 }, { month: "2026-02", value: 10 }]);
    expect(b[0].h).toBe(0);
    expect(b[0].value).toBe(-50);
  });
  it("has no peak and no height when there is no sales at all", () => {
    const b = barsOf([{ month: "2026-01", value: 0 }, { month: "2026-02", value: 0 }]);
    expect(b.every((x) => x.h === 0 && !x.peak)).toBe(true);
  });
  it("labels the newest month, every fourth one back from it, and the first, so the gaps stay even on a phone", () => {
    const twelve = Array.from({ length: 12 }, (_, i) => ({ month: `2026-${String(i + 1).padStart(2, "0")}`, value: i }));
    expect(barsOf(twelve).flatMap((x, i) => (x.label ? [i] : []))).toEqual([0, 3, 7, 11]);
  });
});

describe("share of the largest row", () => {
  it("is a percentage of the largest, with a visible sliver and a cap", () => {
    expect(sharePercent(50, 100)).toBe(50);
    expect(sharePercent(100, 100)).toBe(100);
    expect(sharePercent(0.1, 100)).toBe(3);
    expect(sharePercent(0, 100)).toBe(0);
    expect(sharePercent(10, 0)).toBe(0);
    expect(sharePercent(-5, 100)).toBe(0);
  });
});

describe("sparkline points", () => {
  it("scales the values into the box, lowest at the bottom, highest at the top", () => {
    expect(sparkPoints([0, 5, 10], 100, 20)).toBe("0.0,20.0 50.0,10.0 100.0,0.0");
  });
  it("draws no line when there is nothing to draw", () => {
    expect(sparkPoints([], 100, 20)).toBeNull();
    expect(sparkPoints([7], 100, 20)).toBeNull();
    expect(sparkPoints([0, 0, 0], 100, 20)).toBeNull();
  });
  it("a flat non-zero series sits on the bottom line instead of dividing by zero", () => {
    expect(sparkPoints([4, 4], 10, 10)).toBe("0.0,10.0 10.0,10.0");
  });
});
