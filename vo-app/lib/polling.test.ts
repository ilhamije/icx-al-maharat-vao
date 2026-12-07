import { describe, expect, it } from "vitest";
import { nextDelay } from "./polling";

describe("nextDelay", () => {
  it("keeps the normal interval while polls succeed", () => expect(nextDelay(5000, 0)).toBe(5000));
  it("doubles after each failure", () => {
    expect(nextDelay(5000, 1)).toBe(10000);
    expect(nextDelay(5000, 2)).toBe(20000);
  });
  it("stops at 4 times the interval", () => expect(nextDelay(5000, 9)).toBe(20000));
  it("treats a negative count as none", () => expect(nextDelay(5000, -3)).toBe(5000));
});
