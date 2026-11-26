import { ar } from "./ar";
import { en, type Messages } from "./en";

export type Lang = "ar" | "en";
export const DEFAULT_LANG: Lang = "ar"; // Arabic first, English is the switch
export const LANG_COOKIE = "vao_lang";

export const dictionaries: Record<Lang, Messages> = { ar, en };

export function isLang(v: unknown): v is Lang {
  return v === "ar" || v === "en";
}

export function dirFor(lang: Lang): "rtl" | "ltr" {
  return lang === "ar" ? "rtl" : "ltr";
}

export type { Messages };
