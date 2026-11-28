import pytest
from sqlalchemy import select

from app.demo_data import build_demo
from app.models import AuditEvent
from app.permissions import Role
from app.rules_catalog import CHECK_CODES, CHECKS
from tests.conftest import bearer


@pytest.fixture
async def seeded(sessionmaker):
    findings, proposals = build_demo()
    async with sessionmaker() as s:
        s.add_all(findings)
        await s.flush()
        s.add_all(proposals)
        await s.commit()
    return findings


async def as_role(role, make_user, login):
    await make_user(role)
    return bearer(await login(f"{role.value}@example.com"))


def test_every_demo_rule_code_is_in_the_catalog():
    findings, _ = build_demo()
    assert {f.rule_code for f in findings} <= CHECK_CODES


@pytest.mark.parametrize("role", [Role.REVIEWER, Role.AUDITOR, Role.ICX_ADMIN])
async def test_the_checks_can_be_read_by_reviewer_auditor_and_icx_admin(client, make_user, login, role):
    h = await as_role(role, make_user, login)
    body = (await client.get("/rules", headers=h)).json()
    assert len(body["rules"]) == len(CHECKS) and all(r["enabled"] for r in body["rules"])
    assert body["thresholds"] == {"high_min": 75, "medium_min": 40, "default_high_min": 75, "default_medium_min": 40}
    assert body["engine_running"] is False


async def test_management_cannot_even_read_the_checks(client, make_user, login):
    h = await as_role(Role.MANAGEMENT, make_user, login)
    assert (await client.get("/rules", headers=h)).status_code == 403


@pytest.mark.parametrize("role", [Role.MANAGEMENT, Role.REVIEWER, Role.AUDITOR])
async def test_only_the_icx_admin_can_change_checks_and_thresholds(client, make_user, login, sessionmaker, role):
    """2026-11-28 (Ilham): rules and thresholds are admin-only. The reviewer reads them but a change is refused by the API."""
    h = await as_role(role, make_user, login)
    assert (await client.patch("/rules/dup_payment", json={"enabled": False}, headers=h)).status_code == 403
    assert (await client.patch("/rules/thresholds", json={"high_min": 80, "medium_min": 50}, headers=h)).status_code == 403


async def test_not_signed_in(client):
    assert (await client.get("/rules")).status_code == 401


async def test_switch_is_stored_and_audited_once(client, make_user, login, sessionmaker):
    h = await as_role(Role.ICX_ADMIN, make_user, login)
    r = await client.patch("/rules/dup_payment", json={"enabled": False}, headers=h)
    assert r.status_code == 200
    state = {x["code"]: x["enabled"] for x in r.json()["rules"]}
    assert state["dup_payment"] is False and state["round_payment"] is True
    # same value again: no second audit row
    await client.patch("/rules/dup_payment", json={"enabled": False}, headers=h)
    assert {x["code"]: x["enabled"] for x in (await client.get("/rules", headers=h)).json()["rules"]}["dup_payment"] is False
    await client.patch("/rules/dup_payment", json={"enabled": True}, headers=h)
    async with sessionmaker() as s:
        rows = (await s.execute(select(AuditEvent).where(AuditEvent.event == "rule_switched"))).scalars().all()
    assert [r.detail["enabled"] for r in rows] == [False, True]


async def test_unknown_rule_is_404(client, make_user, login):
    h = await as_role(Role.ICX_ADMIN, make_user, login)
    assert (await client.patch("/rules/nope", json={"enabled": False}, headers=h)).status_code == 404


async def test_open_findings_per_rule(client, make_user, login, seeded):
    h = await as_role(Role.ICX_ADMIN, make_user, login)
    rules = {r["code"]: r for r in (await client.get("/rules", headers=h)).json()["rules"]}
    assert rules["dup_payment"]["open_findings"] == 1
    assert rules["benford_deviation"]["open_findings"] == 0


@pytest.mark.parametrize(
    "body",
    [
        {"high_min": 50, "medium_min": 50},  # equal
        {"high_min": 40, "medium_min": 60},  # reversed
        {"high_min": 101, "medium_min": 40},
        {"high_min": 75, "medium_min": 0},
        {"high_min": 1, "medium_min": 1},
    ],
)
async def test_bad_thresholds_rejected(client, make_user, login, body):
    h = await as_role(Role.ICX_ADMIN, make_user, login)
    assert (await client.patch("/rules/thresholds", json=body, headers=h)).status_code == 422


async def test_new_thresholds_change_severity_counts_and_queue(client, make_user, login, seeded, sessionmaker):
    admin = await as_role(Role.ICX_ADMIN, make_user, login)  # the admin sets the thresholds ...
    h = await as_role(Role.REVIEWER, make_user, login)  # ... the reviewer reads findings and the queue
    before = (await client.get("/findings", headers=h)).json()["open_counts"]
    assert before == {"high": 2, "medium": 3, "low": 2}
    # demo scores: 92 81 63 55 44 28 18
    r = await client.patch("/rules/thresholds", json={"high_min": 60, "medium_min": 30}, headers=admin)
    assert r.status_code == 200 and r.json()["thresholds"]["high_min"] == 60
    body = (await client.get("/findings", headers=h)).json()
    assert body["open_counts"] == {"high": 3, "medium": 2, "low": 2}
    assert [i["severity"] for i in body["items"]] == ["high", "high", "high", "medium", "medium", "low", "low"]
    assert (await client.get("/findings?severity=medium", headers=h)).json()["total"] == 2
    queue = (await client.get("/review/findings", headers=h)).json()
    assert queue["total"] == 5  # score 30+ now (28 and 18 stay out)
    # the detail view agrees with the list
    fid = body["items"][2]["id"]
    assert (await client.get(f"/findings/{fid}", headers=h)).json()["severity"] == "high"
    async with sessionmaker() as s:
        ev = (await s.execute(select(AuditEvent).where(AuditEvent.event == "thresholds_changed"))).scalars().one()
    assert ev.detail == {"from": {"high_min": 75, "medium_min": 40}, "to": {"high_min": 60, "medium_min": 30}}
