// The appearance of the whole app (Midnight, 2026-12-14): dark (default, as in the scope of work) or light. A per-browser convenience kept in a
// cookie, so the root layout can set it on <html> before the first paint (no flash of the wrong colours). Not saved on the account: the
// account's `theme` is the Dashboard mode (calm, cyber, pixel), a separate choice.
export type Appearance = "dark" | "light";
export const DEFAULT_APPEARANCE: Appearance = "dark";
export const APPEARANCE_COOKIE = "vo_appearance";

export function isAppearance(v: unknown): v is Appearance {
  return v === "dark" || v === "light";
}

export const otherAppearance = (a: Appearance): Appearance => (a === "dark" ? "light" : "dark");

// The part of the document this touches, so a test can pass a stand-in.
export type AppearanceDoc = { cookie: string; documentElement: { setAttribute(name: string, value: string): void; getAttribute(name: string): string | null } };

export function currentAppearance(doc: AppearanceDoc = document): Appearance {
  const v = doc.documentElement.getAttribute("data-appearance");
  return isAppearance(v) ? v : DEFAULT_APPEARANCE;
}

export function applyAppearance(a: Appearance, doc: AppearanceDoc = document): void {
  doc.documentElement.setAttribute("data-appearance", a);
  doc.cookie = `${APPEARANCE_COOKIE}=${a}; path=/; max-age=31536000; samesite=lax`;
}
