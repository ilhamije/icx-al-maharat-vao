"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useState } from "react";
import { useAuth } from "@/lib/auth";
import { useI18n } from "@/lib/i18n/provider";
import { screensFor } from "@/lib/screens";
import { FreshnessBanner } from "./FreshnessBanner";
import { LanguageSwitcher } from "./LanguageSwitcher";
import { UserMenu } from "./UserMenu";

export function Shell({ children }: { children: React.ReactNode }) {
  const { me } = useAuth();
  const { t } = useI18n();
  const pathname = usePathname();
  const [open, setOpen] = useState(false);
  const screens = screensFor(me?.capabilities ?? []);

  return (
    <div className="shell">
      <nav className="sidebar" data-open={open} aria-label={t.shell.menu}>
        <div className="brand">{t.appName}</div>
        {screens.map((s) => (
          <Link
            key={s.key}
            href={s.path}
            className="nav-link"
            aria-current={pathname === s.path ? "page" : undefined}
            onClick={() => setOpen(false)}
          >
            {t.nav[s.key]}
          </Link>
        ))}
      </nav>
      {open && <div className="scrim" onClick={() => setOpen(false)} aria-hidden="true" />}
      <div className="main">
        <header className="topbar">
          <button className="btn-quiet menu-btn" type="button" onClick={() => setOpen(true)} aria-label={t.shell.menu}>
            ☰
          </button>
          <div className="spacer" />
          <LanguageSwitcher />
          <UserMenu />
        </header>
        <FreshnessBanner />
        <main className="content">{children}</main>
      </div>
    </div>
  );
}
