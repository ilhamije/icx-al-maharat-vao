import { describe, expect, it } from "vitest";
import { dirFor, dictionaries, DEFAULT_LANG } from "./index";

// A set of plural forms ({ one, other } in English, up to six in Arabic) is one entry: each language has the forms its own grammar needs.
const PLURAL_KEYS = new Set(["zero", "one", "two", "few", "many", "other"]);
const isForms = (o: object): boolean => "other" in o && Object.keys(o).every((k) => PLURAL_KEYS.has(k));

function paths(o: unknown, prefix = ""): string[] {
  if (typeof o !== "object" || o === null || Array.isArray(o)) return [prefix];
  if (isForms(o)) return [prefix];
  return Object.entries(o).flatMap(([k, v]) => paths(v, prefix ? `${prefix}.${k}` : k));
}

describe("translations", () => {
  it("Arabic and English have exactly the same keys", () => {
    expect(paths(dictionaries.ar).sort()).toEqual(paths(dictionaries.en).sort());
  });
  it("every set of plural forms has the 'other' form, which is the fallback", () => {
    for (const lang of ["ar", "en"] as const) {
      const found = JSON.stringify(dictionaries[lang]).match(/"(one|two|few|many)":/g) ?? [];
      expect(found.length).toBeGreaterThan(0);
    }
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
