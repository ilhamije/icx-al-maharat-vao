import { describe, expect, it } from "vitest";
import { barPercent, formatSpend, healthTone, levelTone, spendText, spendTone } from "./control";
import { formatMoney } from "./format";

describe("the control tower", () => {
  it("colours a level the way the scope of work does", () => {
    expect(levelTone("act")).toBe("ok");
    expect(levelTone("approve_then_act")).toBe("warn");
    expect(levelTone("draft")).toBe("info");
    expect(levelTone("suggest")).toBe("info");
    expect(levelTone("locked")).toBe("bad");
    expect(levelTone("off")).toBe("muted");
  });
  it("keeps a part that is off, not built or not read quiet, not green", () => {
    expect(healthTone("ok")).toBe("ok");
    expect(healthTone("bad")).toBe("bad");
    for (const s of ["off", "none", "unknown"] as const) expect(healthTone(s)).toBe("muted");
  });
  it("isolates the spend inside a sentence, so an Arabic line cannot join it to the count after it", () => {
    for (const lang of ["en", "ar"] as const) {
      for (const v of [0, 0.0034, 225]) expect(spendText(v, lang)).toBe(`\u2068${formatSpend(v, lang)}\u2069`);
    }
  });
  it("writes the AI spend in riyals like every other amount, and a few tenths of a halala as less than one", () => {
    for (const lang of ["en", "ar"] as const) {
      expect(formatSpend(2.5, lang)).toBe(formatMoney(2.5, "SAR", lang));
      expect(formatSpend(1234.567, lang)).toBe(formatMoney(1234.57, "SAR", lang));
      expect(formatSpend(0, lang)).toBe(formatMoney(0, "SAR", lang));
      expect(formatSpend(0.0034, lang)).toBe(`< ${formatMoney(0.01, "SAR", lang)}`);
      for (const v of [2.5, 0.0034]) {
        expect(formatSpend(v, lang)).toContain("SAR");
        expect(formatSpend(v, lang)).not.toMatch(/\$|USD|US\$/);
      }
    }
  });
  it("never draws a bar longer than the cap, and calls 80% amber and a reached cap red", () => {
    expect(barPercent(41)).toBe(41);
    expect(barPercent(130)).toBe(100);
    expect(barPercent(null)).toBe(0);
    expect(spendTone({ percent: 41, blocked: false })).toBe("info");
    expect(spendTone({ percent: 85, blocked: false })).toBe("warn");
    expect(spendTone({ percent: 100, blocked: true })).toBe("bad");
  });
});
