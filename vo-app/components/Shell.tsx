"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import { ChatWidget } from "@/components/ChatWidget";
import { AgentMark } from "@/components/AgentMark";
import { NavIcon, SectionIcon } from "@/components/NavIcon";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useI18n } from "@/lib/i18n/provider";
import { ChatDockProvider, ChatPaneSlot } from "@/lib/chatDock";
import { AppearanceToggle } from "@/components/AppearanceToggle";
import { ChatToggle } from "./ChatToggle";
import { PageContextProvider } from "@/lib/pageContext";
import { countText } from "@/lib/plural";
import { usePolling } from "@/lib/polling";
import { currentSection, isCurrent, screensFor, sectionsFor, splitForBar, type Screen, type ScreenKey, type Section } from "@/lib/screens";
import { clientName } from "@/lib/client";
import { UNREAD_EVENT } from "@/lib/messenger";
import { FreshnessBanner } from "./FreshnessBanner";
import { LanguageSwitcher } from "./LanguageSwitcher";
import { UserMenu } from "./UserMenu";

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

type Badge = { n: number; red: boolean; text: string };

// The Diwan shell (design/Diwan-Handoff/docs/DESIGN-SYSTEM.md, 2026-12-20): a narrow rail of sections on the start side, the app bar above
// the page, and the section's pages as tabs at the top of the page. On a phone the rail becomes a bottom bar: four sections and More.
export function Shell({ children }: { children: React.ReactNode }) {
  const { me } = useAuth();
  const { t, lang } = useI18n();
  const pathname = usePathname();
  const [moreOpen, setMoreOpen] = useState(false); // the phone's More sheet
  const [scrolled, setScrolled] = useState(false); // the header turns translucent with a blur once the page has moved
  const moreBtn = useRef<HTMLButtonElement>(null);
  const caps = me?.capabilities ?? [];
  useDailyOpen();
  const messenger = useMessengerState(caps.includes("use_messenger"));
  const screens = screensFor(caps).filter((s) => s.key !== "messenger" || messenger?.enabled !== false);
  const sections = sectionsFor(screens);
  const section = currentSection(sections, pathname);
  const main = sections.filter((s) => s.key !== "settings"); // settings is the rail's foot
  const foot = sections.filter((s) => s.key === "settings");
  const { bar, more } = splitForBar(sections);
  const counts = useOpenCounts(caps.includes("view_findings"));
  const client = clientName(lang);
  // The scope's badges: red for the high findings still open (the Guardian's shield), blue for what waits for a reviewer's decision and for
  // unread messages. A section shows the most urgent badge of its pages.
  const badge = (key: ScreenKey): Badge | null => {
    if (key === "messenger") return messenger?.unread ? { n: messenger.unread, red: false, text: countText(t.shell.badgeUnread, messenger.unread, lang) } : null;
    if (!counts) return null;
    if (key === "alerts" && counts.high > 0) return { n: counts.high, red: true, text: countText(t.shell.badgeHigh, counts.high, lang) };
    const decide = counts.high + counts.medium;
    if (key === "review" && decide > 0) return { n: decide, red: false, text: countText(t.shell.badgeDecide, decide, lang) };
    return null;
  };
  const sectionBadge = (sec: Section): Badge | null => {
    const all = sec.screens.map((s) => badge(s.key)).filter((b): b is Badge => b !== null);
    return all.find((b) => b.red) ?? all[0] ?? null;
  };
  const badgeMark = (b: Badge | null, cls: string) =>
    b && (
      <>
        <span className={b.red ? `${cls} nav-badge-red` : cls} aria-hidden="true">{b.n > 99 ? "99+" : b.n}</span>
        <span className="sr-only">{b.text}</span>
      </>
    );
  const sectionLink = (sec: Section, cls: string) => (
    <Link key={sec.key} href={sec.screens[0].path} className={cls} aria-current={section?.key === sec.key ? "page" : undefined}>
      <SectionIcon name={sec.key} />
      <span className="rl-text">{t.sections[sec.key]}</span>
      {badgeMark(sectionBadge(sec), "rl-badge")}
    </Link>
  );

  useEffect(() => {
    const on = () => setScrolled(window.scrollY > 8);
    on();
    window.addEventListener("scroll", on, { passive: true });
    return () => window.removeEventListener("scroll", on);
  }, []);

  // A new page closes the More sheet.
  useEffect(() => setMoreOpen(false), [pathname]);
  const closeMore = useCallback(() => {
    setMoreOpen(false);
    moreBtn.current?.focus();
  }, []);

  return (
    <PageContextProvider>
      <ChatDockProvider>
      <div className="shell">
        <nav className="rail" aria-label={t.shell.menu}>
          {main.map((sec) => sectionLink(sec, "rl"))}
          <span className="rail-sp" aria-hidden="true" />
          {foot.map((sec) => sectionLink(sec, "rl"))}
        </nav>
        {caps.includes("view_dashboards") && <ChatPaneSlot className="chat-pane" label={t.ask.title} />}
        <div className="main">
          <header className="topbar" data-scrolled={scrolled}>
            <Link href="/" className="top-brand">
              <AgentMark size={34} />
              <span className="top-brand-text">
                <b>{t.appName}</b>
                <small>{client || t.shell.brandSub}</small>
              </span>
            </Link>
            {caps.includes("view_dashboards") && <ChatToggle />}
            <div className="spacer" />
            <AppearanceToggle />
            <LanguageSwitcher />
            <UserMenu />
          </header>
          {caps.includes("view_dashboards") && <FreshnessBanner />}
          <main className="content">
            {section && section.screens.length > 1 && (
              <nav className="section-tabs" aria-label={t.shell.sectionTabs.replace("{section}", t.sections[section.key])}>
                {section.screens.map((s: Screen) => (
                  <Link key={s.key} href={s.path} className="st" aria-current={isCurrent(pathname, s.path) ? "page" : undefined}>
                    {t.nav[s.key]}
                    {badgeMark(badge(s.key), "st-badge")}
                  </Link>
                ))}
              </nav>
            )}
            {children}
          </main>
        </div>
        <nav className="bottom-bar" aria-label={t.shell.menu}>
          {bar.map((sec) => sectionLink(sec, "bb"))}
          {more.length > 0 && (
            <button ref={moreBtn} type="button" className="bb" aria-haspopup="dialog" aria-expanded={moreOpen}
              aria-current={section && more.some((m) => m.key === section.key) ? "page" : undefined} onClick={() => setMoreOpen(true)}>
              <svg className="nav-icon" viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" aria-hidden="true">
                <path d="M5 12h.01M12 12h.01M19 12h.01" strokeWidth="3" />
              </svg>
              <span className="rl-text">{t.shell.more}</span>
              {badgeMark(more.map(sectionBadge).find((b) => b?.red) ?? more.map(sectionBadge).find((b) => b) ?? null, "rl-badge")}
            </button>
          )}
        </nav>
        {moreOpen && <MoreSheet sections={more} pathname={pathname} onClose={closeMore} badge={badge} />}
        {caps.includes("view_dashboards") && <ChatWidget />}
      </div>
      </ChatDockProvider>
    </PageContextProvider>
  );
}

