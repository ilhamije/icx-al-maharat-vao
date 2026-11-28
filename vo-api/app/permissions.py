"""Roles and capabilities.

Source: the "Roles and permissions" table in plans/Virtual_Accountant_Office.html (v2.1).
Notes on the choices made where the plan is silent: progress/notes/roles-from-plan-v2.1.md
"""

from enum import StrEnum


class Role(StrEnum):
    MANAGEMENT = "management"
    REVIEWER = "reviewer"
    AUDITOR = "auditor"
    ICX_ADMIN = "icx_admin"


class Capability(StrEnum):
    VIEW_DASHBOARDS = "view_dashboards"  # ask questions and view dashboards
    VIEW_FINDINGS = "view_findings"  # see findings and alerts
    DECIDE_FINDINGS = "decide_findings"  # valid / error / fraud
    DRAFT_ENTRIES = "draft_entries"  # ask the agent to draft entries
    APPROVE_PROPOSALS = "approve_proposals"
    VIEW_RULES = "view_rules"  # see the checks and thresholds, read-only
    CHANGE_RULES = "change_rules"  # switch checks, set thresholds: ICX admin only (2026-11-28, Ilham; plan v2.1 also listed the reviewer)
    READ_AUDIT_LOG = "read_audit_log"  # the full log
    READ_AUDIT_SUMMARY = "read_audit_summary"  # management: summary only
    MANAGE_USERS = "manage_users"  # users, sync, connections


C = Capability

# ICX admin is "limited" on dashboards and findings in the plan (only when the client
# grants support access). That grant is not built, so ICX admin gets none of them yet.
ROLE_CAPABILITIES: dict[Role, frozenset[Capability]] = {
    Role.MANAGEMENT: frozenset(
        {C.VIEW_DASHBOARDS, C.VIEW_FINDINGS, C.DRAFT_ENTRIES, C.READ_AUDIT_SUMMARY}
    ),
    Role.REVIEWER: frozenset(
        {
            C.VIEW_DASHBOARDS,
            C.VIEW_FINDINGS,
            C.DECIDE_FINDINGS,
            C.DRAFT_ENTRIES,
            C.APPROVE_PROPOSALS,
            C.VIEW_RULES,
            C.READ_AUDIT_LOG,
        }
    ),
    Role.AUDITOR: frozenset({C.VIEW_DASHBOARDS, C.VIEW_FINDINGS, C.VIEW_RULES, C.READ_AUDIT_LOG}),
    Role.ICX_ADMIN: frozenset({C.VIEW_RULES, C.CHANGE_RULES, C.READ_AUDIT_LOG, C.MANAGE_USERS}),
}


def capabilities_for(role: Role) -> frozenset[Capability]:
    return ROLE_CAPABILITIES[role]
