"""Roles and capabilities.

Source: the "Roles and permissions" table in plans/Virtual_Accountant_Office.html (v2.1).
Notes on the choices made where the plan is silent: progress/notes/roles-from-plan-v2.1.md
"""

from enum import StrEnum


class Role(StrEnum):
    OWNER = "owner"  # management and the ICX admin in one account: the owners and Ilham (decided by Ilham 2026-12-19); see OWNER_ROLES below
    MANAGEMENT = "management"
    REVIEWER = "reviewer"
    AUDITOR = "auditor"
    ICX_ADMIN = "icx_admin"
    STAFF = "staff"  # reps, collectors, warehouse, cashier: the messenger and their own settings, nothing else (2026-12-17, until the scope's per-person roles exist)


class Capability(StrEnum):
    VIEW_DASHBOARDS = "view_dashboards"  # ask questions and view dashboards
    VIEW_FINDINGS = "view_findings"  # see findings and alerts
    DECIDE_FINDINGS = "decide_findings"  # valid / error / fraud
    DRAFT_ENTRIES = "draft_entries"  # ask the agent to draft entries
    APPROVE_PROPOSALS = "approve_proposals"
    VIEW_RULES = "view_rules"  # see the checks and thresholds, read-only
    CHANGE_RULES = "change_rules"  # switch checks, set thresholds: ICX admin only (2026-11-28, Ilham; plan v2.1 also listed the reviewer)
    READ_AUDIT_LOG = "read_audit_log"  # the full log
    READ_AUDIT_EMAILS = "read_audit_emails"  # see other people's full email addresses in the log (auditor, ICX admin; not the reviewer, decided 2026-12-05)
    READ_AUDIT_SUMMARY = "read_audit_summary"  # management: summary only
    MANAGE_USERS = "manage_users"  # users, sync, connections
    VIEW_AUTOMATION = "view_automation"  # the Automation menu group (agents, tools, queues, background jobs): operators only, decided 2026-12-06
    VIEW_CONTROL = "view_control"  # the control tower (SOW S15): approvals waiting, autonomy, health, spend against the caps. Management and ICX admin, decided 2026-12-14
    PAUSE_OFFICE = "pause_office"  # the control tower's one switch: pause paid model calls and outbound alerts, and resume them. Same two roles, decided 2026-12-14
    VIEW_PERMISSIONS = "view_permissions"  # the permissions page (design handoff S21): this table, read-only. Management (the handoff), the auditor (checks who may do what) and the ICX admin, decided 2026-12-14
    VIEW_MISSIONS = "view_missions"  # the mission board (SOW S05) and one's own reminders. Every role but staff, decided 2026-12-16 (staff came on 2026-12-17)
    WORK_MISSIONS = "work_missions"  # create, change, move and own missions. Management, the reviewer and the ICX admin (Ilham, 2026-12-16; SOW §09 would keep the platform admin out of business data); the auditor only reads
    USE_MESSENGER = "use_messenger"  # the team messenger (SOW S12). Every role (Ilham, 2026-12-17); a conversation is still open to its members only, and the ICX admin cannot join an open channel by itself
    SWITCH_MESSENGER = "switch_messenger"  # switch the messenger off and on for everybody: the ICX admin (to be renamed superadmin) only, decided 2026-12-17
    # Routines (plans/routines-design.md, 2026-12-18; SOW R03 / P1 "it must not just run on its own"): a person drafts a routine, a manager approves it.
    MANAGE_ROUTINES = "manage_routines"  # list routines and their runs, draft, edit, pause, cancel. Management and the ICX admin
    APPROVE_ROUTINES = "approve_routines"  # approve, resume, switch shadow/act, Run now. Management only: the platform admin never starts a business routine alone


C = Capability

# ICX admin is "limited" on dashboards and findings in the plan (only when the client
# grants support access). That grant is not built, so ICX admin gets none of them yet.
ROLE_CAPABILITIES: dict[Role, frozenset[Capability]] = {
    Role.MANAGEMENT: frozenset(
        {C.VIEW_DASHBOARDS, C.VIEW_FINDINGS, C.DRAFT_ENTRIES, C.READ_AUDIT_SUMMARY, C.VIEW_CONTROL, C.PAUSE_OFFICE, C.VIEW_PERMISSIONS,
         C.VIEW_MISSIONS, C.WORK_MISSIONS, C.USE_MESSENGER, C.MANAGE_ROUTINES, C.APPROVE_ROUTINES}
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
            C.VIEW_MISSIONS,
            C.WORK_MISSIONS,
            C.USE_MESSENGER,
        }
    ),
    Role.AUDITOR: frozenset({C.VIEW_DASHBOARDS, C.VIEW_FINDINGS, C.VIEW_RULES, C.READ_AUDIT_LOG, C.READ_AUDIT_EMAILS, C.VIEW_PERMISSIONS, C.VIEW_MISSIONS, C.USE_MESSENGER}),
    Role.STAFF: frozenset({C.USE_MESSENGER}),
    # 2026-12-06 (Ilham): the ICX admin also gets the Dashboard and Ask the Accountant (VIEW_DASHBOARDS). The plan said "limited, only when the client
    # grants support access"; that grant is still not built, so this is a standing decision by the product owner, not a per-client switch.
    Role.ICX_ADMIN: frozenset(
        {C.VIEW_DASHBOARDS, C.VIEW_RULES, C.CHANGE_RULES, C.READ_AUDIT_LOG, C.READ_AUDIT_EMAILS, C.MANAGE_USERS, C.VIEW_AUTOMATION, C.VIEW_CONTROL, C.PAUSE_OFFICE,
         C.VIEW_PERMISSIONS, C.VIEW_MISSIONS, C.WORK_MISSIONS, C.USE_MESSENGER, C.SWITCH_MESSENGER, C.MANAGE_ROUTINES}
    ),
}


# The owner (2026-12-19, Ilham: "all 4 accounts are admin + management"): everything management may do and everything the ICX admin may do.
# It gives up the split those two roles keep (a routine drafted and approved by one person, the rules changed by the people they check);
# the audit log still names who did what. It is refused nowhere management and the ICX admin are both let in, and still refused the reviewer's
# decisions on findings and proposals.
ROLE_CAPABILITIES[Role.OWNER] = ROLE_CAPABILITIES[Role.MANAGEMENT] | ROLE_CAPABILITIES[Role.ICX_ADMIN]

# Where a rule names a role rather than a capability (the messenger's channels, the missions at twice their time, who alerts go to), the owner
# counts as both.
MANAGEMENT_ROLES = frozenset({Role.MANAGEMENT, Role.OWNER})
ADMIN_ROLES = frozenset({Role.ICX_ADMIN, Role.OWNER})


def is_management(role: str | Role) -> bool:
    return Role(role) in MANAGEMENT_ROLES


def capabilities_for(role: Role) -> frozenset[Capability]:
    return ROLE_CAPABILITIES[role]
