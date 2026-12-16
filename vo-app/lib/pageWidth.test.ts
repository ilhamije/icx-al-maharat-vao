import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";

// A docked chat pane takes 400 px from the page while the window stays wide. Page columns must therefore follow the page area (@container content),
// not the window (@media): with window rules the briefing's side list shrank to 0 px and the page scrolled sideways (found 2026-12-15).
const read = (path: string) => readFileSync(new URL(`../${path}`, import.meta.url), "utf8");

describe("page columns follow the page area", () => {
  it("no window rule wider than a phone sets a page's columns in office.css", () => {
    const loose = read("app/office.css").split("\n").filter((l) => {
      const w = l.match(/^@media \(max-width: (\d+)px\)/);
      return w !== null && Number(w[1]) > 800 && l.includes("grid-template-columns");
    });
    expect(loose).toEqual([]);
  });
  it("the page area is the container, and the details drawer lies above the floating chat pane", () => {
    const css = read("app/globals.css");
    expect(css).toContain(".main > .content { container: content / inline-size; }");
    const z = (re: RegExp) => Number(css.match(re)?.[1]);
    const pane = z(/chat-pane:not\(\[hidden\]\) \{ position: fixed; inset-inline-start: var\(--sidebar-w\); z-index: (\d+)/);
    expect(z(/\.drawer-scrim \{[^}]*z-index: (\d+)/)).toBeGreaterThan(pane);
    expect(z(/\n\.drawer \{[^}]*z-index: (\d+)/)).toBeGreaterThan(pane);
  });
  it("the findings list gives its titles a line of their own when the page area is narrow", () => {
    const css = read("app/globals.css");
    const block = css.match(/@container content \(max-width: 1000px\) \{\s*\.findings \{[\s\S]*?\n  \}/)?.[0] ?? "";
    expect(block).toContain(".finding-row .finding-main { grid-column: 1 / -1; grid-row: 2; }");
  });
});

// Found 2026-12-16 in Safari's engine at phone width.
describe("fields on a touch screen", () => {
  it("every field is 16px, whatever its own style says, so an iPhone does not zoom the page on focus", () => {
    const block = read("app/globals.css").match(/@media \(max-width: 800px\), \(pointer: coarse\) \{[\s\S]*?\n\}/)?.[0] ?? "";
    expect(block).toMatch(/input:not\(\[type="checkbox"\]\):not\(\[type="radio"\]\), select, textarea \{ font-size: 16px !important; \}/);
  });
  it("a month's bar does not grow with its label", () => {
    expect(read("app/office.css")).toMatch(/\.ib-colm \{[^}]*grid-template-columns: minmax\(0, 1fr\)/);
  });
});
