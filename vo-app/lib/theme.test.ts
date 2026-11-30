import { describe, expect, it } from "vitest";
import { DEFAULT_SKIN, SKINS, applySkin, currentSkin, isSkin, type SkinDoc } from "./theme";

function fakeDoc(): SkinDoc {
  const attrs: Record<string, string> = {};
  return {
    cookie: "",
    documentElement: { getAttribute: (n) => attrs[n] ?? null, setAttribute: (n, v) => void (attrs[n] = v) },
  };
}

describe("skins", () => {
  it("knows exactly the three skins and Calm is the default", () => {
    expect(SKINS).toEqual(["calm", "cyber", "pixel"]);
    expect(DEFAULT_SKIN).toBe("calm");
    expect(isSkin("pixel")).toBe(true);
    expect(isSkin("neon")).toBe(false);
    expect(isSkin(undefined)).toBe(false);
  });
});

describe("applying a skin in the browser", () => {
  it("sets the attribute and the cookie, and reads the attribute back", () => {
    const doc = fakeDoc();
    expect(currentSkin(doc)).toBe("calm"); // nothing set: the default
    applySkin("cyber", doc);
    expect(doc.documentElement.getAttribute("data-skin")).toBe("cyber");
    expect(doc.cookie).toContain("vo_skin=cyber");
    expect(currentSkin(doc)).toBe("cyber");
  });
  it("does not trust an unknown attribute value", () => {
    const doc = fakeDoc();
    doc.documentElement.setAttribute("data-skin", "bogus");
    expect(currentSkin(doc)).toBe("calm");
  });
});
