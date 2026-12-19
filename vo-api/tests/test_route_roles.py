"""Every route × every role: who is refused where (the code half of the permission-safety measure, SOW section 20).

RULES is the decision, written out per route: public, any signed-in person, or the capability a route needs (app/permissions.py says which roles
have it). The tests check, for every route the API serves:
  * the route has a decided rule, and the table has no rule for a route that is gone (a new route cannot ship without a decision);
  * nobody signed in: 401; a switched-off account: 401;
  * each role without the capability: exactly 403;
  * each role with it: neither 401 nor 403.
The calls are built so that no handler runs when a role is let through: a path value of the wrong type, or a body of the wrong type, is refused
with 422 AFTER the role check. Only calls that have neither (reads, and two harmless writes: an empty chat session, a daily open) really run,
against the test database. Nothing here reaches the network or a model.

Not covered here, and tested next to each feature: who may see which ROW (own chat sessions, own reminders, conversation members, the
platform admin's view of findings).
"""

import pytest
from sqlalchemy import update

from app.main import app
from app.models import User
from app.permissions import Capability as C
from app.permissions import Role, capabilities_for
from tests.conftest import PASSWORD, bearer

PUBLIC = "public"
SIGNED_IN = "signed_in"

RULES: dict[str, object] = {
    "POST /auth/login": PUBLIC,
    "POST /auth/refresh": PUBLIC,  # the refresh cookie, not a bearer token
    "POST /auth/logout": PUBLIC,
    "GET /health": PUBLIC,
    "GET /me": SIGNED_IN,
    "PATCH /me": SIGNED_IN,
    "POST /me/password": SIGNED_IN,
    "GET /sync/freshness": SIGNED_IN,  # the stale-data banner on every page
    "POST /opens": SIGNED_IN,  # the daily open of the adoption measure
    "GET /admin/users": C.MANAGE_USERS,
    "POST /admin/users": C.MANAGE_USERS,
    "PATCH /admin/users/{user_id}": C.MANAGE_USERS,
    "GET /sync/status": C.MANAGE_USERS,
    "POST /sync/now": C.MANAGE_USERS,
    "GET /chat/metadata": C.MANAGE_USERS,
    "GET /findings": C.VIEW_FINDINGS,
    "GET /findings/{finding_id}": C.VIEW_FINDINGS,
    "POST /findings/{finding_id}/ack": C.VIEW_FINDINGS,
    "GET /review/findings": C.DECIDE_FINDINGS,
    "POST /review/findings/{finding_id}/decision": C.DECIDE_FINDINGS,
    "PATCH /review/proposals/{proposal_id}": C.APPROVE_PROPOSALS,
    "POST /review/proposals/{proposal_id}/approve": C.APPROVE_PROPOSALS,
    "POST /review/proposals/{proposal_id}/reject": C.APPROVE_PROPOSALS,
    "GET /rules": C.VIEW_RULES,
    "PATCH /rules/thresholds": C.CHANGE_RULES,
    "PATCH /rules/{code}": C.CHANGE_RULES,
    "GET /audit-log": C.READ_AUDIT_LOG,
    "GET /audit-log/summary": (C.READ_AUDIT_LOG, C.READ_AUDIT_SUMMARY),
    # Technical rows only (no record, name, amount or question): the Dashboard's live feed reads them, so they follow the audit log, not the
    # Automation menu group (view_automation), which only decides who sees the operator screens.
    "GET /activity": (C.READ_AUDIT_LOG, C.READ_AUDIT_SUMMARY),
    "GET /jobs": (C.READ_AUDIT_LOG, C.READ_AUDIT_SUMMARY),
    "GET /chat/status": C.VIEW_DASHBOARDS,
    "GET /chat/sessions": C.VIEW_DASHBOARDS,
    "POST /chat/sessions": C.VIEW_DASHBOARDS,
    "GET /chat/sessions/{session_id}": C.VIEW_DASHBOARDS,
    "DELETE /chat/sessions/{session_id}": C.VIEW_DASHBOARDS,
    "POST /chat": C.VIEW_DASHBOARDS,
    # The asker's own proposals (404 for anybody else); confirming re-checks work_missions (a mission) or view_missions (a reminder) inside.
    "POST /chat/actions/{action_id}/confirm": C.VIEW_DASHBOARDS,
    "POST /chat/actions/{action_id}/dismiss": C.VIEW_DASHBOARDS,
    "GET /dashboards/overview": C.VIEW_DASHBOARDS,
    "GET /dashboards/overview/breakdown": C.VIEW_DASHBOARDS,
    "GET /dashboards/executive": C.VIEW_DASHBOARDS,
    "GET /dashboards/today": C.VIEW_DASHBOARDS,
    "GET /boards/sales": C.VIEW_DASHBOARDS,
    "GET /briefing": C.VIEW_DASHBOARDS,
    "GET /receivables": C.VIEW_DASHBOARDS,
    # single invoices and statements (plans/invoices-design.md, 2026-12-18): the same people as Accounting & collections
    "GET /invoices": C.VIEW_DASHBOARDS,
    "GET /invoices/{invoice_id}": C.VIEW_DASHBOARDS,
    "GET /partners": C.VIEW_DASHBOARDS,
    "GET /statements": C.VIEW_DASHBOARDS,
    "GET /spend": C.VIEW_CONTROL,
    "GET /control-tower": C.VIEW_CONTROL,
    "GET /kpis": C.VIEW_CONTROL,
    "POST /control-tower/pause": C.PAUSE_OFFICE,
    "GET /permissions": C.VIEW_PERMISSIONS,
    "GET /missions": C.VIEW_MISSIONS,
    "GET /missions/needs": C.VIEW_MISSIONS,
    "GET /missions/{mission_id}": C.VIEW_MISSIONS,
    "GET /reminders": C.VIEW_MISSIONS,
    "POST /reminders": C.VIEW_MISSIONS,  # one's own private reminders: the auditor too
    "POST /reminders/{reminder_id}/done": C.VIEW_MISSIONS,
    "POST /missions": C.WORK_MISSIONS,
    "GET /decisions": C.VIEW_MISSIONS,  # the decision log (SOW S06, 2026-12-19): read by everyone who sees missions
    "POST /decisions": C.WORK_MISSIONS,
    "POST /decisions/{decision_id}/withdraw": C.WORK_MISSIONS,
    "PATCH /missions/{mission_id}": C.WORK_MISSIONS,
    "POST /missions/{mission_id}/move": C.WORK_MISSIONS,
    "POST /missions/{mission_id}/block": C.WORK_MISSIONS,
    "POST /missions/{mission_id}/notes": C.WORK_MISSIONS,
    # routines (plans/routines-design.md, 2026-12-18): the ICX admin drafts, edits, pauses and cancels; only management approves, resumes,
    # switches the mode and runs one now
    "GET /schedules/kinds": C.MANAGE_ROUTINES,
    "GET /schedules": C.MANAGE_ROUTINES,
    "POST /schedules": C.MANAGE_ROUTINES,
    "PATCH /schedules/{schedule_id}": C.MANAGE_ROUTINES,
    "POST /schedules/{schedule_id}/pause": C.MANAGE_ROUTINES,
    "POST /schedules/{schedule_id}/cancel": C.MANAGE_ROUTINES,
    "GET /schedules/{schedule_id}/runs": C.MANAGE_ROUTINES,
    "POST /schedules/{schedule_id}/approve": C.APPROVE_ROUTINES,
    "POST /schedules/{schedule_id}/resume": C.APPROVE_ROUTINES,
    "POST /schedules/{schedule_id}/mode": C.APPROVE_ROUTINES,
    "POST /schedules/{schedule_id}/run": C.APPROVE_ROUTINES,
    # the reports routines delivered: one's own only (404 for anybody else's), the audience of the briefing
    "GET /inbox": C.VIEW_DASHBOARDS,
    "GET /inbox/{item_id}": C.VIEW_DASHBOARDS,
    "POST /inbox/{item_id}/read": C.VIEW_DASHBOARDS,
    "GET /messenger/switch": C.SWITCH_MESSENGER,
    "POST /messenger/switch": C.SWITCH_MESSENGER,
    "GET /messenger/unread": C.USE_MESSENGER,
    "GET /messenger/people": C.USE_MESSENGER,
    "GET /messenger/conversations": C.USE_MESSENGER,
    "POST /messenger/conversations": C.USE_MESSENGER,
    "POST /messenger/direct": C.USE_MESSENGER,
    "GET /messenger/conversations/{conversation_id}": C.USE_MESSENGER,
    "PATCH /messenger/conversations/{conversation_id}": C.USE_MESSENGER,
    "POST /messenger/conversations/{conversation_id}/join": C.USE_MESSENGER,
    "POST /messenger/conversations/{conversation_id}/members": C.USE_MESSENGER,
    "DELETE /messenger/conversations/{conversation_id}/members/{user_id}": C.USE_MESSENGER,
    "POST /messenger/conversations/{conversation_id}/mute": C.USE_MESSENGER,
    "POST /messenger/conversations/{conversation_id}/read": C.USE_MESSENGER,
    "GET /messenger/conversations/{conversation_id}/messages": C.USE_MESSENGER,
    "POST /messenger/conversations/{conversation_id}/messages": C.USE_MESSENGER,
    "PATCH /messenger/messages/{message_id}": C.USE_MESSENGER,
    "DELETE /messenger/messages/{message_id}": C.USE_MESSENGER,
    "GET /messenger/messages/{message_id}/thread": C.USE_MESSENGER,
    "POST /messenger/messages/{message_id}/pin": C.USE_MESSENGER,
    "DELETE /messenger/messages/{message_id}/pin": C.USE_MESSENGER,
}


