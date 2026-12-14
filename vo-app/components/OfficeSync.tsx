"use client";

import { Nums } from "@/components/Nums";
import { formatDateTime, formatRelative } from "@/lib/format";
import { useI18n } from "@/lib/i18n/provider";
import type { SyncView } from "@/lib/officeState";

// "Synced from Odoo · last sync <time>". The books here are a synced copy, so every panel of Odoo data says how fresh it is. Amber with a warning
// icon when the copy is stale or not yet checked; plain when it is up to date. Compact (the Office head): "2 minutes ago", the full time on hover. `view` null = not read yet: nothing is claimed.
export function OfficeSync({ view, time, compact = false }: { view: SyncView | null; time: string | null; compact?: boolean }) {
  const { t, lang } = useI18n();
  const s = t.office.sync;
  if (!view) return null;
  const warn = view === "stale" || view === "unproven";
  const state = view === "fresh" ? s.fresh : view === "unproven" ? s.unproven : view === "stale" ? s.stale : "";
  return (
    <span className={`of-sync${warn || view === "never" ? " of-sync-warn" : ""}`} role="status" title={time ? formatDateTime(time, lang) : undefined}>
      <svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false">
        {warn || view === "never" ? (
          <>
            <path d="M10.29 3.86 1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z" />
            <path d="M12 9v4" />
            <path d="M12 17h.01" />
          </>
        ) : (
          <>
            <path d="M23 4v6h-6" />
            <path d="M1 20v-6h6" />
            <path d="M3.51 9a9 9 0 0 1 14.85-3.36L23 10" />
            <path d="M1 14l4.64 4.36A9 9 0 0 0 20.49 15" />
          </>
        )}
      </svg>
      {view === "never" ? (
        <span>{s.never}</span>
      ) : (
        <span>
          {s.prefix} <Nums text={time ? (compact ? formatRelative(time, lang) : formatDateTime(time, lang)) : t.office.kpi.unavailable} />
          {!compact && state && <> · {state}</>}
        </span>
      )}
    </span>
  );
}
