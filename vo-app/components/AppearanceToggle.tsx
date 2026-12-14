"use client";

import { useEffect, useState } from "react";
import { applyAppearance, currentAppearance, otherAppearance, type Appearance } from "@/lib/appearance";
import { useI18n } from "@/lib/i18n/provider";

// Dark or light, for the whole app (Midnight). The button names what it switches to.
export function AppearanceToggle() {
  const { t } = useI18n();
  const [now, setNow] = useState<Appearance | null>(null);
  useEffect(() => setNow(currentAppearance()), []);
  if (!now) return <span className="appearance-toggle" aria-hidden="true" />; // same size before the browser has read it
  const next = otherAppearance(now);
  const label = next === "light" ? t.appearance.toLight : t.appearance.toDark;
  return (
    <button type="button" className="appearance-toggle" onClick={() => { applyAppearance(next); setNow(next); }} aria-label={label} title={label}>
      <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false">
        {next === "light" ? (
          <>
            <circle cx="12" cy="12" r="4" />
            <path d="M12 2v2M12 20v2M4.93 4.93l1.41 1.41M17.66 17.66l1.41 1.41M2 12h2M20 12h2M4.93 19.07l1.41-1.41M17.66 6.34l1.41-1.41" />
          </>
        ) : (
          <path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z" />
        )}
      </svg>
    </button>
  );
}
