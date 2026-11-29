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
  | "read_audit_summary"
  | "manage_users";

export type ScreenKey = keyof Messages["nav"];

export type Screen = {
  key: ScreenKey;
  path: string;
  // The screen shows if the user has at least one of these. Empty means everybody signed in.
  anyOf: Capability[];
  // false = not built yet: it is left out of the menu and of the home redirect (set true when the screen exists).
  built: boolean;
};

// Order is the menu order. Source: the screen table in plan v2.1.
export const SCREENS: Screen[] = [
  { key: "overview", path: "/", anyOf: ["view_findings"], built: true },
  { key: "ask", path: "/ask", anyOf: ["view_dashboards"], built: true },
  { key: "dashboards", path: "/dashboards", anyOf: ["view_dashboards"], built: false },
  { key: "review", path: "/review", anyOf: ["decide_findings"], built: true },
  { key: "alerts", path: "/alerts", anyOf: ["view_findings"], built: true },
  { key: "reports", path: "/reports", anyOf: ["view_dashboards"], built: false },
  { key: "rules", path: "/rules", anyOf: ["view_rules", "change_rules"], built: true },
  { key: "activity", path: "/activity", anyOf: ["read_audit_log", "read_audit_summary"], built: true },
  { key: "audit", path: "/audit", anyOf: ["read_audit_log", "read_audit_summary"], built: true },
  { key: "admin", path: "/admin", anyOf: ["manage_users"], built: true },
  { key: "sync", path: "/sync", anyOf: ["manage_users"], built: true },
  { key: "settings", path: "/settings", anyOf: [], built: true },
];

export function screensFor(capabilities: readonly string[]): Screen[] {
  return SCREENS.filter((s) => s.built && (s.anyOf.length === 0 || s.anyOf.some((c) => capabilities.includes(c))));
}

export function screenByPath(path: string): Screen | undefined {
  return SCREENS.find((s) => s.path === path);
}

// Where "/" sends the user: the first screen that is not just settings. Ask is in the menu but is not a landing page (2026-11-29),
// so adding it did not change where anyone lands.
export function homeFor(capabilities: readonly string[]): string {
  // "/" is the overview itself, so it is never the place "/" redirects to.
  const list = screensFor(capabilities).filter((s) => s.key !== "settings" && s.key !== "overview" && s.key !== "ask");
  return (list[0] ?? SCREENS[SCREENS.length - 1]).path;
}

// Where the "back" button of a not-found page goes: a reviewer's own queue, else the first screen of the role.
export function backTarget(capabilities: readonly string[]): string {
  return capabilities.includes("decide_findings") ? "/review" : homeFor(capabilities);
}
