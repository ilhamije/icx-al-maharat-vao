import { existsSync, readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import manifest from "../app/manifest";
import { applyAppearance, THEME_COLOR } from "./appearance";
import { needsLogin } from "./sessionHint";

// Installing on a phone: the files named exist in the size they claim, and a phone can fetch them without a session.
const file = (p: string) => new URL(`../${p}`, import.meta.url);
const size = (p: string) => {
  const b = readFileSync(file(p)); // PNG: width and height are at bytes 16 and 20
  return `${b.readUInt32BE(16)}x${b.readUInt32BE(20)}`;
};

describe("phone install", () => {
  it("every manifest icon exists, has its size, and needs no sign-in", () => {
    for (const i of manifest().icons ?? []) {
      expect(existsSync(file(`public${i.src}`)), i.src).toBe(true);
      expect(size(`public${i.src}`)).toBe(i.sizes);
      expect(needsLogin(i.src, false), i.src).toBe(false);
    }
  });
  it("the iPhone icon is 180 px and needs no sign-in", () => {
    expect(size("app/apple-icon.png")).toBe("180x180");
    expect(needsLogin("/apple-icon.png", false)).toBe(false);
  });
  it("opens as an app named Virtual Office", () => {
    expect(manifest()).toMatchObject({ name: "Virtual Office", short_name: "Virtual Office", display: "standalone", start_url: "/" });
  });
  it("the status bar colour is the page background of each look, and follows the switch", () => {
    const css = readFileSync(file("app/globals.css"), "utf8");
    for (const c of Object.values(THEME_COLOR)) expect(css).toContain(`--bg: ${c};`);
    const set: string[] = [];
    applyAppearance("light", { cookie: "", documentElement: { setAttribute: () => {}, getAttribute: () => null }, querySelector: () => ({ setAttribute: (_n, v) => { set.push(v); } }) });
    expect(set).toEqual([THEME_COLOR.light]);
  });
});
