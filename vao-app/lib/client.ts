import type { Lang } from "@/lib/i18n";

// Per-client text comes from build-time environment variables, never from the code, so the same
// image serves any client. Empty means "show the generic wording".
// (Next.js inlines NEXT_PUBLIC_* only when written out in full, so no dynamic lookup here.)
const NAME_EN = process.env.NEXT_PUBLIC_CLIENT_NAME_EN ?? "";
const NAME_AR = process.env.NEXT_PUBLIC_CLIENT_NAME_AR ?? "";

export function clientName(lang: Lang): string {
  return (lang === "ar" ? NAME_AR : NAME_EN).trim();
}
