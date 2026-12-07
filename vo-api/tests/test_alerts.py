"""The alert path: who is told what, once per episode, never with figures, never from demo data, never to the network."""

import datetime as dt
import uuid

from sqlalchemy import select

from app.alerts.logic import Condition, conditions, render
from app.alerts.mail import FakeMailer, build_mailer
from app.alerts.service import deliver, queue
from app.config import Settings
from app.models import AlertNotice, AppSetting, AuditEvent, Finding, SyncRun, User, utcnow
from app.permissions import Role
from app.sync.worker import HEARTBEAT_KEY

NOW = dt.datetime(2026, 12, 3, 12, 0, tzinfo=dt.UTC)


def cfg(**kw) -> Settings:
    base = dict(database_url="sqlite+aiosqlite://", jwt_secret="x" * 40, alerts_enabled=True, smtp_host="smtp.test", smtp_from="vo@test",
                app_url="https://vo.test")
    base.update(kw)
    return Settings(**base)


def test_conditions_and_their_episodes():
    c = conditions(stale=True, stale_since=NOW, heartbeat_at=NOW - dt.timedelta(minutes=30), now=NOW, silent_minutes=10, high_finding_ids=["f1"])
    assert [(x.kind, x.episode) for x in c] == [("stale", NOW.isoformat()), ("worker_silent", (NOW - dt.timedelta(minutes=30)).isoformat()), ("finding_high", "f1")]
    assert conditions(stale=False, stale_since=None, heartbeat_at=NOW - dt.timedelta(minutes=5), now=NOW, silent_minutes=10, high_finding_ids=[]) == []
    assert conditions(stale=False, stale_since=None, heartbeat_at=None, now=NOW, silent_minutes=10, high_finding_ids=[]) == []  # never reported: not "silent"
    assert Condition("stale", "e").key == "stale:e"


def test_the_email_has_no_figures_and_follows_the_language():
    subject, body = render(["stale", "finding_high", "finding_high"], "en", "https://vo.test/")
    assert "3 alert" in subject and "2 new high-priority" in body and "https://vo.test/sync" in body and "https://vo.test/alerts" in body
    ar_subject, ar_body = render(["worker_silent"], "ar", "")
    assert "عامل المزامنة" in ar_body and "http" not in ar_body
    assert render(["stale"], "xx", "")[1] == render(["stale"], "ar", "")[1]  # unknown language falls back to Arabic, the default


def test_nothing_is_built_unless_switched_on_and_configured():
    assert build_mailer(Settings(database_url="sqlite+aiosqlite://", jwt_secret="x" * 40)) is None
    assert build_mailer(cfg(alerts_enabled=False)) is None
    assert build_mailer(cfg(smtp_host="")) is None
    assert build_mailer(cfg()) is not None  # built, not used: no network is touched until send()


async def users(make_user):
    return {r: await make_user(r, language="en") for r in (Role.ICX_ADMIN, Role.MANAGEMENT, Role.REVIEWER, Role.AUDITOR)}


async def stale_run(sm):
    async with sm() as s:
        s.add(SyncRun(kind="full", status="ok", started_at=NOW - dt.timedelta(hours=1), finished_at=NOW - dt.timedelta(hours=1), proof={"ok": False, "level": "full"}))
        await s.commit()


async def finding(sm, *, score=90, source="engine", age_hours=1):
    async with sm() as s:
        f = Finding(source=source, rule_code="r", layer=1, score=score, reference="DOC-1 1234.50", title_en="t", title_ar="t", explanation_en="e",
                    explanation_ar="e", created_at=NOW - dt.timedelta(hours=age_hours))
        s.add(f)
        await s.commit()
        return f.id


async def notices(sm):
    async with sm() as s:
        return (await s.execute(select(AlertNotice).order_by(AlertNotice.id))).scalars().all()


async def test_stale_copy_goes_to_the_icx_admin_only_and_once(sessionmaker, make_user):
    u = await users(make_user)
    await stale_run(sessionmaker)
    assert await queue(sessionmaker, cfg(), now=NOW) == 1
    assert await queue(sessionmaker, cfg(), now=NOW + dt.timedelta(minutes=5)) == 0  # same episode: not again
    (n,) = await notices(sessionmaker)
    assert n.user_id == u[Role.ICX_ADMIN].id and n.kind == "stale"
    m = FakeMailer()
    assert await deliver(sessionmaker, cfg(), m, now=NOW) == 1
    assert [to for to, *_ in m.sent] == [u[Role.ICX_ADMIN].email]
    assert await deliver(sessionmaker, cfg(), m, now=NOW) == 0 and len(m.sent) == 1  # sent notices are never resent


