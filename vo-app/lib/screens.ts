import type { Messages } from "./i18n";

// Capabilities as the API names them (vo-api app/permissions.py).
export type Capability =
  | "view_dashboards"
  | "view_findings"
  | "decide_findings"
  | "draft_entries"
  | "approve_proposals"
  | "view_rules"
  | "change_rules"
  | "read_audit_log"
  | "read_audit_emails"
  | "read_audit_summary"
  | "manage_users"
  | "view_automation"
  | "view_control" // the control tower (SOW S15): management and the ICX admin
  | "pause_office" // its one switch
  | "view_missions" // the mission board and one's own reminders (SOW S05): every role but staff
  | "work_missions" // create, change, move and own missions: everybody but the auditor
  | "use_messenger" // the team messenger (SOW S12): every role
  | "switch_messenger" // switch it off and on for everybody: the ICX admin (superadmin) only
  | "manage_routines" // list, set up, change, pause and cancel routines (plans/routines-design.md, 2026-12-18): management and the ICX admin
  | "approve_routines" // approve, resume and run a routine now, and switch one to act: management only
  | "view_permissions"; // the permissions page (the design handoff's S21): management, the auditor and the ICX admin

export type ScreenKey = keyof Messages["nav"];

export type Screen = {
  key: ScreenKey;
  path: string;
  // The screen shows if the user has at least one of these. Empty means everybody signed in.
  anyOf: Capability[];
  // false = not built yet: it is left out of the menu and of the home redirect (set true when the screen exists).
  built: boolean;
};

// Order is the menu order. Source: the screen table in plan v2.1, changed 2026-12-06: one Dashboard (it replaced the Office and the Overview),
// the Automation group for operators, and Ask the Accountant moved out of the menu into the floating chat. The office, overview and ask keys
// stay in the messages (their old addresses redirect to the Dashboard) but are no screens.
export const SCREENS: Screen[] = [
  { key: "dashboard", path: "/dashboard", anyOf: ["view_dashboards"], built: true }, // the animated office (floor, list, sample office): always the first item
  { key: "overview", path: "/overview", anyOf: ["view_findings"], built: true },
  { key: "missions", path: "/missions", anyOf: ["view_missions"], built: true }, // the mission board (SOW S05), 2026-12-16
  { key: "decisions", path: "/decisions", anyOf: ["view_missions"], built: true }, // the decision log (SOW S06), 2026-12-19: who decided what, when
  { key: "messenger", path: "/messenger", anyOf: ["use_messenger"], built: true }, // the team messenger (SOW S12), 2026-12-17; the menu hides it while it is switched off
  { key: "briefing", path: "/briefing", anyOf: ["view_dashboards"], built: true }, // the daily executive briefing (SOW S17), 2026-12-14
  { key: "dashboards", path: "/dashboards", anyOf: ["view_dashboards"], built: true }, // the executive dashboard (the design handoff's S20), 2026-12-14
  { key: "boards", path: "/boards", anyOf: ["view_dashboards"], built: true }, // the insight board (SOW S13), 2026-12-14
  { key: "receivables", path: "/receivables", anyOf: ["view_dashboards"], built: true }, // accounting & collections (the design handoff's S17), 2026-12-14
  { key: "invoices", path: "/invoices", anyOf: ["view_dashboards"], built: true }, // single invoices and statements (plans/invoices-design.md), the same people, 2026-12-18
  { key: "control", path: "/control", anyOf: ["view_control"], built: true },
  { key: "kpis", path: "/kpis", anyOf: ["view_control"], built: true }, // acceptance & KPIs (SOW section 20), same people as the control tower, 2026-12-18
  { key: "review", path: "/review", anyOf: ["decide_findings"], built: true },
  { key: "alerts", path: "/alerts", anyOf: ["view_findings"], built: true },
  { key: "reports", path: "/reports", anyOf: ["view_dashboards"], built: true }, // what routines delivered, and the routines (plans/routines-design.md), 2026-12-18
  { key: "agents", path: "/agents", anyOf: ["view_automation"], built: true },
  { key: "tools", path: "/tools", anyOf: ["view_automation"], built: true },
  { key: "queues", path: "/queues", anyOf: ["view_automation"], built: true },
  { key: "jobs", path: "/jobs", anyOf: ["view_automation"], built: true },
  { key: "activity", path: "/activity", anyOf: ["view_automation"], built: true },
  { key: "rules", path: "/rules", anyOf: ["view_rules", "change_rules"], built: true },
  { key: "audit", path: "/audit", anyOf: ["read_audit_log", "read_audit_summary"], built: true },
  { key: "permissions", path: "/permissions", anyOf: ["view_permissions"], built: true }, // who may see and do what, read-only (the design handoff's S21), 2026-12-14
  { key: "admin", path: "/admin", anyOf: ["manage_users"], built: true },
  { key: "sync", path: "/sync", anyOf: ["manage_users"], built: true },
  { key: "settings", path: "/settings", anyOf: [], built: true },
];

