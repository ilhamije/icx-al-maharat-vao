import { describe, expect, it } from "vitest";
import { changeText, comparable, isPeriod, trendOf, type Card } from "./dashboards";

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
