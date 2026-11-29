import { describe, expect, it } from "vitest";
import { backTarget, homeFor, screensFor } from "./screens";

// Capability lists as vo-api returns them for each role (app/permissions.py).
const ROLES = {
  management: ["view_dashboards", "view_findings", "draft_entries", "read_audit_summary"],
  reviewer: ["view_dashboards", "view_findings", "decide_findings", "draft_entries", "approve_proposals", "view_rules", "read_audit_log"],
  auditor: ["view_dashboards", "view_findings", "view_rules", "read_audit_log"],
  icx_admin: ["view_rules", "change_rules", "read_audit_log", "manage_users"],
};

const keys = (caps: string[]) => screensFor(caps).map((s) => s.key);

describe("menu by role", () => {
  it("never lists a screen that is not built, so nobody lands on an empty page", () => {
    for (const caps of Object.values(ROLES)) {
      for (const s of screensFor(caps)) expect(s.built).toBe(true);
      expect(homeFor(caps)).not.toMatch(/dashboards|reports/);
    }
  });
  it("management: ask, alerts and the audit summary (Dashboards and Reports are not built, so not listed)", () => {
    expect(keys(ROLES.management)).toEqual(["overview", "ask", "alerts", "activity", "audit", "settings"]);
  });
  it("reviewer: review queue and rules, no admin", () => {
    expect(keys(ROLES.reviewer)).toEqual(["overview", "ask", "review", "alerts", "rules", "activity", "audit", "settings"]);
  });
  it("auditor: read-only screens", () => {
    expect(keys(ROLES.auditor)).toEqual(["overview", "ask", "alerts", "rules", "activity", "audit", "settings"]);
  });
  it("icx admin: rules, admin, sync status and settings only", () => {
    expect(keys(ROLES.icx_admin)).toEqual(["rules", "activity", "audit", "admin", "sync", "settings"]);
  });
  it("nobody without capabilities sees more than settings", () => {
    expect(keys([])).toEqual(["settings"]);
  });
});

describe("home screen", () => {
  it("is the first real screen", () => {
    expect(homeFor(ROLES.management)).toBe("/alerts");
    expect(homeFor(ROLES.reviewer)).toBe("/review");
    expect(homeFor(ROLES.auditor)).toBe("/alerts");
    expect(homeFor(ROLES.icx_admin)).toBe("/rules");
  });
  it("falls back to settings", () => {
    expect(homeFor([])).toBe("/settings");
  });
});

describe("back target of a missing page", () => {
  it("takes a reviewer to My queue and everyone else to their first screen", () => {
    expect(backTarget(ROLES.reviewer)).toBe("/review");
    expect(backTarget(ROLES.management)).toBe("/alerts");
    expect(backTarget(ROLES.icx_admin)).toBe("/rules");
  });
});
