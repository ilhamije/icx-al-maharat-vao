import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";

// Text must reach 4.5:1 against every surface it is drawn on, in every look (WCAG AA). The colours are read from the real stylesheets, so a
// later edit of a token cannot quietly break this (found 2026-11-30: amber 3.6:1 in Calm, red 4.2:1 in Pixel).
const css = (f: string) => readFileSync(new URL(`../app/${f}`, import.meta.url), "utf8");

function tokens(block: string): Record<string, string> {
  const out: Record<string, string> = {};
  for (const m of block.matchAll(/--([\w-]+):\s*(#[0-9a-fA-F]{6})/g)) out[m[1]] = m[2];
  return out;
}
function blockAfter(source: string, marker: string): string {
  const start = source.indexOf(marker);
  expect(start).toBeGreaterThanOrEqual(0);
  return source.slice(start, source.indexOf("}", start));
}
function lum(hex: string): number {
  const [r, g, b] = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255).map((c) => (c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4));
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}
const ratio = (a: string, b: string): number => {
  const [hi, lo] = [lum(a), lum(b)].sort((x, y) => y - x);
  return (hi + 0.05) / (lo + 0.05);
};

const globals = css("globals.css");
const skins = css("skins.css");
const LOOKS: Record<string, Record<string, string>> = {
  "Calm, light": tokens(blockAfter(globals, ":root {")),
  "Calm, dark": tokens(blockAfter(globals, "@media (prefers-color-scheme: dark) {\n  :root {")),
  Cyberpunk: tokens(blockAfter(skins, '[data-office-skin="cyber"] {')),
  Pixel: tokens(blockAfter(skins, '[data-office-skin="pixel"] {')),
};
const TEXT = ["text", "muted", "brand", "danger", "ok", "warn"];
const SURFACES = ["bg", "surface", "accent-bg"];

describe.each(Object.entries(LOOKS))("contrast in %s", (_name, t) => {
  it("defines every colour that is checked", () => {
    for (const k of [...TEXT, ...SURFACES]) expect(t[k], `--${k}`).toMatch(/^#[0-9a-f]{6}$/i);
  });
  it("gives every text colour 4.5:1 on every surface", () => {
    const failures: string[] = [];
    for (const s of SURFACES) for (const f of TEXT) if (ratio(t[f], t[s]) < 4.5) failures.push(`${f} on ${s} = ${ratio(t[f], t[s]).toFixed(2)}`);
    expect(failures).toEqual([]);
  });
  it("gives the state colours 3:1 against the surface where they are drawn as shapes and outlines", () => {
    for (const f of ["danger", "ok", "warn", "brand"]) expect(ratio(t[f], t.surface), f).toBeGreaterThanOrEqual(3);
  });
});
