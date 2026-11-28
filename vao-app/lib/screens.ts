import type { Messages } from "./i18n";

// Capabilities as the API names them (vao-api app/permissions.py).
export type Capability =
  | "view_dashboards"
  | "view_findings"
  | "decide_findings"
  | "draft_entries"
  | "approve_proposals"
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
};

// Order is the menu order. Source: the screen table in plan v2.1.
export const SCREENS: Screen[] = [
  { key: "ask", path: "/ask", anyOf: ["view_dashboards"] },
  { key: "dashboards", path: "/dashboards", anyOf: ["view_dashboards"] },
  { key: "review", path: "/review", anyOf: ["decide_findings"] },
  { key: "alerts", path: "/alerts", anyOf: ["view_findings"] },
  { key: "reports", path: "/reports", anyOf: ["view_dashboards"] },
  { key: "rules", path: "/rules", anyOf: ["change_rules"] },
  { key: "audit", path: "/audit", anyOf: ["read_audit_log", "read_audit_summary"] },
  { key: "admin", path: "/admin", anyOf: ["manage_users"] },
  { key: "sync", path: "/sync", anyOf: ["manage_users"] },
  { key: "settings", path: "/settings", anyOf: [] },
];

export function screensFor(capabilities: readonly string[]): Screen[] {
  return SCREENS.filter((s) => s.anyOf.length === 0 || s.anyOf.some((c) => capabilities.includes(c)));
}

export function screenByPath(path: string): Screen | undefined {
  return SCREENS.find((s) => s.path === path);
}

// Where "/" sends the user: the first screen that is not just settings.
export function homeFor(capabilities: readonly string[]): string {
  const list = screensFor(capabilities).filter((s) => s.key !== "settings");
  return (list[0] ?? SCREENS[SCREENS.length - 1]).path;
}
