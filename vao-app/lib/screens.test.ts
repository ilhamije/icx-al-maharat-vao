import { describe, expect, it } from "vitest";
import { homeFor, screensFor } from "./screens";

// Capability lists as vao-api returns them for each role (app/permissions.py).
const ROLES = {
  management: ["view_dashboards", "view_findings", "draft_entries", "read_audit_summary"],
  reviewer: ["view_dashboards", "view_findings", "decide_findings", "draft_entries", "approve_proposals", "change_rules", "read_audit_log"],
  auditor: ["view_dashboards", "view_findings", "read_audit_log"],
  icx_admin: ["change_rules", "read_audit_log", "manage_users"],
};

const keys = (caps: string[]) => screensFor(caps).map((s) => s.key);

describe("menu by role", () => {
  it("management: no review queue, rules or admin; audit is the summary", () => {
    expect(keys(ROLES.management)).toEqual(["ask", "dashboards", "alerts", "reports", "audit", "settings"]);
  });
  it("reviewer: review queue and rules, no admin", () => {
    expect(keys(ROLES.reviewer)).toEqual(["ask", "dashboards", "review", "alerts", "reports", "rules", "audit", "settings"]);
  });
  it("auditor: read-only screens", () => {
    expect(keys(ROLES.auditor)).toEqual(["ask", "dashboards", "alerts", "reports", "audit", "settings"]);
  });
  it("icx admin: rules, admin, sync status and settings only", () => {
    expect(keys(ROLES.icx_admin)).toEqual(["rules", "audit", "admin", "sync", "settings"]);
  });
  it("nobody without capabilities sees more than settings", () => {
    expect(keys([])).toEqual(["settings"]);
  });
});

describe("home screen", () => {
  it("is the first real screen", () => {
    expect(homeFor(ROLES.management)).toBe("/ask");
    expect(homeFor(ROLES.icx_admin)).toBe("/rules");
  });
  it("falls back to settings", () => {
    expect(homeFor([])).toBe("/settings");
  });
});
