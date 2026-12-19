"use client";

import { useI18n } from "@/lib/i18n/provider";

// Shown while the session is being restored: the same frame as the real shell, so nothing jumps when it arrives.
export function ShellSkeleton() {
  const { t } = useI18n();
  return (
    <div className="shell" role="status" aria-busy="true" aria-label={t.shell.loading}>
      <nav className="rail" aria-hidden="true">
        {[0, 1, 2, 3, 4, 5].map((i) => <div key={i} className="skeleton skeleton-rail" />)}
      </nav>
      <div className="main">
        <header className="topbar" aria-hidden="true"><span className="top-brand"><b>{t.appName}</b></span><div className="spacer" /></header>
        <main className="content" aria-hidden="true">
          <div className="skeleton skeleton-title" />
          <div className="skeleton skeleton-block" />
          <div className="skeleton skeleton-block" />
        </main>
      </div>
    </div>
  );
}
