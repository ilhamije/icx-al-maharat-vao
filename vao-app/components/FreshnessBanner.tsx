"use client";

import { useEffect, useState } from "react";
import { apiFetch } from "@/lib/api";
import { fill } from "@/lib/findings";
import { useI18n } from "@/lib/i18n/provider";
import { bannerVisible, formatTime, type Freshness } from "@/lib/sync";

const EVERY_MS = 5 * 60 * 1000;

// Shown on every screen while the copy of the books is proven NOT to match the source. A failed request shows nothing:
// the banner must never claim a state it did not read.
export function FreshnessBanner() {
  const { t } = useI18n();
  const [f, setF] = useState<Freshness | null>(null);

  useEffect(() => {
    let live = true;
    const load = () =>
      apiFetch("/sync/freshness")
        .then(async (r) => (r.ok ? ((await r.json()) as Freshness) : null))
        .then((d) => live && setF(d))
        .catch(() => undefined);
    load();
    const id = setInterval(load, EVERY_MS);
    return () => {
      live = false;
      clearInterval(id);
    };
  }, []);

  if (!bannerVisible(f) || !f) return null;
  return (
    <div className="banner" role="alert">
      <strong>{t.sync.bannerTitle}</strong>{" "}
      <span dir="auto">
        {f.data_time ? fill(t.sync.bannerSince, { time: formatTime(f.data_time) }) : t.sync.bannerNever}
      </span>
    </div>
  );
}