// The phone's More: the sections that did not fit the bar, each with its pages, as a sheet from the bottom. Escape, the shade and the close
// button close it; focus starts on the close button and goes back to More.
function MoreSheet({ sections, pathname, onClose, badge }: { sections: Section[]; pathname: string; onClose: () => void; badge: (k: ScreenKey) => Badge | null }) {
  const { t } = useI18n();
  const close = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    close.current?.focus();
    const on = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", on);
    return () => window.removeEventListener("keydown", on);
  }, [onClose]);
  return (
    <>
      <div className="sheet-scrim" onClick={onClose} aria-hidden="true" />
      <div className="sheet" role="dialog" aria-modal="true" aria-labelledby="more-title">
        <div className="sheet-head">
          <h2 id="more-title">{t.shell.moreTitle}</h2>
          <button ref={close} type="button" className="btn-quiet sheet-close" onClick={onClose} aria-label={t.shell.close}>✕</button>
        </div>
        {sections.map((sec) => (
          <section key={sec.key} className="sheet-sec" aria-labelledby={`more-${sec.key}`}>
            <h3 id={`more-${sec.key}`}><SectionIcon name={sec.key} size={18} />{t.sections[sec.key]}</h3>
            <ul>
              {sec.screens.map((s) => {
                const b = badge(s.key);
                return (
                  <li key={s.key}>
                    <Link href={s.path} className="sheet-link" aria-current={isCurrent(pathname, s.path) ? "page" : undefined} onClick={onClose}>
                      <NavIcon name={s.key} />
                      <span>{t.nav[s.key]}</span>
                      {b && <span className={b.red ? "st-badge nav-badge-red" : "st-badge"}>{b.n > 99 ? "99+" : b.n}<span className="sr-only"> · {b.text}</span></span>}
                    </Link>
                  </li>
                );
              })}
            </ul>
          </section>
        ))}
      </div>
    </>
  );
}
