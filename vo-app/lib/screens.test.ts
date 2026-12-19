import { describe, expect, it } from "vitest";
import { backTarget, canOpen, groupOf, homeFor, isCurrent, landingFor, MENU_GROUPS, screensFor } from "./screens";

// Capability lists as vo-api returns them for each role (app/permissions.py).
const ROLES = {
  management: ["view_dashboards", "view_findings", "draft_entries", "read_audit_summary", "view_control", "pause_office", "view_permissions", "view_missions", "work_missions", "use_messenger", "manage_routines", "approve_routines"],
  reviewer: ["view_dashboards", "view_findings", "decide_findings", "draft_entries", "approve_proposals", "view_rules", "read_audit_log", "view_missions", "work_missions", "use_messenger"],
  auditor: ["view_dashboards", "view_findings", "view_rules", "read_audit_log", "read_audit_emails", "view_permissions", "view_missions", "use_messenger"],
  icx_admin: ["view_dashboards", "view_rules", "change_rules", "read_audit_log", "read_audit_emails", "manage_users", "view_automation", "view_control", "pause_office", "view_permissions", "view_missions", "work_missions", "use_messenger", "switch_messenger", "manage_routines"],
};
// The owner (2026-12-19): management and the ICX admin in one account, as app/permissions.py builds it.
const OWNER = [...new Set([...ROLES.management, ...ROLES.icx_admin])];
const STAFF = ["use_messenger"];
const AUTOMATION = ["agents", "tools", "queues", "jobs", "activity"];

const keys = (caps: string[]) => screensFor(caps).map((s) => s.key);

describe("menu by role", () => {
  it("never lists a screen that is not built, so nobody lands on an empty page", () => {
    for (const caps of Object.values(ROLES)) {
      for (const s of screensFor(caps)) expect(s.built).toBe(true);
      expect(homeFor(caps)).not.toMatch(/dashboards|reports/);
    }
  });
  it("management: dashboard, overview, the insight board, the control tower, findings, reports and the audit summary", () => {
    expect(keys(ROLES.management)).toEqual(["dashboard", "overview", "missions", "decisions", "messenger", "briefing", "dashboards", "boards", "receivables", "invoices", "control", "kpis", "alerts", "reports", "audit", "permissions", "settings"]);
  });
  it("reviewer: dashboard, overview, the insight board, My queue, findings and rules; no Automation group, no admin, no control tower", () => {
    expect(keys(ROLES.reviewer)).toEqual(["dashboard", "overview", "missions", "decisions", "messenger", "briefing", "dashboards", "boards", "receivables", "invoices", "review", "alerts", "reports", "rules", "audit", "settings"]);
  });
  it("auditor: read-only screens", () => {
    expect(keys(ROLES.auditor)).toEqual(["dashboard", "overview", "missions", "decisions", "messenger", "briefing", "dashboards", "boards", "receivables", "invoices", "alerts", "reports", "rules", "audit", "permissions", "settings"]);
  });
  it("icx admin: the Dashboard, the insight board (it has view_dashboards, decided 2026-12-06), the control tower, the Automation group, rules, audit, admin, sync status and settings (no Overview: that needs findings)", () => {
    expect(keys(ROLES.icx_admin)).toEqual(["dashboard", "missions", "decisions", "messenger", "briefing", "dashboards", "boards", "receivables", "invoices", "control", "kpis", "reports", "agents", "tools", "queues", "jobs", "activity", "rules", "audit", "permissions", "admin", "sync", "settings"]);
  });
  it("owner: every screen management and the ICX admin have, and nothing more; lands on the Overview", () => {
    const both = new Set([...keys(ROLES.management), ...keys(ROLES.icx_admin)]);
    expect(new Set(keys(OWNER))).toEqual(both);
    expect(keys(OWNER)).not.toContain("review");
    expect(landingFor(OWNER)).toBe("/overview");
  });
  it("the Dashboard is always the first item of the menu, for every role that has it", () => {
    for (const caps of Object.values(ROLES)) expect(keys(caps)[0]).toBe("dashboard");
  });
  it("the Automation group is for operators only: no other role sees any of it", () => {
    for (const role of ["management", "reviewer", "auditor"] as const) {
      for (const k of AUTOMATION) expect(keys(ROLES[role])).not.toContain(k);
    }
    for (const k of AUTOMATION) expect(keys(ROLES.icx_admin)).toContain(k);
  });
  it("Ask the Accountant and the old Office are no menu items any more (the chat is a floating widget; the office is the Dashboard)", () => {
    for (const caps of Object.values(ROLES)) {
      for (const k of ["ask", "office"]) expect(keys(caps)).not.toContain(k);
    }
  });
  it("every group has at least one screen for the role that sees it, and the groups come in the order Work, Automation, Administration", () => {
    expect(MENU_GROUPS).toEqual(["work", "automation", "admin"]);
    expect(groupOf("review")).toBe("work");
    expect(groupOf("jobs")).toBe("automation");
    expect(groupOf("audit")).toBe("admin");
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
    expect(homeFor(ROLES.icx_admin)).toBe("/agents");
  });
  it("is the messenger for staff, who have nothing else", () => {
    expect(keys(STAFF)).toEqual(["messenger", "settings"]);
    for (const go of [homeFor, landingFor, backTarget]) expect(go(STAFF)).toBe("/messenger");
  });
  it("falls back to settings", () => {
    expect(homeFor([])).toBe("/settings");
  });
});

