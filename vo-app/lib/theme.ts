// The look of the app: three skins, chosen per user and saved on the account (users.theme). The skin is also kept in a cookie so the server
// layout can paint the right one before any script runs (no flash), and so the sign-in page keeps it. The account wins on sign-in.
export type Skin = "calm" | "cyber" | "pixel";
export const SKINS: readonly Skin[] = ["calm", "cyber", "pixel"];
export const DEFAULT_SKIN: Skin = "calm";
export const SKIN_COOKIE = "vo_skin";

export function isSkin(v: unknown): v is Skin {
  return v === "calm" || v === "cyber" || v === "pixel";
}

// The part of the document this file touches, so a test can pass a stand-in (the test runner has no browser).
export type SkinDoc = { cookie: string; documentElement: { getAttribute(n: string): string | null; setAttribute(n: string, v: string): void } };

// Make a skin the current one in this browser: the attribute for this page, the cookie for the next page load.
export function applySkin(skin: Skin, doc: SkinDoc = document): void {
  doc.cookie = `${SKIN_COOKIE}=${skin}; path=/; max-age=31536000; samesite=lax`;
  doc.documentElement.setAttribute("data-skin", skin);
}

export function currentSkin(doc: SkinDoc = document): Skin {
  const v = doc.documentElement.getAttribute("data-skin");
  return isSkin(v) ? v : DEFAULT_SKIN;
}
