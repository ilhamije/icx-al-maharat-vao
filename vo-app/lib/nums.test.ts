import { describe, expect, it } from "vitest";
import { numAnchor, splitNums } from "./nums";

const nums = (s: string) => splitNums(s).filter((x) => x.num).map((x) => x.text);
const joined = (s: string) => splitNums(s).map((x) => x.text).join("");

describe("numbers in running text", () => {
  it("finds a full date and time as one unit, with its zone", () => {
    expect(nums("Updated 30/11/2026, 10:59 AST")).toEqual(["30/11/2026, 10:59 AST"]);
    expect(nums("حُدّث 30/11/2026, 10:59 AST")).toEqual(["30/11/2026, 10:59 AST"]);
  });
  it("finds clock times, with or without seconds", () => {
    expect(nums("09:05")).toEqual(["09:05"]);
    expect(nums("at 09:12:30 the sync ran")).toEqual(["09:12:30"]);
  });
  it("finds record numbers as one unit", () => {
    expect(nums("Posted payment 1,150 SAR → INV-0412 · Gulf")).toEqual(["1,150", "INV-0412"]);
    expect(nums("DEMO-PAY-0001")).toEqual(["DEMO-PAY-0001"]);
  });
  it("keeps the sign with the amount, so a plus or a minus stays on its left", () => {
    expect(nums("+1,150")).toEqual(["+1,150"]);
    expect(nums("-300")).toEqual(["-300"]);
    expect(nums("−300")).toEqual(["−300"]);
    expect(nums("short by 50 SAR")).toEqual(["50"]);
  });
  it("finds counts and decimals inside a sentence, in either language", () => {
    expect(nums("5 findings wait for a decision.")).toEqual(["5"]);
    expect(nums("5 ملاحظات بانتظار قرار.")).toEqual(["5"]);
    expect(nums("Inbox 5 · Waiting 2 · Flagged 1 · Entries today 23")).toEqual(["5", "2", "1", "23"]);
    expect(nums("3.5 days")).toEqual(["3.5"]);
  });
  it("does not take a hyphen inside a word for a minus", () => {
    expect(nums("auto-post limit")).toEqual([]);
    expect(nums("year-2026")).toEqual(["2026"]);
  });
  it("never loses or changes a character: the pieces always join back to the original", () => {
    for (const s of ["Updated 30/11/2026, 10:59 AST", "+1,150 / -300", "قارئ الإيصالات: يقرأ إيصال 3,000 ريال", "", "no numbers here"]) expect(joined(s)).toBe(s);
  });
});

describe("the anchor of a text that is only digits", () => {
  it("is untouched in English, and mirrored in Arabic, because digits are read left to right", () => {
    expect(numAnchor("end", false)).toBe("end");
    expect(numAnchor("end", true)).toBe("start");
    expect(numAnchor("start", true)).toBe("end");
    expect(numAnchor("middle", true)).toBe("middle");
  });
});