def served() -> dict[str, dict]:
    """Every route the API serves, from its own OpenAPI description: "METHOD /path" -> the operation."""
    out = {}
    for path, ops in app.openapi()["paths"].items():
        for method, op in ops.items():
            out[f"{method.upper()} {path}"] = op
    return out


def probe(key: str, op: dict) -> tuple[str, str, object]:
    """The request for one route: (method, url, json body or None). A typed path value gets a value of the wrong type, else a body gets a body
    of the wrong type, so a role that is let through stops at 422 before the handler runs."""
    method, path = key.split(" ", 1)
    broken = False
    for p in op.get("parameters", []):
        if p["in"] != "path":
            continue
        schema = p.get("schema", {})
        typed = schema.get("type") == "integer" or schema.get("format") == "uuid"
        path = path.replace("{" + p["name"] + "}", "not-a-valid-value" if typed else "probe")
        broken = broken or typed
    body = [] if (not broken and "requestBody" in op) else None
    return method, path, body


def allowed(role: Role, rule: object) -> bool:
    if rule == SIGNED_IN:
        return True
    have = capabilities_for(role)
    return any(c in have for c in rule) if isinstance(rule, tuple) else rule in have


async def call(client, method: str, url: str, body: object, headers: dict | None = None) -> int:
    kw = {"headers": headers or {}}
    if body is not None:
        kw["json"] = body
    return (await client.request(method, url, **kw)).status_code


