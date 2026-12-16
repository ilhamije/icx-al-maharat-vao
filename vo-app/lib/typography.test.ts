import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";

// Type rules that must not drift (rewritten 2026-12-14 with the one look of the scope of work). Read from the real stylesheets and components.
// The complaint they answer: lines next to each other in slightly different sizes (about 30 sizes were in use) are tiring to read.
const read = (path: string) => readFileSync(new URL(`../${path}`, import.meta.url), "utf8");
const globals = read("app/globals.css");
const office = read("app/office.css");
const SHEETS = [["globals.css", globals], ["office.css", office]] as const;
const SCALE: Record<string, number> = { "--fs-xs": 12, "--fs-sm": 13, "--fs-base": 14, "--fs-md": 15, "--fs-lg": 17, "--fs-xl": 20, "--fs-2xl": 24, "--fs-3xl": 28, "--fs-display": 56 };
const rootBlock = globals.slice(globals.indexOf(":root {"), globals.indexOf("}", globals.indexOf(":root {")));

describe("one type scale", () => {
  it("defines the scale once, in the root tokens", () => {
    for (const [k, px] of Object.entries(SCALE)) expect(rootBlock, k).toMatch(new RegExp(`${k}:\\s*${px}px`));
    for (const k of ["--lh-tight", "--lh-snug", "--lh-body"]) expect(rootBlock, k).toContain(k + ":");
  });
  it("every font-size in the stylesheets is a token of the scale (the only literal: 16px in a phone's fields, against iOS zoom)", () => {
    const loose: string[] = [];
    for (const [file, text] of SHEETS) {
      text.split("\n").forEach((line, i) => {
        if (/^\s*(--fs-|html\[lang="ar"\] \{)/.test(line) || /^\s*:root/.test(line)) return; // the token definitions themselves
        for (const m of line.matchAll(/font-size:\s*([^;}]+)/g)) {
          const v = m[1].trim();
          if (/^var\(--fs-[a-z0-9]+\)$/.test(v)) continue;
          if (v === "16px !important" && /^\s*input:not\(.*\), select, textarea \{/.test(line)) continue;
          loose.push(`${file}:${i + 1} font-size: ${v}`);
        }
      });
    }
    expect(loose).toEqual([]);
  });
  it("no component sets a font size inline", () => {
    for (const f of ["components/EvidenceTable.tsx", "app/global-error.tsx", "components/OfficeMoney.tsx", "components/OfficeRooms.tsx"]) {
      expect(read(f), f).not.toMatch(/fontSize/);
    }
  });
  it("nothing is smaller than 12px, and Arabic is set one step larger with more line height", () => {
    expect(Math.min(...Object.values(SCALE))).toBe(12);
    const ar = globals.slice(globals.indexOf('html[lang="ar"] {'), globals.indexOf("}", globals.indexOf('html[lang="ar"] {')));
    expect(ar).toMatch(/--fs-base:\s*15px/);
    expect(ar).toMatch(/--fs-xs:\s*13px/);
    expect(ar).toMatch(/--lh-body:\s*1\.[7-9]/);
  });
  it("the body reads at the base size with the body line height", () => {
    const body = globals.match(/\nbody \{[^}]*\}/)?.[0] ?? "";
    expect(body).toContain("font-size: var(--fs-base)");
    expect(body).toContain("line-height: var(--lh-body)");
  });
  it("small text is one size, wherever it comes from (<small> and .small)", () => {
    expect(globals).toMatch(/small, \.small \{ font-size: var\(--fs-sm\)/);
  });
});

describe("one look", () => {
  it("the old looks are gone: no Calm, Cyberpunk or Pixel, no skin attribute, no Changa or Handjet", () => {
    const layout = read("app/layout.tsx");
    for (const text of [globals, office, layout]) {
      expect(text).not.toMatch(/data-skin|data-office-skin|Orbitron|Pixelify|Silkscreen|Changa|Handjet/);
    }
  });
  it("upper case and letter-spaced mono labels are for English only (they break the joins of Arabic)", () => {
    for (const [file, text] of SHEETS) {
      text.split("\n").forEach((line, i) => {
        if (/text-transform:\s*uppercase/.test(line)) expect(line, `${file}:${i + 1}`).toMatch(/html\[lang="en"\]/);
      });
    }
  });
});

describe("numbers", () => {
  it("the number class reads left to right, in the number font, with tabular digits from the token", () => {
    const rule = globals.match(/\.num \{[^}]*\}/)?.[0] ?? "";
    expect(rule).toContain("font-family: var(--font-num)");
    expect(rule).toContain("direction: ltr");
    expect(rule).toContain("unicode-bidi: isolate");
    expect(rule).toContain("font-feature-settings: var(--num-features)");
    expect(rule).not.toContain("font-variant-numeric");
    expect(globals).toContain('--num-features: "tnum"');
    expect([...globals.matchAll(/(^|\n)\.num \{[^}]*\}/g)]).toHaveLength(1);
  });
});
