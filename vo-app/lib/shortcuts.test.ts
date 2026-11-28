import { describe, expect, it } from "vitest";
import { shortcutKey, stepIndex } from "./shortcuts";

const ev = (key: string, over: Record<string, unknown> = {}) =>
  ({ key, ctrlKey: false, metaKey: false, altKey: false, target: null, defaultPrevented: false, ...over }) as Parameters<typeof shortcutKey>[0];

describe("shortcutKey", () => {
  it("returns the key, lower-cased", () => {
    expect(shortcutKey(ev("J"))).toBe("j");
    expect(shortcutKey(ev("Enter"))).toBe("Enter");
  });
  it("leaves alone anything with a modifier, or already handled", () => {
    expect(shortcutKey(ev("j", { metaKey: true }))).toBeNull();
    expect(shortcutKey(ev("j", { ctrlKey: true }))).toBeNull();
    expect(shortcutKey(ev("j", { defaultPrevented: true }))).toBeNull();
  });
});

describe("stepIndex", () => {
  it("starts at the first or the last and stops at the ends", () => {
    expect(stepIndex(-1, 5, "j")).toBe(0);
    expect(stepIndex(-1, 5, "k")).toBe(4);
    expect(stepIndex(4, 5, "j")).toBe(4);
    expect(stepIndex(0, 5, "k")).toBe(0);
    expect(stepIndex(2, 5, "j")).toBe(3);
    expect(stepIndex(2, 0, "j")).toBe(-1);
  });
});
