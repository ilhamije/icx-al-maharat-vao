"""The control tower (SOW S15) and its one switch. Fake model, fake mirror, fake mailer: nothing here reaches the network or a paid model."""

import datetime as dt

import pytest
from sqlalchemy import select

from app.alerts.mail import FakeMailer
from app.alerts.service import deliver, queue
from app.chat.llm import FakeLLM
from app.chat.mirror import FakeMirror
from app.config import Settings, get_settings
from app.main import app
from app.models import AlertNotice, AuditEvent, CostEntry, Finding, Proposal, SyncRun
from app.permissions import Role
from app.routers.chat import get_llm, get_mirror
from tests.conftest import PASSWORD, bearer

UTC = dt.UTC


@pytest.fixture(autouse=True)
def _clean():
    yield
    app.dependency_overrides.pop(get_llm, None)
    app.dependency_overrides.pop(get_mirror, None)


async def signed_in(make_user, login, role=Role.MANAGEMENT):
    u = await make_user(role)
    return u, bearer(await login(u.email, PASSWORD))


async def a_finding_with_a_proposal(sm, *, source="engine", state="draft"):
    async with sm() as s:
        f = Finding(source=source, rule_code="r", layer=1, score=80, reference="JE/2026/0001", title_en="Round amount", title_ar="مبلغ مقرّب",
                    explanation_en="e", explanation_ar="e")
        s.add(f)
        await s.flush()
        s.add(Proposal(finding_id=f.id, summary="reverse it", state=state))
        await s.commit()
        return f.id


# ---- who may open it and who may pause ---------------------------------------------------------------------------------

@pytest.mark.parametrize("role,code", [(Role.MANAGEMENT, 200), (Role.ICX_ADMIN, 200), (Role.REVIEWER, 403), (Role.AUDITOR, 403)])
async def test_the_tower_is_for_management_and_the_icx_admin(client, make_user, login, role, code):
    _, h = await signed_in(make_user, login, role)
    assert (await client.get("/control-tower", headers=h)).status_code == code
    assert (await client.post("/control-tower/pause", json={"paused": True}, headers=h)).status_code == code


async def test_the_tower_needs_a_signed_in_user(client):
    assert (await client.get("/control-tower")).status_code == 401
    assert (await client.post("/control-tower/pause", json={"paused": True})).status_code == 401


# ---- what it shows -------------------------------------------------------------------------------------------------------

async def test_approvals_name_their_finding_only_for_a_person_who_may_see_findings(client, make_user, login, sessionmaker):
    fid = await a_finding_with_a_proposal(sessionmaker)
    await a_finding_with_a_proposal(sessionmaker, state="approved")
    _, hm = await signed_in(make_user, login, Role.MANAGEMENT)
    a = (await client.get("/control-tower", headers=hm)).json()["approvals"]
    assert a["waiting"] == 1 and len(a["items"]) == 1
    assert a["items"][0]["finding_id"] == str(fid) and a["items"][0]["reference"] == "JE/2026/0001" and a["items"][0]["demo"] is False
    _, hi = await signed_in(make_user, login, Role.ICX_ADMIN)  # no VIEW_FINDINGS: the count, not the items
    assert (await client.get("/control-tower", headers=hi)).json()["approvals"] == {"waiting": 1, "items": None}


async def test_autonomy_is_the_real_level_of_each_action_with_counts(client, make_user, login, sessionmaker):
    await a_finding_with_a_proposal(sessionmaker, state="approved")
    await a_finding_with_a_proposal(sessionmaker, source="demo")
    async with sessionmaker() as s:
        s.add(CostEntry(department="bi", purpose="chat", model="claude-sonnet-5-5", calls=2, cost_micros=140, ok=True))
        s.add(CostEntry(department="bi", purpose="chat", model="claude-sonnet-5-5", calls=1, cost_micros=70, ok=False))
        await s.commit()
    _, h = await signed_in(make_user, login)
    rows = {r["action"]: r for r in (await client.get("/control-tower", headers=h)).json()["autonomy"]}
    assert list(rows) == ["answer_questions", "flag_findings", "propose_entries", "chat_actions", "run_routines", "routine_missions", "send_alerts",
                          "write_odoo", "approve_money"]
    assert rows["answer_questions"]["level"] == "off"  # the chat is not switched on in tests
    assert rows["answer_questions"]["evidence"]["asked"] == 2 and rows["answer_questions"]["evidence"]["answered"] == 1
    assert rows["flag_findings"]["evidence"]["flagged"] == 1 and rows["flag_findings"]["evidence"]["demo"] == 1  # demo findings are not evidence
    assert rows["propose_entries"]["level"] == "suggest" and rows["propose_entries"]["evidence"] == {"approved": 1, "rejected": 0, "waiting": 1}
    assert rows["chat_actions"]["level"] == "off"  # it lives inside the chat, which is off in tests (tests/test_chat_actions.py has it on)
    assert {k: v for k, v in rows["chat_actions"]["evidence"].items() if k != "since"} == {"confirmed": 0, "dismissed": 0, "proposed": 0}
    assert rows["run_routines"]["level"] == "off" and rows["routine_missions"]["level"] == "off"  # VO_ROUTINES_ENABLED is false in tests
    assert {k: v for k, v in rows["run_routines"]["evidence"].items() if k != "since"} == {"done": 0, "skipped": 0, "failed": 0}
    assert {k: v for k, v in rows["routine_missions"]["evidence"].items() if k != "since"} == {"made": 0}
    assert rows["send_alerts"]["level"] == "off"
    assert rows["write_odoo"]["level"] == "locked" and rows["approve_money"]["level"] == "locked"


