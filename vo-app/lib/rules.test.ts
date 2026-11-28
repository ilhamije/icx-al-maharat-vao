import { describe, expect, it } from "vitest";
import { bands, checkThresholds, rulesByArea, areaOfRule, onCount, ruleMatches } from "./rules";

describe("checkThresholds", () => {
  it("accepts the plan defaults", () => expect(checkThresholds("75", "40")).toBe("ok"));
  it("refuses text, decimals and empty values", () => {
    for (const bad of ["", "a", "7.5", "-1", "1e2"]) expect(checkThresholds(bad, "40")).toBe("notNumber");
    expect(checkThresholds("75", "")).toBe("notNumber");
  });
  it("high must be above medium", () => {
    expect(checkThresholds("40", "40")).toBe("order");
    expect(checkThresholds("30", "40")).toBe("order");
  });
  it("keeps both inside 1..100", () => {
    expect(checkThresholds("101", "40")).toBe("range");
    expect(checkThresholds("75", "0")).toBe("range");
    expect(checkThresholds("100", "99")).toBe("ok");
  });
});

describe("bands", () => {
  it("covers 0..100 without a gap", () => {
    expect(bands(75, 40)).toEqual({ high: [75, 100], medium: [40, 74], low: [0, 39] });
  });
});

describe("rulesByArea", () => {
  const areas = [
    { key: "a", name_en: "A", name_ar: "أ" },
    { key: "b", name_en: "B", name_ar: "ب" },
  ];
  const r = (code: string, area: string) => ({ code, area, name_en: code, name_ar: code, enabled: true, open_findings: 0 });
  it("groups in area order and drops empty areas", () => {
    const g = rulesByArea(areas, [r("x", "b"), r("y", "b")]);
    expect(g).toHaveLength(1);
    expect(g[0].area.key).toBe("b");
    expect(g[0].rules.map((x) => x.code)).toEqual(["x", "y"]);
  });
});

describe("search and counts", () => {
  const rules = [
    { code: "dup_payment", area: "entry", name_en: "Duplicate invoice or payment", name_ar: "فاتورة أو دفعة مكررة", enabled: true, open_findings: 1 },
    { code: "round_payment", area: "entry", name_en: "Round-number payment", name_ar: "دفعة بمبلغ مقرّب", enabled: false, open_findings: 0 },
  ];
  it("matches the name in either language and the code, in any case", () => {
    expect(ruleMatches(rules[0], "DUPLICATE")).toBe(true);
    expect(ruleMatches(rules[0], "مكررة")).toBe(true);
    expect(ruleMatches(rules[0], "dup_pay")).toBe(true);
    expect(ruleMatches(rules[1], "duplicate")).toBe(false);
    expect(ruleMatches(rules[1], "  ")).toBe(true);
  });
  it("counts the checks that are on", () => {
    expect(onCount(rules)).toEqual({ on: 1, total: 2 });
  });
  it("finds the group of a check", () => {
    expect(areaOfRule(rules, "round_payment")).toBe("entry");
    expect(areaOfRule(rules, "nope")).toBeNull();
  });
});
