import { describe, expect, it } from "vitest";
import { checkLines, fill, toCents } from "./findings";

describe("toCents", () => {
  it("reads plain amounts exactly", () => {
    expect(toCents("12500.00")).toBe(1250000);
    expect(toCents("0.1")).toBe(10);
    expect(toCents("7")).toBe(700);
  });
  it("refuses anything that is not a non-negative amount with at most 2 decimals", () => {
    for (const bad of ["", "abc", "-1", "1,5", "1.234", "NaN", "1e3"]) expect(toCents(bad)).toBeNull();
  });
});

describe("checkLines", () => {
  const l = (account: string, debit: string, credit: string) => ({ account, debit, credit });
  it("an entry with no lines is advice only and passes", () => {
    expect(checkLines([])).toBe("ok");
  });
  it("equal debits and credits pass", () => {
    expect(checkLines([l("A", "10.10", "0"), l("B", "0", "10.10")])).toBe("ok");
  });
  it("floating point sums cannot unbalance it", () => {
    expect(checkLines([l("A", "0.1", "0"), l("A2", "0.2", "0"), l("B", "0", "0.3")])).toBe("ok");
  });
  it("unequal totals are unbalanced", () => {
    expect(checkLines([l("A", "10", "0"), l("B", "0", "9")])).toBe("unbalanced");
  });
  it("an all-zero entry is not allowed", () => {
    expect(checkLines([l("A", "0", "0"), l("B", "0", "0")])).toBe("unbalanced");
  });
  it("a missing account or a bad amount is invalid", () => {
    expect(checkLines([l("", "10", "0"), l("B", "0", "10")])).toBe("invalid");
    expect(checkLines([l("A", "x", "0")])).toBe("invalid");
  });
});

describe("fill", () => {
  it("replaces placeholders", () => {
    expect(fill("Showing {shown} of {total}", { shown: 3, total: 9 })).toBe("Showing 3 of 9");
  });
});