async def test_health_says_what_is_not_built_or_not_read(client, make_user, login, sessionmaker):
    async with sessionmaker() as s:
        s.add(SyncRun(kind="light", status="ok", started_at=dt.datetime.now(UTC), finished_at=dt.datetime.now(UTC)))
        await s.commit()
    _, h = await signed_in(make_user, login)
    rows = {r["key"]: r for r in (await client.get("/control-tower", headers=h)).json()["health"]}
    assert rows["source"]["state"] == "ok"
    assert rows["mirror"]["state"] == "warn"  # synced but not yet proven against the source
    assert rows["model"]["state"] == "off"
    assert rows["fallback"]["state"] == "none" and rows["credit"]["state"] == "unknown"
    assert rows["alerts"]["state"] == "off"
    assert rows["routines"]["state"] == "off"  # VO_ROUTINES_ENABLED is false in tests (tests/test_routines_runner.py has it on)


async def test_the_tower_carries_the_spend_summary(client, make_user, login):
    _, h = await signed_in(make_user, login)
    body = (await client.get("/control-tower", headers=h)).json()
    assert body["spend"]["currency"] == "SAR" and body["paused"]["paused"] is False


# ---- the switch ----------------------------------------------------------------------------------------------------------

async def test_pausing_stops_the_chat_before_any_paid_call_and_resuming_restarts_it(client, make_user, login, sessionmaker):
    async with sessionmaker() as s:
        s.add(SyncRun(kind="light", status="ok", started_at=dt.datetime.now(UTC), finished_at=dt.datetime.now(UTC)))
        await s.commit()
    llm = FakeLLM([[{"type": "text", "text": "ok"}]])
    app.dependency_overrides[get_llm] = lambda: llm
    app.dependency_overrides[get_mirror] = lambda: FakeMirror()
    u, h = await signed_in(make_user, login)

    r = await client.post("/control-tower/pause", json={"paused": True}, headers=h)
    assert r.json()["paused"] is True and r.json()["by"] == u.full_name
    assert (await client.get("/chat/status", headers=h)).json()["paused"] is True
    r = await client.post("/chat", json={"message": "q"}, headers=h)
    assert r.status_code == 503 and r.json()["detail"]["code"] == "paused"
    assert llm.calls == []
    async with sessionmaker() as s:
        assert (await s.execute(select(CostEntry))).first() is None  # nothing was paid for

    await client.post("/control-tower/pause", json={"paused": False}, headers=h)
    assert (await client.post("/chat", json={"message": "q"}, headers=h)).status_code == 200


async def test_the_switch_is_audited_once_per_change(client, make_user, login, sessionmaker):
    _, h = await signed_in(make_user, login, Role.ICX_ADMIN)
    for v in (True, True, False):
        await client.post("/control-tower/pause", json={"paused": v}, headers=h)
    async with sessionmaker() as s:
        events = [e.event for e in (await s.execute(select(AuditEvent).where(AuditEvent.event.in_(("office_paused", "office_resumed")))
                                                    .order_by(AuditEvent.id))).scalars()]
    assert events == ["office_paused", "office_resumed"]


async def test_no_alert_email_is_sent_while_paused_and_the_notice_waits(client, make_user, login, sessionmaker):
    now = dt.datetime.now(UTC)
    cfg = Settings(database_url="sqlite+aiosqlite://", jwt_secret="x" * 40, alerts_enabled=True, smtp_host="smtp.test", smtp_from="vo@test")
    await make_user(Role.ICX_ADMIN, language="en", email="admin@example.com")
    async with sessionmaker() as s:
        s.add(SyncRun(kind="full", status="ok", started_at=now - dt.timedelta(hours=1), finished_at=now - dt.timedelta(hours=1),
                      proof={"ok": False, "level": "full"}))
        await s.commit()
    assert await queue(sessionmaker, cfg, now=now) == 1
    _, h = await signed_in(make_user, login)
    await client.post("/control-tower/pause", json={"paused": True}, headers=h)
    m = FakeMailer()
    assert await deliver(sessionmaker, cfg, m, now=now) == 0 and m.sent == []
    async with sessionmaker() as s:
        assert (await s.execute(select(AlertNotice.state))).scalar_one() == "pending"
    await client.post("/control-tower/pause", json={"paused": False}, headers=h)
    assert await deliver(sessionmaker, cfg, m, now=now) == 1


def test_settings_are_not_changed_by_these_tests():
    assert get_settings().chat_enabled is False and get_settings().alerts_enabled is False
