import { describe, expect, it } from "vitest";
import { dirFor, dictionaries, DEFAULT_LANG } from "./index";

function paths(o: unknown, prefix = ""): string[] {
  if (typeof o !== "object" || o === null) return [prefix];
  return Object.entries(o).flatMap(([k, v]) => paths(v, prefix ? `${prefix}.${k}` : k));
}

describe("translations", () => {
  it("Arabic and English have exactly the same keys", () => {
    expect(paths(dictionaries.ar).sort()).toEqual(paths(dictionaries.en).sort());
  });
  it("no empty strings", () => {
    for (const lang of ["ar", "en"] as const) {
      const flat = JSON.stringify(dictionaries[lang]);
      expect(flat).not.toContain('""');
    }
  });
  it("Arabic is the default and is right to left", () => {
    expect(DEFAULT_LANG).toBe("ar");
    expect(dirFor("ar")).toBe("rtl");
    expect(dirFor("en")).toBe("ltr");
  });
});
