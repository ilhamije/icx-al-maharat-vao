"""The database backup check: what backup.sh records, how old is too old, who is told, and the control tower's line. No network, no mail
server (FakeMailer), no Postgres: the SQL of deploy/scripts/record-backup.sql is checked on a throwaway Postgres by hand (see the commit)."""

import datetime as dt

import pytest
from sqlalchemy import select

from app import backups
from app.alerts.logic import render
from app.alerts.service import queue
from app.config import Settings
from app.models import AlertNotice, AppSetting
from app.permissions import Role
from tests.conftest import PASSWORD, bearer

UTC = dt.UTC
NOW = dt.datetime(2026, 12, 20, 9, 0, tzinfo=UTC)
H = dt.timedelta(hours=1)
CFG = Settings(database_url="sqlite+aiosqlite://", jwt_secret="x" * 40, alerts_enabled=True, smtp_host="smtp.test", smtp_from="vo@test")


def judge(at=None, offsite=False, watch=None, now=NOW):
    return backups.judge(at=at, offsite=offsite, watch_since=watch, now=now, max_age_hours=26)


# ---- the rule ------------------------------------------------------------------------------------------------------------

def test_a_recent_backup_is_ok_off_site_and_amber_when_it_stays_on_the_server():
    assert judge(at=NOW - 7 * H, offsite=True).state == "ok"
    assert judge(at=NOW - 7 * H, offsite=False).state == "warn"
    assert judge(at=NOW - 26 * H, offsite=True).state == "ok"  # exactly the allowed age is still on time


def test_a_backup_older_than_the_allowed_age_is_bad_and_its_episode_is_that_backup():
    b = judge(at=NOW - 27 * H, offsite=True)
    assert b.state == "bad" and b.episode == (NOW - 27 * H).isoformat()


def test_no_backup_counts_only_once_the_deploy_is_older_than_the_allowed_age():
    assert judge(watch=NOW - 3 * H).state == "unknown" and judge(watch=NOW - 3 * H).episode is None  # the first night after a deploy
    late = judge(watch=NOW - 30 * H)
    assert late.state == "bad" and late.episode == f"none:{(NOW - 30 * H).isoformat()}"
    assert judge().state == "unknown"  # watching has not begun (no migration 0015 row): never an alarm on its own


async def test_the_row_backup_sh_writes_is_read_back(sessionmaker):
    async with sessionmaker() as s:
        s.add(AppSetting(key=backups.KEY, value={"at": "2026-12-20T02:30:05Z", "file": "vo-x.sql.gz", "bytes": 1500000, "offsite": False}))
        await s.commit()
        b = await backups.read(s, NOW, 26)
    assert b.state == "warn" and b.at == dt.datetime(2026, 12, 20, 2, 30, 5, tzinfo=UTC) and b.offsite is False


async def test_a_broken_row_is_treated_as_no_backup(sessionmaker):
    async with sessionmaker() as s:
        s.add(AppSetting(key=backups.KEY, value={"at": "yesterday"}))
        s.add(AppSetting(key=backups.WATCH_KEY, value={"at": (NOW - 40 * H).isoformat()}))
        await s.commit()
        assert (await backups.read(s, NOW, 26)).state == "bad"


# ---- who is told ---------------------------------------------------------------------------------------------------------

async def overdue(sessionmaker, at: dt.datetime):
    async with sessionmaker() as s:
        row = await s.get(AppSetting, backups.KEY)
        value = {"at": at.isoformat(), "file": "f", "bytes": 1, "offsite": True}
        if row is None:
            s.add(AppSetting(key=backups.KEY, value=value))
        else:
            row.value = value
        await s.commit()


async def test_an_overdue_backup_is_told_to_the_icx_admin_only_and_once(make_user, sessionmaker):
    admin = await make_user(Role.ICX_ADMIN)
    for role in (Role.MANAGEMENT, Role.REVIEWER, Role.AUDITOR, Role.STAFF):
        await make_user(role)
    now = dt.datetime.now(UTC)
    await overdue(sessionmaker, now - 30 * H)
    assert await queue(sessionmaker, CFG, now=now) == 1
    assert await queue(sessionmaker, CFG, now=now + H) == 0  # the same episode is not told twice
    async with sessionmaker() as s:
        n = (await s.execute(select(AlertNotice))).scalar_one()
    assert n.user_id == admin.id and n.kind == "backup_stale"


async def test_a_new_backup_ends_the_episode_and_the_next_miss_is_told_again(make_user, sessionmaker):
    await make_user(Role.ICX_ADMIN)
    now = dt.datetime.now(UTC)
    await overdue(sessionmaker, now - 30 * H)
    assert await queue(sessionmaker, CFG, now=now) == 1
    await overdue(sessionmaker, now - H)  # last night's backup arrived
    assert await queue(sessionmaker, CFG, now=now) == 0
    assert await queue(sessionmaker, CFG, now=now + 30 * H) == 1  # and then the backups stopped again


async def test_a_recent_backup_tells_nobody(make_user, sessionmaker):
    await make_user(Role.ICX_ADMIN)
    now = dt.datetime.now(UTC)
    await overdue(sessionmaker, now - 2 * H)
    assert await queue(sessionmaker, CFG, now=now) == 0


@pytest.mark.parametrize("lang,word", [("en", "backup"), ("ar", "نسخة احتياطية")])
def test_the_email_names_the_trouble_and_links_the_control_tower(lang, word):
    subject, body = render(["backup_stale"], lang, "https://vo.example")
    assert word in body and "https://vo.example/control" in body


# ---- the control tower ---------------------------------------------------------------------------------------------------

async def test_the_control_tower_shows_the_backup_line(client, make_user, login, sessionmaker):
    u = await make_user(Role.MANAGEMENT)
    h = bearer(await login(u.email, PASSWORD))

    async def line():
        rows = {r["key"]: r for r in (await client.get("/control-tower", headers=h)).json()["health"]}
        return rows["backup"]

    assert (await line())["state"] == "unknown"  # nothing recorded, watching not begun
    await overdue(sessionmaker, dt.datetime.now(UTC) - 3 * H)
    got = await line()
    assert got["state"] == "ok" and got["at"] is not None
