"use client";

import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import * as api from "./api";
import { LANG_COOKIE } from "./i18n";
import { clearSessionHint, setSessionHint } from "./sessionHint";
import { applySkin, currentSkin } from "./theme";
import { useI18n } from "./i18n/provider";

type Status = "loading" | "authed" | "anon" | "offline";
type Ctx = {
  status: Status;
  me: api.Me | null;
  signIn: (email: string, password: string) => Promise<void>;
  signOut: () => Promise<void>;
  retry: () => void;
};

const AuthContext = createContext<Ctx | null>(null);

export function setLangCookie(lang: string) {
  document.cookie = `${LANG_COOKIE}=${lang}; path=/; max-age=31536000; samesite=lax`;
}

function hasLangCookie() {
  return document.cookie.split("; ").some((c) => c.startsWith(`${LANG_COOKIE}=`));
}

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [status, setStatus] = useState<Status>("loading");
  const [me, setMe] = useState<api.Me | null>(null);
  const router = useRouter();
  const { lang } = useI18n();

  const load = useCallback(async () => {
    let user: api.Me | null;
    try {
      user = await api.fetchMe();
    } catch {
      // The server could not be reached: that is not the same as being signed out.
      setStatus("offline");
      return;
    }
    setMe(user);
    setStatus(user ? "authed" : "anon");
    if (user) setSessionHint();
    else clearSessionHint();
    // The look saved on the account wins over whatever this browser had (another person may have used it before).
    if (user && user.theme !== currentSkin()) applySkin(user.theme);
    // On a new device (no language cookie yet) adopt the language saved on the account.
    if (user && !hasLangCookie() && user.language !== lang) {
      setLangCookie(user.language);
      router.refresh();
    }
  }, [lang, router]);

  const restore = useCallback(async () => {
    if (await api.refreshAccess()) await load();
    else if (api.refreshWasOffline()) setStatus("offline");
    else {
      clearSessionHint();
      setStatus("anon");
    }
  }, [load]);

  useEffect(() => {
    // Restore the session from the refresh cookie after a page load.
    void restore();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const retry = useCallback(() => {
    setStatus("loading");
    void restore();
  }, [restore]);

  const signIn = useCallback(
    async (email: string, password: string) => {
      await api.login(email, password);
      await load();
    },
    [load],
  );

  const signOut = useCallback(async () => {
    await api.logout();
    clearSessionHint();
    setMe(null);
    setStatus("anon");
    router.replace("/login");
  }, [router]);

  const value = useMemo(() => ({ status, me, signIn, signOut, retry }), [status, me, signIn, signOut, retry]);
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): Ctx {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth outside AuthProvider");
  return ctx;
}