// The menu groups: what you do every day, the automation an operator watches, what an administrator keeps.
export type MenuGroup = "work" | "automation" | "admin";
const GROUP_OF: Record<ScreenKey, MenuGroup> = {
  dashboard: "work", missions: "work", decisions: "work", messenger: "work", briefing: "work", boards: "work", receivables: "work", invoices: "work", control: "work", kpis: "work", dashboards: "work", review: "work", alerts: "work", reports: "work", office: "work", overview: "work", ask: "work",
  agents: "automation", tools: "automation", queues: "automation", jobs: "automation", activity: "automation",
  rules: "admin", audit: "admin", permissions: "admin", admin: "admin", sync: "admin", settings: "admin",
};
export const MENU_GROUPS: MenuGroup[] = ["work", "automation", "admin"];
export function groupOf(key: ScreenKey): MenuGroup {
  return GROUP_OF[key];
}

export function screensFor(capabilities: readonly string[]): Screen[] {
  return SCREENS.filter((s) => s.built && (s.anyOf.length === 0 || s.anyOf.some((c) => capabilities.includes(c))));
}

// Can this role open that path? Used to hide links a role would only reach a 403 page with (the Dashboard's "needs a person" list).
export function canOpen(capabilities: readonly string[], path: string): boolean {
  const base = path.split(/[?#]/)[0];
  return screensFor(capabilities).some((s) => s.path === base);
}

// Is this menu item the page being shown? Its own address, or a page under it: an invoice (/invoices/12) and the statement
// (/invoices/statement) keep "Invoices" marked (2026-12-18). "/dashboard" does not mark itself on "/dashboards".
export function isCurrent(pathname: string, path: string): boolean {
  return pathname === path || pathname.startsWith(`${path}/`);
}

export function screenByPath(path: string): Screen | undefined {
  return SCREENS.find((s) => s.path === path);
}

// The landing screen: the Overview (what is open, what waits for me) for everybody who can see findings. The Dashboard (the animated office,
// formerly /office) is its own menu item since 2026-12-06 and is the landing screen of a role that has it without findings (the ICX admin).
export function landingFor(capabilities: readonly string[]): string {
  if (capabilities.includes("view_findings")) return "/overview";
  return capabilities.includes("view_dashboards") ? "/dashboard" : homeFor(capabilities);
}

// The first real screen of a role that has no Overview, and where a missing page sends people back to. The Overview, the Dashboard and the
// missions, the decision log, the control tower, acceptance & KPIs, the briefing, the executive dashboard, the insight board, accounting & collections, the invoices and
// the reports are in the menu but are never this fallback, so adding them did not change where anyone falls back to.
export function homeFor(capabilities: readonly string[]): string {
  const list = screensFor(capabilities).filter((s) => !["settings", "dashboard", "overview", "missions", "decisions", "messenger", "control", "kpis", "boards", "briefing", "receivables", "invoices", "reports", "dashboards"].includes(s.key));
  if (list.length === 0 && capabilities.includes("use_messenger")) return "/messenger"; // staff: it is all they have
  return (list[0] ?? SCREENS[SCREENS.length - 1]).path;
}

// Where the "back" button of a not-found page goes: a reviewer's own queue, else the first screen of the role.
export function backTarget(capabilities: readonly string[]): string {
  return capabilities.includes("decide_findings") ? "/review" : homeFor(capabilities);
}

// The Diwan rail (design/Diwan-Handoff/docs/DESIGN-SYSTEM.md, "the shell", 2026-12-20): a few sections, not one item per screen. A section
// with more than one screen shows them as tabs at the top of the page (Diwan's .dtabs, as its Departments and Governance do). Every screen is
// in exactly one section; settings is the rail's foot. A phone shows the sections as a bottom bar: the first four, then More.
export type SectionKey = "home" | "missions" | "messenger" | "finance" | "reports" | "alerts" | "control" | "automation" | "admin" | "settings";
export const SECTIONS: { key: SectionKey; screens: ScreenKey[] }[] = [
  { key: "home", screens: ["overview", "dashboard"] },
  { key: "missions", screens: ["missions", "decisions"] },
  { key: "messenger", screens: ["messenger"] },
  { key: "finance", screens: ["invoices", "receivables"] },
  { key: "reports", screens: ["briefing", "dashboards", "boards", "reports"] },
  { key: "alerts", screens: ["review", "alerts"] },
  { key: "control", screens: ["control", "kpis", "rules", "permissions", "audit"] },
  { key: "automation", screens: ["agents", "tools", "queues", "jobs", "activity"] },
  { key: "admin", screens: ["admin", "sync"] },
  { key: "settings", screens: ["settings"] },
];

export type Section = { key: SectionKey; screens: Screen[] };

// The sections this person has, each with the screens of it they may open (in the section's order). A section with none is left out.
export function sectionsFor(screens: readonly Screen[]): Section[] {
  return SECTIONS.map((sec) => ({
    key: sec.key,
    screens: sec.screens.map((k) => screens.find((s) => s.key === k)).filter((s): s is Screen => s !== undefined),
  })).filter((sec) => sec.screens.length > 0);
}

// The section of the page being shown, if any (a page under a screen counts, as in isCurrent).
export function currentSection(sections: readonly Section[], pathname: string): Section | undefined {
  return sections.find((sec) => sec.screens.some((s) => isCurrent(pathname, s.path)));
}

// The phone's bottom bar: up to five places. With more than five sections, the first four and a More button for the rest.
export const BAR_MAX = 5;
export function splitForBar<T>(items: readonly T[]): { bar: T[]; more: T[] } {
  if (items.length <= BAR_MAX) return { bar: [...items], more: [] };
  return { bar: items.slice(0, BAR_MAX - 1), more: items.slice(BAR_MAX - 1) };
}
