"use client";

import { useState } from "react";
import { usePolling } from "@/lib/polling";
import { apiFetch } from "@/lib/api";
import { fill } from "@/lib/findings";
import { useI18n } from "@/lib/i18n/provider";
import { bannerVisible, formatTime, type Freshness } from "@/lib/sync";

const EVERY_MS = 5 * 60 * 1000;

// Shown on every screen while the copy of the books is proven NOT to match the source. A failed request shows nothing:
// the banner must never claim a state it did not read.
export function FreshnessBanner() {
  const { t, lang } = useI18n();
  const [f, setF] = useState<Freshness | null>(null);

  usePolling(async () => {
    try {
      const r = await apiFetch("/sync/freshness");
      setF(r.ok ? ((await r.json()) as Freshness) : null);
      return r.ok;
    } catch {
      return false;
    }
  }, EVERY_MS);

  if (!bannerVisible(f) || !f) return null;
  return (
    <div className="banner" role="alert">
      <strong>{t.sync.bannerTitle}</strong>{" "}
      <span dir="auto">
        {f.data_time ? fill(t.sync.bannerSince, { time: formatTime(f.data_time, lang) }) : t.sync.bannerNever}
      </span>
    </div>
  );
}