async def test_a_silent_worker_is_told_after_the_wait_and_a_new_silence_is_a_new_episode(sessionmaker, make_user):
    await users(make_user)
    async with sessionmaker() as s:
        s.add(AppSetting(key=HEARTBEAT_KEY, value={"at": (NOW - dt.timedelta(minutes=5)).isoformat(), "state": "idle"}))
        await s.commit()
    assert await queue(sessionmaker, cfg(), now=NOW) == 0  # 5 minutes is a blip, not an outage
    assert await queue(sessionmaker, cfg(), now=NOW + dt.timedelta(minutes=10)) == 1
    async with sessionmaker() as s:  # it came back, then went silent again later
        row = await s.get(AppSetting, HEARTBEAT_KEY)
        row.value = {"at": (NOW + dt.timedelta(hours=3)).isoformat(), "state": "idle"}
        await s.commit()
    assert await queue(sessionmaker, cfg(), now=NOW + dt.timedelta(hours=4)) == 1
    assert len(await notices(sessionmaker)) == 2


async def test_a_new_high_finding_goes_to_management_and_reviewers_in_one_email_each(sessionmaker, make_user):
    u = await users(make_user)
    for _ in range(3):
        await finding(sessionmaker)
    assert await queue(sessionmaker, cfg(), now=NOW) == 6  # 3 findings x 2 people
    m = FakeMailer()
    assert await deliver(sessionmaker, cfg(), m, now=NOW) == 2  # one email each, not three
    assert sorted(to for to, *_ in m.sent) == sorted([u[Role.MANAGEMENT].email, u[Role.REVIEWER].email])
    for _, subject, body in m.sent:
        assert "3 alert" in subject and "3 new high-priority" in body
        assert "1234.50" not in body and "DOC-1" not in body  # no figure and no reference ever leaves in the email


async def test_demo_old_and_lower_findings_never_alert(sessionmaker, make_user):
    await users(make_user)
    await finding(sessionmaker, source="demo")
    await finding(sessionmaker, age_hours=30)
    await finding(sessionmaker, score=50)
    assert await queue(sessionmaker, cfg(), now=NOW) == 0


async def test_a_failed_send_is_retried_later_then_given_up_and_keeps_only_the_error_class(sessionmaker, make_user):
    await users(make_user)
    await stale_run(sessionmaker)
    await queue(sessionmaker, cfg(), now=NOW)
    bad = FakeMailer(fail=ConnectionRefusedError("smtp.test refused for secret@address"))
    assert await deliver(sessionmaker, cfg(), bad, now=NOW) == 0
    (n,) = await notices(sessionmaker)
    assert (n.state, n.attempts, n.error) == ("failed", 1, "ConnectionRefusedError")
    assert await deliver(sessionmaker, cfg(), bad, now=NOW + dt.timedelta(minutes=2)) == 0 and (await notices(sessionmaker))[0].attempts == 1  # too soon
    good = FakeMailer()
    assert await deliver(sessionmaker, cfg(), good, now=NOW + dt.timedelta(minutes=11)) == 1  # retried after the wait
    assert (await notices(sessionmaker))[0].state == "sent"
    # and a notice that keeps failing stops after the maximum
    await finding(sessionmaker)
    await queue(sessionmaker, cfg(), now=NOW + dt.timedelta(minutes=12))
    for i in range(6):
        await deliver(sessionmaker, cfg(), bad, now=NOW + dt.timedelta(minutes=30 + 11 * i))
    assert max(n.attempts for n in await notices(sessionmaker)) == 3


async def test_old_news_and_deactivated_people_are_skipped_not_sent(sessionmaker, make_user):
    u = await users(make_user)
    await stale_run(sessionmaker)
    await queue(sessionmaker, cfg(), now=NOW)
    m = FakeMailer()
    assert await deliver(sessionmaker, cfg(), m, now=NOW + dt.timedelta(hours=25)) == 0
    assert (await notices(sessionmaker))[0].error == "expired" and m.sent == []
    async with sessionmaker() as s:
        (await s.get(User, u[Role.MANAGEMENT].id)).is_active = False
        await s.commit()
    await finding(sessionmaker, age_hours=0)
    await queue(sessionmaker, cfg(), now=NOW)  # inactive people are not queued at all
    assert {n.user_id for n in await notices(sessionmaker)} <= {u[Role.ICX_ADMIN].id, u[Role.REVIEWER].id}


async def test_a_sent_alert_is_audited_with_counts_never_content(sessionmaker, make_user):
    await users(make_user)
    await finding(sessionmaker)
    await queue(sessionmaker, cfg(), now=NOW)
    await deliver(sessionmaker, cfg(), FakeMailer(), now=NOW)
    async with sessionmaker() as s:
        ev = (await s.execute(select(AuditEvent).where(AuditEvent.event == "alert_sent"))).scalars().all()
    assert len(ev) == 2 and all(e.detail == {"count": 1, "kinds": ["finding_high"]} for e in ev)
    assert uuid.UUID(str(ev[0].user_id))
