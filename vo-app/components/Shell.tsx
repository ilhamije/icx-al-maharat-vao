"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { ChatWidget } from "@/components/ChatWidget";
import { NavIcon } from "@/components/NavIcon";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useI18n } from "@/lib/i18n/provider";
import { ChatDockProvider, ChatPaneSlot } from "@/lib/chatDock";
import { AppearanceToggle } from "@/components/AppearanceToggle";
import { ChatToggle } from "./ChatToggle";
import { PageContextProvider } from "@/lib/pageContext";
import { countText } from "@/lib/plural";
import { usePolling } from "@/lib/polling";
import { groupOf, isCurrent, MENU_GROUPS, screensFor, type Screen, type ScreenKey } from "@/lib/screens";
import { UNREAD_EVENT } from "@/lib/messenger";
import { FreshnessBanner } from "./FreshnessBanner";
import { LanguageSwitcher } from "./LanguageSwitcher";
import { UserMenu } from "./UserMenu";

const COLLAPSED_KEY = "vo_sidebar_collapsed";
const COUNTS_MS = 60_000;
const MESSENGER_MS = 20_000;

// The open findings per severity (GET /findings sends them with any page of the list), for the menu's badges. Null until read or when the
// person may not see findings; a failed read shows no badge rather than an old one.
function useOpenCounts(enabled: boolean) {
  const [counts, setCounts] = useState<{ high: number; medium: number } | null>(null);
  const read = useCallback(async (): Promise<boolean> => {
    if (!enabled) return true;
    try {
      const r = await apiFetch("/findings?limit=1");
      if (!r.ok) throw new Error(String(r.status));
      const b = (await r.json()) as { open_counts?: { high: number; medium: number } };
      setCounts(b.open_counts ?? null);
      return true;
    } catch {
      setCounts(null);
      return false;
    }
  }, [enabled]);
  usePolling(read, COUNTS_MS);
  return enabled ? counts : null;
}

// The messenger's badge, and whether it is switched on at all (the menu leaves it out while it is off). Read again at once when a conversation
// was read. Null until read; a failed read keeps the last answer, so the menu item does not blink.
function useMessengerState(enabled: boolean) {
  const [state, setState] = useState<{ enabled: boolean; unread: number } | null>(null);
  const read = useCallback(async (): Promise<boolean> => {
    if (!enabled) return true;
    try {
      const r = await apiFetch("/messenger/unread");
      if (!r.ok) return false;
      setState((await r.json()) as { enabled: boolean; unread: number });
      return true;
    } catch {
      return false;
    }
  }, [enabled]);
  usePolling(read, MESSENGER_MS);
  useEffect(() => {
    const on = () => void read();
    window.addEventListener(UNREAD_EVENT, on);
    return () => window.removeEventListener(UNREAD_EVENT, on);
  }, [read]);
  return enabled ? state : null;
}

// Tells the API that this person has the app open (POST /opens), for the adoption measure of Acceptance & KPIs (SOW section 20): at once, then
// every 30 minutes while the tab is visible. A hidden tab reports nothing; coming back reports at once. A failure is ignored: it is a count, not
// something the person needs to know about.
const OPENS_MS = 30 * 60_000;
function useDailyOpen() {
  const report = useCallback(async (): Promise<boolean> => {
    try {
      return (await apiFetch("/opens", { method: "POST" })).ok;
    } catch {
      return false;
    }
  }, []);
  usePolling(report, OPENS_MS);
}

export function Shell({ children }: { children: React.ReactNode }) {
  const { me } = useAuth();
  const { t, lang } = useI18n();
  const pathname = usePathname();
  const [open, setOpen] = useState(false); // the drawer on a phone
  const [collapsed, setCollapsed] = useState(false); // icons only, on a wide screen
  const [scrolled, setScrolled] = useState(false); // the header turns translucent with a blur once the page has moved (as in the Orbit template)
  const caps = me?.capabilities ?? [];
  useDailyOpen();
  const messenger = useMessengerState(caps.includes("use_messenger"));
  const screens = screensFor(caps).filter((s) => s.key !== "messenger" || messenger?.enabled !== false);
  const counts = useOpenCounts(caps.includes("view_findings"));
  // The scope's rail badges: red for the high findings still open (the Guardian's shield), violet for what waits for a reviewer's decision.
  const badge = (key: ScreenKey): { n: number; red: boolean; text: string } | null => {
    if (key === "messenger") return messenger?.unread ? { n: messenger.unread, red: false, text: countText(t.shell.badgeUnread, messenger.unread, lang) } : null;
    if (!counts) return null;
    if (key === "alerts" && counts.high > 0) return { n: counts.high, red: true, text: countText(t.shell.badgeHigh, counts.high, lang) };
    const decide = counts.high + counts.medium;
    if (key === "review" && decide > 0) return { n: decide, red: false, text: countText(t.shell.badgeDecide, decide, lang) };
    return null;
  };
  const link = (s: Screen) => {
    const b = badge(s.key);
    return (
      <Link
        key={s.key}
        href={s.path}
        className="nav-link"
        title={collapsed ? (b ? `${t.nav[s.key]} · ${b.text}` : t.nav[s.key]) : undefined}
        aria-current={isCurrent(pathname, s.path) ? "page" : undefined}
        onClick={() => setOpen(false)}
      >
        <NavIcon name={s.key} />
        <span className="nav-text">{t.nav[s.key]}</span>
        {b && (
          <>
            <span className={b.red ? "nav-badge nav-badge-red" : "nav-badge"} aria-hidden="true">{b.n > 99 ? "99+" : b.n}</span>
            <span className="sr-only">{b.text}</span>
          </>
        )}
      </Link>
    );
  };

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
            <div className="brand">
              <span className="brand-logo" aria-hidden="true">
                <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
                  <path d="M12 2.5 20.5 7.5v9L12 21.5 3.5 16.5v-9z" />
                  <path d="M8.5 9.5v5l3.5 2 3.5-2v-5L12 7.5z" />
                </svg>
              </span>
              <span className="brand-text">
                <b>{t.appName}</b>
                <small>{t.shell.brandSub}</small>
              </span>
            </div>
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
            const items = screens.filter((s) => groupOf(s.key) === g && s.key !== "settings"); // settings sits at the foot, as in the scope
            if (items.length === 0) return null;
            const label = g === "work" ? t.shell.groupWork : g === "automation" ? t.shell.groupAutomation : t.shell.groupAdmin;
            return (
              <div className="nav-group" role="group" aria-label={label} key={g}>
                <div className="nav-group-label" aria-hidden="true">{label}</div>
                {items.map(link)}
              </div>
            );
          })}
          <div className="sidebar-foot">{screens.filter((s) => s.key === "settings").map(link)}</div>
        </nav>
        {open && <div className="scrim" onClick={() => setOpen(false)} aria-hidden="true" />}
        {caps.includes("view_dashboards") && <ChatPaneSlot className="chat-pane" label={t.ask.title} />}
        <div className="main">
          <header className="topbar" data-scrolled={scrolled}>
            <button className="btn-quiet menu-btn" type="button" onClick={() => setOpen(true)} aria-label={t.shell.menu}>
              ☰
            </button>
            {caps.includes("view_dashboards") && <ChatToggle />}
            <div className="spacer" />
            <AppearanceToggle />
            <LanguageSwitcher />
            <UserMenu />
          </header>
          {caps.includes("view_dashboards") && <FreshnessBanner />}
          <main className="content">{children}</main>
        </div>
        {caps.includes("view_dashboards") && <ChatWidget />}
      </div>
      </ChatDockProvider>
    </PageContextProvider>
  );
}
