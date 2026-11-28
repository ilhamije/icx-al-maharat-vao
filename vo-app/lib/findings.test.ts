import { describe, expect, it } from "vitest";
import { NO_FILTERS, checkLines, fill, filtersActive, filtersFromQuery, filtersToQuery, toCents, totalsOf } from "./findings";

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

describe("totals", () => {
  it("adds the debit and credit sides in cents and says whether the entry balances", () => {
    const t = totalsOf([{ account: "AP", debit: "12500.10", credit: "0" }, { account: "Bank", debit: "0", credit: "12500.10" }]);
    expect(t).toEqual({ debit: 12500.1, credit: 12500.1, diff: 0, balanced: true });
    expect(totalsOf([{ account: "AP", debit: "10", credit: "0" }, { account: "Bank", debit: "0", credit: "9.99" }]).diff).toBe(0.01);
    expect(totalsOf([]).balanced).toBe(false);
  });
});

describe("list filters in the address bar", () => {
  const get = (o: Record<string, string>) => (k: string) => o[k] ?? null;
  it("reads the defaults from an empty address", () => {
    expect(filtersFromQuery(get({}))).toEqual(NO_FILTERS);
  });
  it("ignores values it does not know instead of passing them to the API", () => {
    const f = filtersFromQuery(get({ severity: "critical", state: "x", sort: "price", rule: "Bad Code!" }));
    expect(f).toEqual(NO_FILTERS);
  });
  it("keeps the good ones", () => {
    const f = filtersFromQuery(get({ q: "dup", severity: "high", state: "all", sort: "date_asc", rule: "dup_payment" }));
    expect(f).toEqual({ q: "dup", severity: "high", state: "all", sort: "date_asc", rule: "dup_payment" });
  });
  it("writes only what differs from the defaults", () => {
    expect(filtersToQuery(NO_FILTERS, null)).toBe("");
    expect(filtersToQuery({ ...NO_FILTERS, severity: "high", rule: "dup_payment" }, "abc")).toBe("severity=high&rule=dup_payment&f=abc");
  });
  it("knows when a filter is on", () => {
    expect(filtersActive(NO_FILTERS)).toBe(false);
    expect(filtersActive({ ...NO_FILTERS, sort: "date_asc" })).toBe(false); // a sort order is not a filter
    expect(filtersActive({ ...NO_FILTERS, q: " x " })).toBe(true);
  });
});
