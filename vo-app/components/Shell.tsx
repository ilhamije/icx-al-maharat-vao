"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";
import { ChatWidget } from "@/components/ChatWidget";
import { NavIcon } from "@/components/NavIcon";
import { useAuth } from "@/lib/auth";
import { useI18n } from "@/lib/i18n/provider";
import { ChatDockProvider } from "@/lib/chatDock";
import { PageContextProvider } from "@/lib/pageContext";
import { groupOf, MENU_GROUPS, screensFor } from "@/lib/screens";
import { FreshnessBanner } from "./FreshnessBanner";
import { LanguageSwitcher } from "./LanguageSwitcher";
import { UserMenu } from "./UserMenu";

const COLLAPSED_KEY = "vo_sidebar_collapsed";

export function Shell({ children }: { children: React.ReactNode }) {
  const { me } = useAuth();
  const { t } = useI18n();
  const pathname = usePathname();
  const [open, setOpen] = useState(false); // the drawer on a phone
  const [collapsed, setCollapsed] = useState(false); // icons only, on a wide screen
  const [scrolled, setScrolled] = useState(false); // the header turns translucent with a blur once the page has moved (as in the Orbit template)
  const caps = me?.capabilities ?? [];
  const screens = screensFor(caps);

  useEffect(() => {
    const on = () => setScrolled(window.scrollY > 8);
    on();
    window.addEventListener("scroll", on, { passive: true });
    return () => window.removeEventListener("scroll", on);
  }, []);

  // The choice is a per-browser convenience: read after the first paint (so the server and the browser render the same), never required.
  useEffect(() => {
    try {
      setCollapsed(localStorage.getItem(COLLAPSED_KEY) === "1");
    } catch {
      // storage can be blocked; the menu then simply starts expanded
    }
  }, []);
  function toggleCollapsed() {
    setCollapsed((c) => {
      try {
        localStorage.setItem(COLLAPSED_KEY, c ? "0" : "1");
      } catch {
        // see above
      }
      return !c;
    });
  }

  return (
    <PageContextProvider>
      <ChatDockProvider>
      <div className="shell" data-collapsed={collapsed}>
        <nav className="sidebar" data-open={open} aria-label={t.shell.menu}>
          <div className="sidebar-top">
            <div className="brand">{t.appName}</div>
            <button
              type="button"
              className="sidebar-toggle"
              onClick={toggleCollapsed}
              aria-expanded={!collapsed}
              aria-label={collapsed ? t.shell.showMenu : t.shell.hideMenu}
              title={collapsed ? t.shell.showMenu : t.shell.hideMenu}
            >
              <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                <rect x="3" y="4" width="18" height="16" rx="2" />
                <path d="M9 4v16" />
              </svg>
            </button>
          </div>
          {MENU_GROUPS.map((g) => {
            const items = screens.filter((s) => groupOf(s.key) === g);
            if (items.length === 0) return null;
            const label = g === "work" ? t.shell.groupWork : g === "automation" ? t.shell.groupAutomation : t.shell.groupAdmin;
            return (
              <div className="nav-group" role="group" aria-label={label} key={g}>
                <div className="nav-group-label" aria-hidden="true">{label}</div>
                {items.map((s) => (
                  <Link
                    key={s.key}
                    href={s.path}
                    className="nav-link"
                    title={collapsed ? t.nav[s.key] : undefined}
                    aria-current={pathname === s.path ? "page" : undefined}
                    onClick={() => setOpen(false)}
                  >
                    <NavIcon name={s.key} />
                    <span className="nav-text">{t.nav[s.key]}</span>
                  </Link>
                ))}
              </div>
            );
          })}
        </nav>
        {open && <div className="scrim" onClick={() => setOpen(false)} aria-hidden="true" />}
        <div className="main">
          <header className="topbar" data-scrolled={scrolled}>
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
        {caps.includes("view_dashboards") && <ChatWidget />}
      </div>
      </ChatDockProvider>
    </PageContextProvider>
  );
}
