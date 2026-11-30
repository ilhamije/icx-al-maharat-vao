import { describe, expect, it } from "vitest";
import { countText, pluralForm, type Forms } from "./plural";

const en: Forms = { one: "{n} finding waits for a decision.", other: "{n} findings wait for a decision." };
const ar: Forms = { one: "ملاحظة واحدة", two: "ملاحظتان", few: "{n} ملاحظات", many: "{n} ملاحظة", other: "{n} ملاحظة" };

describe("counted sentences", () => {
  it("English: one is singular, everything else plural", () => {
    expect(countText(en, 1, "en")).toBe("1 finding waits for a decision.");
    expect(countText(en, 5, "en")).toBe("5 findings wait for a decision.");
    expect(countText(en, 0, "en")).toBe("0 findings wait for a decision.");
  });
  it("Arabic uses all six forms the language has", () => {
    expect(pluralForm("ar", 1)).toBe("one");
    expect(pluralForm("ar", 2)).toBe("two");
    expect(pluralForm("ar", 5)).toBe("few");
    expect(pluralForm("ar", 11)).toBe("many");
    expect(pluralForm("ar", 100)).toBe("other");
    expect(countText(ar, 1, "ar")).toBe("ملاحظة واحدة");
    expect(countText(ar, 2, "ar")).toBe("ملاحظتان");
    expect(countText(ar, 5, "ar")).toBe("5 ملاحظات");
    expect(countText(ar, 11, "ar")).toBe("11 ملاحظة");
  });
  it("falls back to the other form when a form is missing, and passes a plain string through", () => {
    expect(countText({ other: "{n} items" }, 1, "en")).toBe("1 items");
    expect(countText("The sync switch is off.", 3, "en")).toBe("The sync switch is off.");
  });
  it("fills other placeholders next to the count", () => {
    expect(countText({ other: "{n} of {total}" }, 3, "en", { total: 7 })).toBe("3 of 7");
  });
});
