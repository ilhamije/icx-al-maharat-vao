import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";

// Type rules that must not drift (2026-11-30). Read from the real stylesheets, like contrast.test.ts.
const css = (f: string) => readFileSync(new URL(`../app/${f}`, import.meta.url), "utf8");
const globals = css("globals.css");
const skins = css("skins.css");
const layout = readFileSync(new URL("../app/layout.tsx", import.meta.url), "utf8");

describe("type sizes", () => {
  it("no font-size under 12px anywhere in the stylesheets (13px for dense data rows is set by hand)", () => {
    const small: string[] = [];
    for (const [file, text] of [["globals.css", globals], ["skins.css", skins]] as const) {
      text.split("\n").forEach((line, i) => {
        for (const m of line.matchAll(/font-size:\s*([\d.]+)(px|rem|em)/g)) {
          const px = m[2] === "px" ? Number(m[1]) : Number(m[1]) * 16;
          if (px < 12) small.push(`${file}:${i + 1} ${m[0]} = ${px}px`);
        }
      });
    }
    expect(small).toEqual([]);
  });
});

describe("type tokens", () => {
  it("Calm defines every token: body, display, numbers, the audit wall font, tiny labels", () => {
    const root = globals.slice(globals.indexOf(":root {"), globals.indexOf("}", globals.indexOf(":root {")));
    for (const t of ["--font-body", "--font-display", "--font-num", "--num-features", "--font-wall", "--wall-size", "--font-tiny"]) expect(root, t).toContain(t + ":");
    expect(root).toContain("IBM Plex Mono"); // the audit wall
    expect(root).toMatch(/--wall-size:\s*13px/);
  });
  it("Cyberpunk: Orbitron for titles only, JetBrains Mono numbers with a slashed zero, no forced upper case, light letter-spacing", () => {
    const b = skins.slice(skins.indexOf('[data-office-skin="cyber"] {'), skins.indexOf("}", skins.indexOf('[data-office-skin="cyber"] {')));
    expect(b).toMatch(/--font-display:\s*"Orbitron"/);
    expect(b).toMatch(/--font-num:\s*"JetBrains Mono"/);
    expect(b).toMatch(/--num-features:\s*"zero"/);
    expect(skins).not.toMatch(/data-office-skin="cyber"\][^{]*\{[^}]*text-transform:\s*uppercase/);
    expect(skins).not.toMatch(/data-office-skin="cyber"[^{]*(\.btn|\.nav-link)[^{]*\{[^}]*letter-spacing:\s*\.0[3-9]/);
    expect(skins).toMatch(/h1, h2\) \{[^}]*letter-spacing: \.04em/);
    expect(skins).toMatch(/\.btn, \.office-seg button, \.chip\) \{[^}]*letter-spacing: \.02em/);
  });
  it("Pixel: Pixelify Sans for text, JetBrains Mono with a slashed zero for numbers, sizes 16 and 24, never Handjet", () => {
    const b = skins.slice(skins.indexOf('[data-office-skin="pixel"] {'), skins.indexOf("}", skins.indexOf('[data-office-skin="pixel"] {')));
    expect(b).toMatch(/--font-body:\s*"Pixelify Sans"/);
    expect(b).toMatch(/--font-num:\s*"JetBrains Mono"/);
    expect(b).toMatch(/--num-features:\s*"zero"/);
    expect(b).toMatch(/--font-tiny:\s*"Silkscreen"/);
    expect(skins).toMatch(/data-office-skin="pixel"\] \{ font-size: 16px/);
    expect(skins).toMatch(/data-office-skin="pixel"\] h1 \{ font-size: 24px/);
  });
  it("Changa and Handjet are gone, from the styles and from the layout", () => {
    for (const text of [globals, skins, layout]) expect(text).not.toMatch(/Changa|Handjet/i);
  });
  it("the number class reads left to right, in the number font, with the look's font features", () => {
    const rule = globals.match(/\.num \{[^}]*\}/)?.[0] ?? "";
    expect(rule).toContain("font-family: var(--font-num)");
    expect(rule).toContain("direction: ltr");
    expect(rule).toContain("unicode-bidi: isolate");
    expect(rule).toContain("font-feature-settings: var(--num-features)");
    expect(rule).not.toContain("font-variant-numeric"); // it would be merged into font-feature-settings and could replace the slashed zero
  });
  it("no other rule on .num sets font features: the older one did, and replaced the slashed zero with plain tabular digits (found 2026-11-30)", () => {
    const rules = [...globals.matchAll(/(^|\n)\.num \{[^}]*\}/g)].map((m) => m[0]);
    expect(rules).toHaveLength(1);
    expect(globals).not.toMatch(/\.num\s*\{[^}]*font-variant-numeric/);
    expect(globals).toContain('--num-features: "tnum"'); // Calm: tabular digits
    expect(skins.match(/--num-features: "zero", "tnum"/g)).toHaveLength(2); // Cyberpunk and Pixel: slashed zero and tabular digits
  });
  it("amounts and ids are not drawn in the system monospace any more", () => {
    expect(globals).not.toMatch(/ui-monospace, monospace;\s*\}/);
    expect(globals.match(/\.scene \.sc-(row|dtx|wt)[^}]*ui-monospace/)).toBeNull();
  });
  it("letter-spacing and upper case on labels are English only (spacing breaks Arabic joins)", () => {
    expect(globals).toMatch(/html\[lang="en"\] \.scene \.sc-zt \{ letter-spacing/);
    expect(globals).toMatch(/html\[lang="en"\] \.sample-tag \{ text-transform: uppercase/);
  });
});
