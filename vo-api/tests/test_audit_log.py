import datetime as dt

import pytest

from app.models import AuditEvent, utcnow
from app.permissions import Role
from tests.conftest import bearer


@pytest.fixture
async def events(sessionmaker):
    now = utcnow()
    rows = [
        AuditEvent(at=now - dt.timedelta(days=2), event="login", email="ann@example.com", ip="10.0.0.1"),
        AuditEvent(at=now - dt.timedelta(days=2), event="login_failed", email="bob_x@example.com", ip="10.0.0.2",
                   detail={"why": "password"}),
        AuditEvent(at=now - dt.timedelta(days=1), event="rule_switched", email="ann@example.com",
                   detail={"rule": "dup_payment", "enabled": False}),
        AuditEvent(at=now - dt.timedelta(days=40), event="login", email="old@example.com"),
        AuditEvent(at=now, event="login", email="ann@example.com", ip="10.0.0.1"),
    ]
    async with sessionmaker() as s:
        s.add_all(rows)
        await s.commit()


async def as_role(role, make_user, login):
    await make_user(role)
    return bearer(await login(f"{role.value}@example.com"))


async def test_full_log_newest_first_with_event_names(client, make_user, login, events):
    h = await as_role(Role.AUDITOR, make_user, login)
    body = (await client.get("/audit-log", headers=h)).json()
    # 5 seeded + the auditor's own login
    assert body["total"] == 6
    ats = [i["at"] for i in body["items"]]
    assert ats == sorted(ats, reverse=True)
    assert set(body["events"]) == {"login", "login_failed", "rule_switched"}
    failed = next(i for i in body["items"] if i["event"] == "login_failed")
    assert failed["detail"] == {"why": "password"} and failed["ip"] == "10.0.0.2"


@pytest.mark.parametrize("role", [Role.REVIEWER, Role.AUDITOR, Role.ICX_ADMIN])
async def test_full_log_roles(client, make_user, login, role):
    h = await as_role(role, make_user, login)
    assert (await client.get("/audit-log", headers=h)).status_code == 200


async def test_management_gets_summary_but_not_the_log(client, make_user, login, events):
    h = await as_role(Role.MANAGEMENT, make_user, login)
    assert (await client.get("/audit-log", headers=h)).status_code == 403
    r = await client.get("/audit-log/summary?days=30", headers=h)
    assert r.status_code == 200
    text = r.text
    # counts only: no names, no addresses, no details
    assert "example.com" not in text and "10.0.0" not in text and "dup_payment" not in text
    body = r.json()
    assert body["total"] == 5  # 4 seeded in the window + management's own login; the 40-day-old one is out
    assert dict((c["key"], c["count"]) for c in body["by_event"]) == {"login": 3, "login_failed": 1, "rule_switched": 1}


async def test_summary_has_every_day_of_the_window(client, make_user, login, events):
    h = await as_role(Role.AUDITOR, make_user, login)
    body = (await client.get("/audit-log/summary?days=7", headers=h)).json()
    assert len(body["by_day"]) == 7
    assert [d["key"] for d in body["by_day"]] == sorted(d["key"] for d in body["by_day"])
    assert sum(d["count"] for d in body["by_day"]) == body["total"]
    assert body["by_day"][-1]["key"] == utcnow().date().isoformat()


async def test_summary_not_for_users_without_either_capability(client, make_user, login):
    # every role has one of the two today, so this is the unauthenticated case
    assert (await client.get("/audit-log/summary")).status_code == 401
    assert (await client.get("/audit-log")).status_code == 401


async def test_filters(client, make_user, login, events):
    h = await as_role(Role.AUDITOR, make_user, login)
    only = (await client.get("/audit-log?event=login_failed", headers=h)).json()
    assert only["total"] == 1
    # the % and _ in an email filter are plain characters, not wildcards
    assert (await client.get("/audit-log?email=bob_x", headers=h)).json()["total"] == 1
    assert (await client.get("/audit-log?email=b_b", headers=h)).json()["total"] == 0
    assert (await client.get("/audit-log?email=%25", headers=h)).json()["total"] == 0
    assert (await client.get("/audit-log?email=ANN@", headers=h)).json()["total"] == 3
    today = utcnow().date().isoformat()
    assert (await client.get(f"/audit-log?since={today}", headers=h)).json()["total"] == 2  # ann's + auditor's login
    old = (utcnow().date() - dt.timedelta(days=40)).isoformat()
    assert (await client.get(f"/audit-log?since={old}&until={old}", headers=h)).json()["total"] == 1


async def test_paging(client, make_user, login, events):
    h = await as_role(Role.AUDITOR, make_user, login)
    p1 = (await client.get("/audit-log?limit=4", headers=h)).json()
    p2 = (await client.get("/audit-log?limit=4&offset=4", headers=h)).json()
    assert len(p1["items"]) == 4 and len(p2["items"]) == 2 and p1["total"] == 6
    assert not {i["id"] for i in p1["items"]} & {i["id"] for i in p2["items"]}
    assert (await client.get("/audit-log?limit=201", headers=h)).status_code == 422


async def test_reviewer_sees_other_addresses_masked_and_their_own_in_full(client, make_user, login, events):
    h = await as_role(Role.REVIEWER, make_user, login)
    body = (await client.get("/audit-log", headers=h)).json()
    emails = {i["email"] for i in body["items"]}
    assert "ann@example.com" not in emails and "bob_x@example.com" not in emails
    assert {"a***@example.com", "b***@example.com", "o***@example.com"} <= emails
    assert "reviewer@example.com" in emails  # their own login, in full


async def test_reviewer_email_filter_cannot_probe_other_people(client, make_user, login, events):
    h = await as_role(Role.REVIEWER, make_user, login)
    assert (await client.get("/audit-log?email=ann", headers=h)).json()["total"] == 0
    assert (await client.get("/audit-log?email=ann@example.com", headers=h)).json()["total"] == 0
    own = (await client.get("/audit-log?email=reviewer", headers=h)).json()
    assert own["total"] == 1 and own["items"][0]["email"] == "reviewer@example.com"


async def test_auditor_still_sees_every_address(client, make_user, login, events):
    h = await as_role(Role.AUDITOR, make_user, login)
    emails = {i["email"] for i in (await client.get("/audit-log", headers=h)).json()["items"]}
    assert {"ann@example.com", "bob_x@example.com", "old@example.com"} <= emails
