"use client";

import { useRouter } from "next/navigation";
import { apiFetch } from "@/lib/api";
import { setLangCookie, useAuth } from "@/lib/auth";
import type { Lang } from "@/lib/i18n";
import { useI18n } from "@/lib/i18n/provider";

export function LanguageSwitcher() {
  const { lang, t } = useI18n();
  const { status } = useAuth();
  const router = useRouter();

  async function choose(next: Lang) {
    if (next === lang) return;
    setLangCookie(next);
    router.refresh(); // the server layout re-reads the cookie: lang, dir and all text change
    if (status === "authed") {
      // Save it on the account so it follows the user to another device. Failure is harmless.
      apiFetch("/me", { method: "PATCH", body: JSON.stringify({ language: next }) }).catch(() => {});
    }
  }

  return (
    <div className="lang-switch" role="group" aria-label={t.language}>
      {(["ar", "en"] as const).map((l) => (
        <button key={l} type="button" lang={l} aria-pressed={lang === l} onClick={() => choose(l)}>
          {t.languageName[l]}
        </button>
      ))}
    </div>
  );
}
