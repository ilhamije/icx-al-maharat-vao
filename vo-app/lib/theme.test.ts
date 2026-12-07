import { describe, expect, it } from "vitest";
import { DEFAULT_SKIN, SKINS, SKIN_EVENT, applySkin, currentSkin, isSkin, type SkinDoc } from "./theme";

describe("skins", () => {
  it("knows exactly the three skins and Calm is the default", () => {
    expect(SKINS).toEqual(["calm", "cyber", "pixel"]);
    expect(DEFAULT_SKIN).toBe("calm");
    expect(isSkin("pixel")).toBe(true);
    expect(isSkin("neon")).toBe(false);
    expect(isSkin(undefined)).toBe(false);
  });
});

describe("the chosen mode", () => {
  it("is kept in the cookie, read back, and announced to the Dashboard", () => {
    const doc: SkinDoc = { cookie: "" };
    const seen: string[] = [];
    const target = new EventTarget();
    target.addEventListener(SKIN_EVENT, () => seen.push(currentSkin(doc)));
    expect(currentSkin(doc)).toBe("calm"); // nothing chosen: the default
    applySkin("cyber", doc, target);
    expect(doc.cookie).toContain("vo_skin=cyber");
    expect(currentSkin(doc)).toBe("cyber");
    expect(seen).toEqual(["cyber"]);
  });
  it("does not trust an unknown cookie value", () => {
    expect(currentSkin({ cookie: "vo_skin=bogus; path=/" })).toBe("calm");
  });
});
