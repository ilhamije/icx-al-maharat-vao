import { describe, expect, it } from "vitest";
import { LEVEL, permissionRows, screensOfRole, type Permissions } from "./permissions";

// The capability lists as vo-api returns them (app/permissions.py), in the declared order.
const ALL = ["view_dashboards", "view_findings", "decide_findings", "draft_entries", "approve_proposals", "view_rules", "change_rules", "read_audit_log",
  "read_audit_emails", "read_audit_summary", "manage_users", "view_automation", "view_control", "pause_office", "view_permissions", "view_missions", "work_missions", "use_messenger", "switch_messenger",
  "manage_routines", "approve_routines"];

describe("permission rows", () => {
  it("draws every capability the API lists exactly once, in the page's groups", () => {
    const rows = permissionRows(ALL);
    expect(rows.flatMap((r) => r.caps).sort()).toEqual([...ALL].sort());
    expect(rows.map((r) => r.key)).toEqual(["numbers", "findings", "missions", "routines", "messenger", "rules", "audit", "office"]);
  });
  it("keeps a capability the page does not know yet, under Other, instead of hiding it", () => {
    const rows = permissionRows([...ALL, "approve_payments"]);
    expect(rows.at(-1)).toEqual({ key: "other", caps: ["approve_payments"] });
  });
  it("has a level for every capability the API declares", () => {
    for (const c of ALL) expect(LEVEL).toHaveProperty(c);
  });
  it("shows approving a routine as an approval, and setting one up as an action", () => {
    expect(LEVEL.approve_routines).toBe("approve");
    expect(LEVEL.manage_routines).toBe("act");
    expect(permissionRows(ALL).find((r) => r.key === "routines")?.caps).toEqual(["manage_routines", "approve_routines"]);
  });
});

describe("screens a role opens", () => {
  const p: Permissions = {
    capabilities: ALL,
    roles: [
      { role: "management", people: 1, capabilities: ["view_dashboards", "view_findings", "draft_entries", "read_audit_summary", "view_control", "pause_office", "view_permissions"] },
      { role: "reviewer", people: 2, capabilities: ["view_dashboards", "view_findings", "decide_findings", "draft_entries", "approve_proposals", "view_rules", "read_audit_log"] },
    ],
  };
  it("is the menu that role gets, without My settings", () => {
    expect(screensOfRole(p, "reviewer").map((s) => s.key)).toEqual(["dashboard", "overview", "briefing", "dashboards", "boards", "receivables", "invoices", "review", "alerts", "reports", "rules", "audit"]);
    expect(screensOfRole(p, "management").map((s) => s.key)).toContain("permissions");
    expect(screensOfRole(p, "reviewer").map((s) => s.key)).not.toContain("permissions");
  });
  it("is empty for a role the table does not have", () => {
    expect(screensOfRole(p, "auditor")).toEqual([]);
  });
});