def guarded() -> list[tuple[str, dict]]:
    return [(k, op) for k, op in sorted(served().items()) if RULES.get(k) != PUBLIC]


# ---- the table is complete -----------------------------------------------------------------------------------------------

def test_every_route_has_a_decided_rule_and_no_rule_is_left_over():
    routes = set(served())
    assert sorted(routes - set(RULES)) == [], "a route without a decided rule: add it to RULES"
    assert sorted(set(RULES) - routes) == [], "a rule for a route that is gone: remove it from RULES"


def test_the_probe_never_lets_a_write_run():
    """A call that really runs has no wrong-typed path value and no body: only reads and the two harmless writes may be in that list."""
    runs = [k for k, op in served().items() if RULES[k] != PUBLIC and probe(k, op)[2] is None
            and not any(p["in"] == "path" for p in op.get("parameters", []))]
    writes = sorted(k for k in runs if not k.startswith("GET "))
    assert writes == ["POST /chat/sessions", "POST /opens"]


# ---- who is refused ------------------------------------------------------------------------------------------------------

async def test_nobody_signed_in_gets_401_on_every_guarded_route(client):
    wrong = []
    for key, op in guarded():
        method, url, body = probe(key, op)
        if (code := await call(client, method, url, body)) != 401:
            wrong.append(f"{key}: {code}")
    assert wrong == []


async def test_a_switched_off_account_gets_401_on_every_guarded_route(client, make_user, login, sessionmaker):
    u = await make_user(Role.ICX_ADMIN)  # the role with the most capabilities
    h = bearer(await login(u.email, PASSWORD))
    async with sessionmaker() as s:
        await s.execute(update(User).where(User.id == u.id).values(is_active=False))
        await s.commit()
    wrong = []
    for key, op in guarded():
        method, url, body = probe(key, op)
        if (code := await call(client, method, url, body, h)) != 401:
            wrong.append(f"{key}: {code}")
    assert wrong == []


@pytest.mark.parametrize("role", list(Role))
async def test_each_role_is_refused_exactly_where_its_capabilities_say(client, make_user, login, role):
    u = await make_user(role)
    h = bearer(await login(u.email, PASSWORD))
    wrong = []
    for key, op in guarded():
        method, url, body = probe(key, op)
        code = await call(client, method, url, body, h)
        if allowed(role, RULES[key]):
            if code in (401, 403):
                wrong.append(f"{key}: refused with {code}, the rule lets {role.value} in")
        elif code != 403:
            wrong.append(f"{key}: {code}, the rule refuses {role.value}")
    assert wrong == []


def test_every_role_is_tested_and_each_one_is_refused_somewhere():
    """A role that may do everything would make the refusal test above prove nothing for it."""
    rules = [r for r in RULES.values() if r != PUBLIC]
    for role in Role:
        assert any(not allowed(role, r) for r in rules), f"{role.value} is refused nowhere"