describe("landing screen", () => {
  it("is the Overview for everybody who can see dashboards (the Dashboard, the animated office, is its own menu item)", () => {
    expect(landingFor(ROLES.management)).toBe("/overview");
    expect(landingFor(ROLES.reviewer)).toBe("/overview");
    expect(landingFor(ROLES.auditor)).toBe("/overview");
  });
  it("is the first real screen for a role without the Overview, and settings for nobody-with-nothing", () => {
    expect(landingFor(ROLES.icx_admin)).toBe("/dashboard"); // it has the Dashboard but not the Overview (no findings)
    expect(landingFor([])).toBe("/settings");
  });
});

describe("back target of a missing page", () => {
  it("takes a reviewer to My queue and everyone else to their first screen", () => {
    expect(backTarget(ROLES.reviewer)).toBe("/review");
    expect(backTarget(ROLES.management)).toBe("/alerts");
    expect(backTarget(ROLES.icx_admin)).toBe("/agents");
  });
});

describe("which paths a role can open", () => {
  it("lets the ICX admin open Sync status but not the findings pages, and a manager open Findings but not My queue", () => {
    expect(canOpen(ROLES.icx_admin, "/sync")).toBe(true);
    expect(canOpen(ROLES.icx_admin, "/alerts")).toBe(false);
    expect(canOpen(ROLES.icx_admin, "/review")).toBe(false);
    expect(canOpen(ROLES.management, "/alerts")).toBe(true);
    expect(canOpen(ROLES.management, "/review")).toBe(false);
    expect(canOpen(ROLES.reviewer, "/review?x=1")).toBe(true);
    expect(canOpen(ROLES.reviewer, "/nowhere")).toBe(false);
  });
});

describe("the menu item of the page being shown", () => {
  it("stays marked on the pages under it (an invoice, the statement), and a longer address that only starts the same is another item", () => {
    expect(isCurrent("/invoices", "/invoices")).toBe(true);
    expect(isCurrent("/invoices/12", "/invoices")).toBe(true);
    expect(isCurrent("/invoices/statement", "/invoices")).toBe(true);
    expect(isCurrent("/dashboards", "/dashboard")).toBe(false);
    expect(isCurrent("/receivables", "/invoices")).toBe(false);
  });
  it("puts Invoices right after Accounting & collections, for the same people (view_dashboards), and never as the fallback screen", () => {
    for (const caps of Object.values(ROLES)) {
      const k = keys(caps);
      expect(k.indexOf("invoices")).toBe(k.indexOf("receivables") + 1);
      expect(homeFor(caps)).not.toBe("/invoices");
    }
    expect(keys(STAFF)).not.toContain("invoices");
    expect(groupOf("invoices")).toBe("work");
  });
  it("keeps Reports marked on a delivered report and on the Routines tab, for everybody who sees the figures, and never as the fallback screen", () => {
    expect(isCurrent("/reports/routines", "/reports")).toBe(true);
    expect(isCurrent("/reports/0b6f1c9e-3a2d-4c11-9a0e-6f5a1b2c3d4e", "/reports")).toBe(true);
    for (const caps of Object.values(ROLES)) {
      expect(keys(caps)).toContain("reports");
      expect(homeFor(caps)).not.toBe("/reports");
    }
    expect(keys(STAFF)).not.toContain("reports");
    expect(groupOf("reports")).toBe("work");
  });
});

describe("the Diwan rail's sections", () => {
  it("every screen in the menu is in exactly one section", async () => {
    const { SCREENS, SECTIONS } = await import("./screens");
    for (const s of SCREENS.filter((x) => x.built)) {
      expect(SECTIONS.filter((sec) => sec.screens.includes(s.key)).length, s.key).toBe(1);
    }
  });
  it("a person sees only the sections with a screen they may open, and the section of a sub-page", async () => {
    const { sectionsFor, currentSection } = await import("./screens");
    const staff = sectionsFor(screensFor(["use_messenger"]));
    expect(staff.map((s) => s.key)).toEqual(["messenger", "settings"]);
    const all = sectionsFor(screensFor(["view_dashboards", "view_findings", "decide_findings", "view_missions", "use_messenger", "view_control", "manage_users", "view_automation", "view_rules", "read_audit_log", "view_permissions"]));
    expect(currentSection(all, "/invoices/statement")?.key).toBe("finance");
    expect(currentSection(all, "/kpis")?.key).toBe("control");
    expect(currentSection(all, "/nowhere")).toBeUndefined();
  });
  it("the phone's bar holds five places: four sections and More when there are more", async () => {
    const { splitForBar } = await import("./screens");
    expect(splitForBar([1, 2, 3, 4, 5])).toEqual({ bar: [1, 2, 3, 4, 5], more: [] });
    expect(splitForBar([1, 2, 3, 4, 5, 6, 7])).toEqual({ bar: [1, 2, 3, 4], more: [5, 6, 7] });
  });
});
