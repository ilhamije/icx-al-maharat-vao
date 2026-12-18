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
// One look since 2026-12-14 (the scope of work's Midnight), in two appearances.
const LOOKS: Record<string, Record<string, string>> = {
  "Midnight, dark": tokens(blockAfter(globals, ':root, html[data-appearance="dark"] {')),
  "Midnight, light": tokens(blockAfter(globals, 'html[data-appearance="light"] {')),
};
const TEXT = ["text", "muted", "brand", "danger", "ok", "warn"];
const SURFACES = ["bg", "surface", "surface-subtle", "accent-bg"];

describe.each(Object.entries(LOOKS))("contrast in %s", (_name, t) => {
  it("defines every colour that is checked", () => {
    for (const k of [...TEXT, ...SURFACES, "brand-contrast", "btn", "sb-bg", "sb-text", "sb-muted", "sb-strong"]) expect(t[k], `--${k}`).toMatch(/^#[0-9a-f]{6}$/i);
  });
  it("gives every text colour 4.5:1 on every surface", () => {
    const failures: string[] = [];
    for (const s of SURFACES) for (const f of TEXT) if (ratio(t[f], t[s]) < 4.5) failures.push(`${f} on ${s} = ${ratio(t[f], t[s]).toFixed(2)}`);
    expect(failures).toEqual([]);
  });
  it("gives the menu text 4.5:1 on the menu", () => {
    for (const f of ["sb-text", "sb-muted", "sb-strong"]) expect(ratio(t[f], t["sb-bg"]), f).toBeGreaterThanOrEqual(4.5);
  });
  it("gives the text on a filled button 4.5:1 (--btn: the buttons are flat since 2026-12-18, Odoo Midnight's #0073EA in dark)", () => {
    expect(ratio(t["brand-contrast"], t.btn)).toBeGreaterThanOrEqual(4.5);
  });
  it("gives the white count on a menu badge 4.5:1 (the scope's own blue and red were 3.2:1 and 3.0:1)", () => {
    for (const b of ["badge", "badge-red"]) expect(ratio("#ffffff", t[b]), b).toBeGreaterThanOrEqual(4.5);
  });
  it("gives the state colours on their own tints 4.5:1 (the pills)", () => {
    expect(ratio(t.ok, t["ok-bg"])).toBeGreaterThanOrEqual(4.5);
    expect(ratio(t.danger, t["review-bg"])).toBeGreaterThanOrEqual(4.5);
    expect(ratio(t["sev-med-text"], t["sev-med-bg"])).toBeGreaterThanOrEqual(4.5);
  });
});
