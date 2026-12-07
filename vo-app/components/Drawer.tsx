"use client";

import { useEffect, useRef } from "react";
import { useI18n } from "@/lib/i18n/provider";

// A details panel that slides in at the end of the line (the right in English, the left in Arabic). Escape closes it, focus moves into it when it
// opens and goes back to whatever opened it when it closes. It holds the details of one table row; the table stays visible behind it.
export function Drawer({ title, onClose, children }: { title: string; onClose: () => void; children: React.ReactNode }) {
  const { t } = useI18n();
  const closeRef = useRef<HTMLButtonElement>(null);
  const opener = useRef<Element | null>(null);

  useEffect(() => {
    opener.current = document.activeElement;
    closeRef.current?.focus();
    return () => {
      if (opener.current instanceof HTMLElement && opener.current.isConnected) opener.current.focus();
    };
  }, []);

  return (
    <>
      <div className="drawer-scrim" onClick={onClose} aria-hidden="true" />
      <aside
        className="drawer"
        role="dialog"
        aria-label={title}
        onKeyDown={(e) => {
          if (e.key === "Escape") {
            e.stopPropagation();
            onClose();
          }
        }}
      >
        <header className="drawer-head">
          <h2>{title}</h2>
          <button ref={closeRef} type="button" className="btn-quiet" onClick={onClose} aria-label={t.lists.detailsClose}>×</button>
        </header>
        <div className="drawer-body">{children}</div>
      </aside>
    </>
  );
}
