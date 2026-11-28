import { describe, expect, it } from "vitest";
import { barPercent, detailText, eventLabel } from "./audit";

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
