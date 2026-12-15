// The colours of the whole app (2026-12-14, Ilham): "full" is the Diwan look as built (each figure and age in its own colour), the default;
// "toned" calms it down: one accent colour, red only for what needs attention, flat buttons without the glow, English page titles in the text
// font. Chosen under My settings. Like dark and light (lib/appearance.ts) it is a per-browser choice kept in a cookie, so the root layout sets
// it on <html> before the first paint (no flash of the other colours); it is not saved on the account.
export type Palette = "full" | "toned";
export const PALETTES: readonly Palette[] = ["full", "toned"];
export const DEFAULT_PALETTE: Palette = "full";
export const PALETTE_COOKIE = "vo_palette";

export function isPalette(v: unknown): v is Palette {
  return v === "full" || v === "toned";
}

// The part of the document this touches, so a test can pass a stand-in.
export type PaletteDoc = { cookie: string; documentElement: { setAttribute(name: string, value: string): void; getAttribute(name: string): string | null } };

export function currentPalette(doc: PaletteDoc = document): Palette {
  const v = doc.documentElement.getAttribute("data-palette");
  return isPalette(v) ? v : DEFAULT_PALETTE;
}

export function applyPalette(p: Palette, doc: PaletteDoc = document): void {
  doc.documentElement.setAttribute("data-palette", p);
  doc.cookie = `${PALETTE_COOKIE}=${p}; path=/; max-age=31536000; samesite=lax`;
}
