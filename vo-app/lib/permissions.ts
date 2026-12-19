import { ROLES, type RoleKey } from "./admin";
import { type Capability, type Screen, screensFor } from "./screens";

// GET /permissions (vo-api app/routers/permissions.py): the table every request is checked against, read-only, and the number of active
// people in each role.
export type PermissionsRole = { role: string; people: number; capabilities: string[] };
export type Permissions = { roles: PermissionsRole[]; capabilities: string[] };

// What a capability lets a person do. For the page only: the API decides, this only colours the row.
export type Level = "see" | "act" | "approve";
export const LEVEL: Record<Capability, Level> = {
  view_dashboards: "see",
  view_findings: "see",
  decide_findings: "act",
  draft_entries: "act",
  approve_proposals: "approve",
  view_rules: "see",
  change_rules: "act",
  read_audit_summary: "see",
  read_audit_log: "see",
  read_audit_emails: "see",
  view_control: "see",
  pause_office: "act",
  view_automation: "see",
  manage_users: "act",
  view_permissions: "see",
  view_missions: "see",
  work_missions: "act",
  use_messenger: "act",
  switch_messenger: "act",
  manage_routines: "act",
  approve_routines: "approve",
};

// The rows of the table, in groups. A capability the API lists and this page does not know yet goes under "other", so it is never hidden.
export type PermGroup = "numbers" | "findings" | "missions" | "routines" | "messenger" | "rules" | "audit" | "office" | "other";
const GROUPS: { key: Exclude<PermGroup, "other">; caps: Capability[] }[] = [
  { key: "numbers", caps: ["view_dashboards"] },
  { key: "findings", caps: ["view_findings", "decide_findings", "draft_entries", "approve_proposals"] },
  { key: "missions", caps: ["view_missions", "work_missions"] },
  { key: "routines", caps: ["manage_routines", "approve_routines"] }, // plans/routines-design.md, 2026-12-18
  { key: "messenger", caps: ["use_messenger", "switch_messenger"] },
  { key: "rules", caps: ["view_rules", "change_rules"] },
  { key: "audit", caps: ["read_audit_summary", "read_audit_log", "read_audit_emails"] },
  { key: "office", caps: ["view_control", "pause_office", "view_automation", "manage_users", "view_permissions"] },
];

export function isKnownCapability(c: string): c is Capability {
  return c in LEVEL;
}

export function permissionRows(capabilities: readonly string[]): { key: PermGroup; caps: string[] }[] {
  const listed = new Set(capabilities);
  const rows: { key: PermGroup; caps: string[] }[] = GROUPS.map((g) => ({ key: g.key, caps: g.caps.filter((c) => listed.has(c)) }));
  const known = new Set<string>(GROUPS.flatMap((g) => g.caps));
  rows.push({ key: "other", caps: capabilities.filter((c) => !known.has(c)) });
  return rows.filter((r) => r.caps.length > 0);
}

// The roles in the API's order, with the page's names; a role the page does not know is left out of the role picker but still drawn.
export function isRoleKey(r: string): r is RoleKey {
  return (ROLES as readonly string[]).includes(r);
}

// The screens a role opens, worked out the same way the menu is (settings left out: everybody has it).
export function screensOfRole(p: Permissions, role: string): Screen[] {
  const row = p.roles.find((r) => r.role === role);
  return row ? screensFor(row.capabilities).filter((s) => s.key !== "settings") : [];
}
