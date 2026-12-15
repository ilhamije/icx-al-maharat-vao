import { describe, expect, it } from "vitest";
import { applyPalette, currentPalette, isPalette } from "./palette";

const fakeDoc = (attr: string | null) => {
  const attrs: Record<string, string> = attr === null ? {} : { "data-palette": attr };
  return {
    cookie: "",
    documentElement: { setAttribute: (n: string, v: string) => { attrs[n] = v; }, getAttribute: (n: string) => attrs[n] ?? null },
  };
};

describe("palette", () => {
  it("knows only full and toned, and starts with the full colours", () => {
    expect(isPalette("full") && isPalette("toned")).toBe(true);
    expect(isPalette("dark")).toBe(false);
    expect(currentPalette(fakeDoc(null))).toBe("full");
    expect(currentPalette(fakeDoc("nonsense"))).toBe("full");
  });

  it("sets the attribute and remembers it in a cookie", () => {
    const d = fakeDoc("full");
    applyPalette("toned", d);
    expect(currentPalette(d)).toBe("toned");
    expect(d.cookie).toContain("vo_palette=toned");
  });
});
