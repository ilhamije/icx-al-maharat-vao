// The mode of the Dashboard: three skins, chosen per user and saved on the account (users.theme). Since 2026-12-07 the chosen mode applies ONLY to
// the Dashboard content (a wrapper in OfficeView); the menu, the header and every other page are always Calm. The choice is kept in a cookie.
// The account wins on sign-in.
export type Skin = "calm" | "cyber" | "pixel";
export const SKINS: readonly Skin[] = ["calm", "cyber", "pixel"];
export const DEFAULT_SKIN: Skin = "calm";
export const SKIN_COOKIE = "vo_skin";

export function isSkin(v: unknown): v is Skin {
  return v === "calm" || v === "cyber" || v === "pixel";
}

// The part of the document this file touches, so a test can pass a stand-in (the test runner has no browser).
export type SkinDoc = { cookie: string };

export const SKIN_EVENT = "vo-skin"; // fired on window when the chosen mode changes, so the Dashboard repaints itself

// The mode the person chose (the cookie). Only the Dashboard content wears it.
export function currentSkin(doc: SkinDoc = document): Skin {
  const m = /(?:^|;\s*)vo_skin=([^;]*)/.exec(doc.cookie);
  return m && isSkin(m[1]) ? m[1] : DEFAULT_SKIN;
}

// Make a skin the chosen one in this browser: the cookie for the next page load, and tell the Dashboard.
export function applySkin(skin: Skin, doc: SkinDoc = document, target: EventTarget | null = typeof window === "undefined" ? null : window): void {
  doc.cookie = `${SKIN_COOKIE}=${skin}; path=/; max-age=31536000; samesite=lax`;
  target?.dispatchEvent(new Event(SKIN_EVENT));
}
