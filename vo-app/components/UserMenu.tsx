"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { useAuth } from "@/lib/auth";
import { useI18n } from "@/lib/i18n/provider";

function initials(name: string): string {
  const parts = name.trim().split(/\s+/).filter(Boolean);
  return ((parts[0]?.[0] ?? "?") + (parts.length > 1 ? parts[parts.length - 1][0] : "")).toUpperCase();
}

// Avatar and name in the header; the role, My settings and Sign out are inside.
export function UserMenu() {
  const { me, signOut } = useAuth();
  const { t } = useI18n();
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const away = (e: MouseEvent) => { if (!box.current?.contains(e.target as Node)) setOpen(false); };
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") setOpen(false); };
    document.addEventListener("mousedown", away);
    document.addEventListener("keydown", esc);
    box.current?.querySelector<HTMLElement>('[role="menuitem"]')?.focus();
    return () => { document.removeEventListener("mousedown", away); document.removeEventListener("keydown", esc); };
  }, [open]);

  if (!me) return null;
  return (
    <div className="user-menu" ref={box}>
      <button type="button" className="user-btn" aria-haspopup="menu" aria-expanded={open} onClick={() => setOpen((o) => !o)}>
        <span className="avatar" aria-hidden="true">{initials(me.full_name)}</span>
        <span className="who">
          {me.full_name}
          <small>{t.roles[me.role]}</small>
        </span>
        <span aria-hidden="true">▾</span>
      </button>
      {open && (
        <div className="menu" role="menu" aria-label={me.full_name}>
          <p className="menu-role" role="presentation">{me.email} · {t.roles[me.role]}</p>
          <Link role="menuitem" className="menu-item" href="/settings" onClick={() => setOpen(false)}>{t.nav.settings}</Link>
          <button type="button" role="menuitem" className="menu-item" onClick={signOut}>{t.shell.logout}</button>
        </div>
      )}
    </div>
  );
}
