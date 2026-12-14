"use client";

import { useEffect, useState } from "react";
import { usePolling } from "@/lib/polling";
import { apiFetch } from "@/lib/api";
import { fill } from "@/lib/findings";
import { useI18n } from "@/lib/i18n/provider";
import { BANNER_HIDDEN_KEY, bannerHidden, bannerKey, bannerVisible, formatTime, type Freshness } from "@/lib/sync";

const EVERY_MS = 5 * 60 * 1000;

// Shown on every screen while the copy of the books is proven NOT to match the source. A failed request shows nothing:
// the banner must never claim a state it did not read. It can be hidden for the rest of the browser session (lib/sync.ts bannerKey).
export function FreshnessBanner() {
  const { t, lang } = useI18n();
  const [f, setF] = useState<Freshness | null>(null);
  const [hidden, setHidden] = useState<string | null>(null);

  useEffect(() => {
    try {
      setHidden(sessionStorage.getItem(BANNER_HIDDEN_KEY));
    } catch {
      // storage blocked: the banner simply shows
    }
  }, []);

  usePolling(async () => {
    try {
      const r = await apiFetch("/sync/freshness");
      setF(r.ok ? ((await r.json()) as Freshness) : null);
      return r.ok;
    } catch {
      return false;
    }
  }, EVERY_MS);

  if (!bannerVisible(f) || !f || bannerHidden(f, hidden)) return null;

  function hide(fresh: Freshness) {
    const key = bannerKey(fresh);
    setHidden(key);
    try {
      sessionStorage.setItem(BANNER_HIDDEN_KEY, key);
    } catch {
      // storage blocked: hidden until the page is reloaded
    }
  }

  return (
    <div className="banner banner-dismissable" role="alert">
      <p>
        <strong>{t.sync.bannerTitle}</strong>{" "}
        <span dir="auto">
          {f.data_time ? fill(t.sync.bannerSince, { time: formatTime(f.data_time, lang) }) : t.sync.bannerNever}
        </span>
      </p>
      <button type="button" className="icon-btn banner-close" onClick={() => hide(f)} aria-label={t.sync.bannerHide} title={t.sync.bannerHide}>
        ×
      </button>
    </div>
  );
}
