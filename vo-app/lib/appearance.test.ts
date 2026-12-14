import { describe, expect, it } from "vitest";
import { applyAppearance, currentAppearance, isAppearance, otherAppearance } from "./appearance";

const fakeDoc = (attr: string | null) => {
  const attrs: Record<string, string> = attr === null ? {} : { "data-appearance": attr };
  return {
    cookie: "",
    documentElement: { setAttribute: (n: string, v: string) => { attrs[n] = v; }, getAttribute: (n: string) => attrs[n] ?? null },
  };
};

describe("appearance", () => {
  it("knows only dark and light, and starts dark", () => {
    expect(isAppearance("dark") && isAppearance("light")).toBe(true);
    expect(isAppearance("calm")).toBe(false);
    expect(currentAppearance(fakeDoc(null))).toBe("dark");
    expect(currentAppearance(fakeDoc("nonsense"))).toBe("dark");
  });

  it("sets the attribute and remembers it in a cookie", () => {
    const d = fakeDoc("dark");
    applyAppearance(otherAppearance("dark"), d);
    expect(currentAppearance(d)).toBe("light");
    expect(d.cookie).toContain("vo_appearance=light");
  });
});
