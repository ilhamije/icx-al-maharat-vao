"""The team messenger: who sees what, unread counts, polling by rev, threads, edit and delete, the switch, the retention purge."""

import asyncio
import datetime as dt
import json
import uuid

import pytest
from sqlalchemy import func, select, update

from app.config import get_settings
from app.main import app
from app.messenger_logic import purge_expired
from app.models import AuditEvent, Conversation, ConversationMember, Message, User, utcnow
from app.permissions import ROLE_CAPABILITIES, Capability, Role
from app.routers.messenger import MAX_CHANGES, PAGE, PER_MINUTE
from app.sync import worker
from app.sync.worker import housekeeping
from tests.conftest import PASSWORD, bearer


@pytest.fixture
def sign_in(make_user, login):
    async def _in(role: Role, email: str | None = None, **kw):
        u = await make_user(role, email, **kw)
        return u, bearer(await login(u.email, PASSWORD))
    return _in


@pytest.fixture
async def trio(sign_in):
    """A boss, a reviewer and a staff member, each (user, headers)."""
    return await sign_in(Role.MANAGEMENT), await sign_in(Role.REVIEWER), await sign_in(Role.STAFF)


async def group(client, h, *people, name="Month end", kind="group") -> int:
    r = await client.post("/messenger/conversations", headers=h, json={"kind": kind, "name": name, "member_ids": [str(p.id) for p in people]})
    assert r.status_code == 201, r.text
    return r.json()["id"]


async def say(client, h, cid, body="Hello", **kw) -> dict:
    r = await client.post(f"/messenger/conversations/{cid}/messages", headers=h, json={"body": body, **kw})
    assert r.status_code == 201, r.text
    return r.json()


async def listed(client, h, cid) -> dict | None:
    r = await client.get("/messenger/conversations", headers=h)
    assert r.status_code == 200, r.text
    return next((c for c in r.json()["conversations"] if c["id"] == cid), None)


async def page(client, h, cid, **params) -> dict:
    r = await client.get(f"/messenger/conversations/{cid}/messages", headers=h, params=params)
    assert r.status_code == 200, r.text
    return r.json()


async def badge(client, h) -> int:
    return (await client.get("/messenger/unread", headers=h)).json()["unread"]


def test_every_role_has_the_messenger():
    assert all(Capability.USE_MESSENGER in caps for caps in ROLE_CAPABILITIES.values())
    assert ROLE_CAPABILITIES[Role.STAFF] == {Capability.USE_MESSENGER}


async def test_staff_can_read_nothing_but_the_messenger_and_their_own_account(client, sign_in):
    _, h = await sign_in(Role.STAFF)
    fill = {"finding_id": str(uuid.uuid4()), "session_id": str(uuid.uuid4())}
    opened, checked = set(), 0
    for path, ops in app.openapi()["paths"].items():
        if "get" not in ops or path.startswith("/messenger"):
            continue
        url = path
        for p in [x.split("}")[0] for x in path.split("{")[1:]]:
            url = url.replace("{" + p + "}", fill.get(p, "1"))
        checked += 1
        if (await client.get(url, headers=h)).status_code != 403:
            opened.add(path)
    assert checked > 20
    assert opened == {"/health", "/me", "/sync/freshness"}


async def test_to_an_outsider_a_conversation_does_not_exist(client, trio):
    (boss, bh), (rev, _), (_, sh) = trio
    cid = await group(client, bh, rev)
    m = await say(client, bh, cid, "Salaries")
    base, msg = f"/messenger/conversations/{cid}", f"/messenger/messages/{m['id']}"
    calls = [("GET", base, None), ("GET", base + "/messages", None), ("POST", base + "/messages", {"body": "x"}), ("POST", base + "/read", {"message_id": 1}),
             ("POST", base + "/mute", {"muted": True}), ("POST", base + "/join", None), ("PATCH", base, {"name": "x"}),
             ("POST", base + "/members", {"user_ids": [str(boss.id)]}), ("DELETE", f"{base}/members/{boss.id}", None),
             ("GET", msg + "/thread", None), ("PATCH", msg, {"body": "x"}), ("DELETE", msg, None), ("POST", msg + "/pin", None), ("DELETE", msg + "/pin", None)]
    for method, url, body in calls:
        there = await client.request(method, url, headers=sh, json=body)
        nowhere = await client.request(method, url.replace(f"/{cid}", "/9999", 1) if url.startswith(base) else url.replace(f"/{m['id']}", "/9999"), headers=sh, json=body)
        assert (there.status_code, there.json()) == (404, nowhere.json()), (method, url)
        assert (await client.request(method, url, json=body)).status_code == 401
    everything = (await client.get("/messenger/conversations", headers=sh)).json()
    assert everything["conversations"] == [] and everything["joinable"] == []
    assert await badge(client, sh) == 0


async def test_the_icx_admin_takes_part_but_reads_only_where_it_is_a_member(client, trio, sign_in):
    (_, bh), (rev, rh), _ = trio
    icx, ih = await sign_in(Role.ICX_ADMIN)
    cid = await group(client, bh, rev)
    assert (await client.get(f"/messenger/conversations/{cid}/messages", headers=ih)).status_code == 404
    mine = await group(client, bh, icx)
    await say(client, ih, mine, "Hello from support")
    assert len((await page(client, bh, mine))["messages"]) == 1
    # an open channel: everybody else may join it, the vendor only when management adds it (SOW section 9)
    news = await group(client, bh, rev, name="News", kind="channel")
    await say(client, bh, news, "Company news")
    assert (await client.get("/messenger/conversations", headers=ih)).json()["joinable"] == []
    there = await client.post(f"/messenger/conversations/{news}/join", headers=ih)
    nowhere = await client.post("/messenger/conversations/9999/join", headers=ih)
    assert (there.status_code, there.json()) == (404, nowhere.json())
    assert (await client.get(f"/messenger/conversations/{news}/messages", headers=ih)).status_code == 404
    other, oh = await sign_in(Role.AUDITOR)
    assert [j["id"] for j in (await client.get("/messenger/conversations", headers=oh)).json()["joinable"]] == [news]
    assert (await client.post(f"/messenger/conversations/{news}/join", headers=oh)).status_code == 204
    assert (await client.post(f"/messenger/conversations/{news}/members", headers=bh, json={"user_ids": [str(icx.id)]})).status_code == 204
    assert [m["body"] for m in (await page(client, ih, news))["messages"]] == ["Company news"]


async def test_management_cannot_run_a_group_it_is_not_in(client, trio, sign_in):
    (boss, bh), (rev, _), _ = trio
    _, b2h = await sign_in(Role.MANAGEMENT, "boss2@example.com")
    gid = await group(client, bh, rev)
    for method, url, body in (("PATCH", f"/messenger/conversations/{gid}", {"name": "x"}),
                              ("POST", f"/messenger/conversations/{gid}/members", {"user_ids": [str(boss.id)]}),
                              ("DELETE", f"/messenger/conversations/{gid}/members/{rev.id}", None)):
        there = await client.request(method, url, headers=b2h, json=body)
        nowhere = await client.request(method, url.replace(f"/{gid}", "/9999", 1), headers=b2h, json=body)
        assert (there.status_code, there.json()) == (404, nowhere.json()), (method, url)


async def test_only_management_makes_channels_and_anyone_joins_them(client, trio):
    (_, bh), (_, rh), (_, sh) = trio
    r = await client.post("/messenger/conversations", headers=rh, json={"kind": "channel", "name": "x"})
    assert r.status_code == 403
    cid = await group(client, bh, kind="channel", name="Everyone")
    await say(client, bh, cid, "Before you came")
    assert [c["name"] for c in (await client.get("/messenger/conversations", headers=sh)).json()["joinable"]] == ["Everyone"]
    assert (await client.get(f"/messenger/conversations/{cid}/messages", headers=sh)).status_code == 404  # join first
    for _ in range(2):
        assert (await client.post(f"/messenger/conversations/{cid}/join", headers=sh)).status_code == 204
    c = await listed(client, sh, cid)
    assert c["unread"] == 0 and (await page(client, sh, cid))["messages"][0]["body"] == "Before you came"
    assert (await client.patch(f"/messenger/conversations/{cid}", headers=sh, json={"name": "Mine"})).status_code == 403


async def test_a_direct_chat_is_one_per_pair_and_silent_until_written_in(client, trio):
    (boss, bh), (rev, rh), (_, sh) = trio
    a = (await client.post("/messenger/direct", headers=bh, json={"user_id": str(rev.id)})).json()
    assert a["other"]["id"] == str(rev.id)
    assert await listed(client, rh, a["id"]) is None
    b = (await client.post("/messenger/direct", headers=rh, json={"user_id": str(boss.id)})).json()
    assert b["id"] == a["id"] and b["other"]["id"] == str(boss.id)
    await say(client, bh, a["id"])
    assert (await listed(client, rh, a["id"]))["unread"] == 1
    assert (await client.post("/messenger/direct", headers=bh, json={"user_id": str(boss.id)})).status_code == 422
    assert (await client.post(f"/messenger/conversations/{a['id']}/members", headers=bh, json={"user_ids": [str(rev.id)]})).status_code == 403
    assert (await client.delete(f"/messenger/conversations/{a['id']}/members/{boss.id}", headers=bh)).status_code == 409


async def test_nobody_switched_off_can_be_added_or_written_to(client, trio, make_user):
    (_, bh), _, _ = trio
    gone = await make_user(Role.STAFF, "gone@example.com", is_active=False)
    assert (await client.post("/messenger/direct", headers=bh, json={"user_id": str(gone.id)})).status_code == 422
    r = await client.post("/messenger/conversations", headers=bh, json={"kind": "group", "name": "x", "member_ids": [str(gone.id)]})
    assert r.status_code == 422
    r = await client.get("/messenger/people", headers=bh)
    assert str(gone.id) not in r.text and "@" not in r.text and len(r.json()) == 3


async def test_unread_counts(client, trio):
    (_, bh), (rev, rh), _ = trio
    cid = await group(client, bh, rev)
    first = await say(client, bh, cid, "one")
    second = await say(client, bh, cid, "two", mentions=[str(rev.id)])
    reply = await say(client, bh, cid, "in the thread", parent_id=first["id"])
    assert (await listed(client, bh, cid))["unread"] == 0 and await badge(client, bh) == 0  # my own are never unread
    c = await listed(client, rh, cid)
    assert (c["unread"], c["mentioned"]) == (3, True) and await badge(client, rh) == 3
    await client.delete(f"/messenger/messages/{reply['id']}", headers=bh)
    assert await badge(client, rh) == 2
    await client.post(f"/messenger/conversations/{cid}/mute", headers=rh, json={"muted": True})
    assert await badge(client, rh) == 0 and (await listed(client, rh, cid))["unread"] == 2
    await client.post(f"/messenger/conversations/{cid}/mute", headers=rh, json={"muted": False})
    read = lambda i: client.post(f"/messenger/conversations/{cid}/read", headers=rh, json={"message_id": i})  # noqa: E731
    await read(second["id"])
    await read(first["id"])  # the mark never moves back
    assert await badge(client, rh) == 0 and (await listed(client, rh, cid))["mentioned"] is False
    await read(10**6)  # nor past the newest message
    await say(client, bh, cid, "three")
    assert await badge(client, rh) == 1


async def test_polling_sends_what_changed_and_nothing_else(client, trio):
    (_, bh), (rev, rh), _ = trio
    cid = await group(client, bh, rev)
    a, b = await say(client, bh, cid, "a"), await say(client, bh, cid, "b")
    at = (await page(client, rh, cid))["rev"]
    assert (await page(client, rh, cid, since=at))["messages"] == []

    async def changed() -> list[dict]:
        nonlocal at
        p = await page(client, rh, cid, since=at)
        at = p["rev"]
        return p["messages"]

    await say(client, bh, cid, "c")
    assert [m["body"] for m in await changed()] == ["c"]
    await client.patch(f"/messenger/messages/{a['id']}", headers=bh, json={"body": "a2"})
    assert [(m["body"], m["edited"]) for m in await changed()] == [("a2", True)]
    await client.post(f"/messenger/messages/{b['id']}/pin", headers=rh)
    assert [(m["body"], m["pinned"]) for m in await changed()] == [("b", True)]
    await client.delete(f"/messenger/messages/{b['id']}", headers=bh)
    assert [(m["body"], m["deleted"], m["pinned"]) for m in await changed()] == [("", True, False)]
    r = await say(client, bh, cid, "reply", parent_id=a["id"])
    assert [(m["id"], m["replies"], m["last_reply_id"]) for m in await changed()] == [(a["id"], 1, r["id"]), (r["id"], 0, None)]
    assert await changed() == []


async def test_older_pages_come_in_order_and_a_long_absence_starts_over(client, trio, sessionmaker):
    (boss, bh), _, _ = trio
    cid = await group(client, bh)
    async with sessionmaker() as s:
        n = MAX_CHANGES + 1
        s.add_all([Message(conversation_id=cid, author_id=boss.id, body=str(i), rev=i + 1, created_at=utcnow() - dt.timedelta(hours=1)) for i in range(n)])
        (await s.get(Conversation, cid)).rev = n
        await s.commit()
    newest = await page(client, bh, cid)
    assert [m["body"] for m in newest["messages"]] == [str(i) for i in range(n - PAGE, n)] and newest["more"]
    older = await page(client, bh, cid, before=newest["messages"][0]["id"])
    assert [m["body"] for m in older["messages"]] == [str(i) for i in range(n - 2 * PAGE, n - PAGE)]
    assert (await page(client, bh, cid, before=PAGE + 1))["more"] is False
    p = await page(client, bh, cid, since=0)
    assert p["reset"] and p["messages"] == []


async def test_threads_are_one_level_deep_and_stay_in_their_conversation(client, trio):
    (_, bh), (rev, rh), _ = trio
    cid, other = await group(client, bh, rev), await group(client, bh, rev)
    top = await say(client, bh, cid, "top")
    reply = await say(client, rh, cid, "reply", parent_id=top["id"])
    t = (await client.get(f"/messenger/messages/{top['id']}/thread", headers=bh)).json()
    assert t["parent"]["replies"] == 1 and [m["body"] for m in t["replies"]] == ["reply"]
    assert [m["body"] for m in (await page(client, bh, cid))["messages"]] == ["top"]
    for conversation, parent in ((cid, reply["id"]), (other, top["id"]), (cid, 999)):
        r = await client.post(f"/messenger/conversations/{conversation}/messages", headers=bh, json={"body": "x", "parent_id": parent})
        assert r.status_code == 422


async def test_edit_and_delete_are_for_my_own_and_the_text_is_gone(client, trio, sessionmaker):
    (_, bh), (rev, rh), _ = trio
    cid = await group(client, bh, rev)
    m = await say(client, bh, cid, "secret-one", mentions=[str(rev.id)])
    url = f"/messenger/messages/{m['id']}"
    assert (await client.patch(url, headers=rh, json={"body": "x"})).status_code == 403
    assert (await client.delete(url, headers=rh)).status_code == 403
    assert (await client.patch(url, headers=bh, json={"body": "secret-two"})).json()["mentions"] == []
    for _ in range(2):
        assert (await client.delete(url, headers=bh)).status_code == 204
    assert (await client.patch(url, headers=bh, json={"body": "back"})).status_code == 409
    assert (await client.post(url + "/pin", headers=bh)).status_code == 409
    async with sessionmaker() as s:
        assert (await s.get(Message, m["id"])).body == ""
        trail = (await s.execute(select(AuditEvent.event, AuditEvent.detail))).all()
    assert [e for e, _ in trail].count("message_deleted") == 1
    assert "secret" not in json.dumps([d for _, d in trail])


async def test_mentions_of_people_outside_are_dropped(client, trio):
    (_, bh), (rev, _), (staff, _) = trio
    cid = await group(client, bh, rev)
    m = await say(client, bh, cid, "@both", mentions=[str(rev.id), str(staff.id), str(uuid.uuid4())])
    assert [p["id"] for p in m["mentions"]] == [str(rev.id)]


@pytest.mark.parametrize("body", ["", "   \n ", "x" * 4001])
async def test_empty_and_oversized_messages_are_refused(client, trio, body):
    (_, bh), _, _ = trio
    cid = await group(client, bh)
    assert (await client.post(f"/messenger/conversations/{cid}/messages", headers=bh, json={"body": body})).status_code == 422


async def test_twenty_a_minute_over_all_conversations(client, trio, sessionmaker):
    (_, bh), (rev, rh), _ = trio
    one, two = await group(client, bh, rev), await group(client, bh, rev)
    for i in range(PER_MINUTE):
        await say(client, bh, one if i % 2 else two)
    r = await client.post(f"/messenger/conversations/{one}/messages", headers=bh, json={"body": "x"})
    assert r.status_code == 429 and r.json()["detail"]["code"] == "too_fast"
    await say(client, rh, one)  # somebody else is not held up
    async with sessionmaker() as s:
        await s.execute(update(Message).values(created_at=utcnow() - dt.timedelta(seconds=61)))
        await s.commit()
    await say(client, bh, one)


async def test_members_owners_and_leaving(client, trio, sessionmaker):
    (boss, bh), (rev, rh), (staff, sh) = trio
    cid = await group(client, rh, boss)
    await say(client, rh, cid, "earlier")
    base = f"/messenger/conversations/{cid}"
    assert (await client.post(base + "/members", headers=bh, json={"user_ids": [str(staff.id)]})).status_code == 403  # a group is its owner's
    assert (await client.post(base + "/members", headers=rh, json={"user_ids": [str(staff.id), str(boss.id)]})).status_code == 204
    assert (await listed(client, sh, cid))["unread"] == 0
    d = (await client.get(base, headers=sh)).json()
    assert {m["id"]: m["role"] for m in d["members"]} == {str(rev.id): "owner", str(boss.id): "member", str(staff.id): "member"}
    assert d["may_manage"] is False
    assert (await client.delete(f"{base}/members/{rev.id}", headers=sh)).status_code == 403
    assert (await client.delete(f"{base}/members/{rev.id}", headers=rh)).status_code == 204  # the owner leaves
    assert (await client.get(base, headers=rh)).status_code == 404
    assert (await client.get(base, headers=bh)).json()["may_manage"] is True  # the longest-standing member owns it now
    assert (await client.delete(f"{base}/members/{staff.id}", headers=bh)).status_code == 204
    assert (await client.get(base + "/messages", headers=sh)).status_code == 404
    await client.delete(f"{base}/members/{boss.id}", headers=bh)
    async with sessionmaker() as s:
        assert (await s.get(Conversation, cid)).archived_at is not None


async def test_management_runs_a_channel_it_is_not_in(client, trio, sign_in):
    (boss, bh), (rev, _), _ = trio
    boss2, b2h = await sign_in(Role.MANAGEMENT, "boss2@example.com")
    cid = await group(client, bh, rev, kind="channel")
    assert (await client.patch(f"/messenger/conversations/{cid}", headers=b2h, json={"topic": "News"})).status_code == 204
    assert (await client.get(f"/messenger/conversations/{cid}/messages", headers=b2h)).status_code == 404  # but reads it only as a member


async def test_an_archived_conversation_is_read_only_and_can_be_reopened(client, trio):
    (_, bh), (rev, rh), _ = trio
    cid = await group(client, bh, rev)
    m = await say(client, bh, cid)
    await client.patch(f"/messenger/conversations/{cid}", headers=bh, json={"archived": True})
    assert (await listed(client, rh, cid))["archived"] and await badge(client, rh) == 0
    assert len((await page(client, rh, cid))["messages"]) == 1
    assert (await client.post(f"/messenger/conversations/{cid}/messages", headers=rh, json={"body": "x"})).status_code == 409
    assert (await client.patch(f"/messenger/messages/{m['id']}", headers=bh, json={"body": "x"})).status_code == 409
    await client.patch(f"/messenger/conversations/{cid}", headers=bh, json={"archived": False})
    await say(client, rh, cid)


async def test_the_switch_closes_it_for_everybody_and_loses_nothing(client, trio, sign_in, sessionmaker):
    (_, bh), (rev, rh), _ = trio
    _, ih = await sign_in(Role.ICX_ADMIN)
    cid = await group(client, bh, rev)
    await say(client, bh, cid)
    for h in (bh, rh):
        assert (await client.get("/messenger/switch", headers=h)).status_code == 403
        assert (await client.post("/messenger/switch", headers=h, json={"enabled": False})).status_code == 403
    assert (await client.get("/messenger/switch", headers=ih)).json() == {"enabled": True, "by": None, "at": None}
    for _ in range(2):
        assert (await client.post("/messenger/switch", headers=ih, json={"enabled": False})).json()["by"] == "Test icx_admin"
    for h in (bh, rh, ih):
        for url in ("/messenger/conversations", f"/messenger/conversations/{cid}/messages", "/messenger/people"):
            r = await client.get(url, headers=h)
            assert (r.status_code, r.json()["detail"]) == (503, {"code": "messenger_off"})
        assert (await client.post(f"/messenger/conversations/{cid}/messages", headers=h, json={"body": "x"})).status_code == 503
        assert (await client.get("/messenger/unread", headers=h)).json() == {"enabled": False, "unread": 0}
    await client.post("/messenger/switch", headers=ih, json={"enabled": True})
    assert await badge(client, rh) == 1
    async with sessionmaker() as s:
        events = (await s.execute(select(AuditEvent.event).where(AuditEvent.event.in_(("messenger_on", "messenger_off"))).order_by(AuditEvent.id))).scalars().all()
    assert events == ["messenger_off", "messenger_on"]


async def test_the_purge_takes_the_old_and_keeps_a_thread_with_young_replies(sessionmaker, make_user):
    u = await make_user(Role.STAFF)
    now = utcnow()
    old, young = now - dt.timedelta(days=366), now - dt.timedelta(days=364)
    async with sessionmaker() as s:
        c = Conversation(kind="group", name="g", created_by=u.id)
        s.add(c)
        await s.flush()
        s.add(ConversationMember(conversation_id=c.id, user_id=u.id))

        async def add(body, at, parent=None) -> int:
            m = Message(conversation_id=c.id, author_id=u.id, body=body, created_at=at, rev=1, parent_id=parent)
            s.add(m)
            await s.flush()
            return m.id

        dead = await add("dead thread", old)
        await add("dead reply", old, dead)
        alive = await add("old start", old)
        await add("old reply", old, alive)
        await add("young reply", young, alive)
        await add("young", young)
        await s.commit()
    last = await housekeeping(sessionmaker, get_settings(), None, now=now)
    assert last == now and await housekeeping(sessionmaker, get_settings(), last, now=now + dt.timedelta(hours=23)) == last
    async with sessionmaker() as s:
        left = (await s.execute(select(Message.body, Message.deleted_at.is_not(None)).order_by(Message.id))).all()
        assert [tuple(r) for r in left] == [("", True), ("young reply", False), ("young", False)]
        assert (await s.execute(select(AuditEvent.detail).where(AuditEvent.event == "messages_purged"))).scalars().all() == [{"count": 4, "days": 365}]
        assert await purge_expired(s, now, 365) == 0  # the empty row is not counted again
        assert (await s.execute(select(User))).scalars().all()


async def test_with_the_switch_off_every_messenger_call_is_closed_but_the_switch_and_the_badge(client, trio, sign_in):
    (_, bh), (rev, _), _ = trio
    _, ih = await sign_in(Role.ICX_ADMIN)
    cid = await group(client, bh, rev)
    m = await say(client, bh, cid)
    await client.post("/messenger/switch", headers=ih, json={"enabled": False})
    fill = {"conversation_id": str(cid), "message_id": str(m["id"]), "user_id": str(rev.id)}
    checked = []
    for path, ops in app.openapi()["paths"].items():
        if not path.startswith("/messenger") or path in ("/messenger/switch", "/messenger/unread"):
            continue
        url = path
        for p in [x.split("}")[0] for x in path.split("{")[1:]]:
            url = url.replace("{" + p + "}", fill[p])
        for method in ops:
            r = await client.request(method.upper(), url, headers=bh, json={})
            assert (r.status_code, r.json().get("detail")) == (503, {"code": "messenger_off"}), (method, path)
            checked.append(f"{method} {path}")
    assert len(checked) >= 18, checked  # all of them on 2026-12-17; a new one is checked by itself
    assert (await client.get("/messenger/unread", headers=bh)).status_code == 200


def _setting(days: int):
    return get_settings().model_copy(update={"messenger_retention_days": days})


async def _seed(sessionmaker, user, *rows: dict) -> list[int]:
    async with sessionmaker() as s:
        c = Conversation(kind="group", name="g", created_by=user.id)
        s.add(c)
        await s.flush()
        s.add(ConversationMember(conversation_id=c.id, user_id=user.id))
        ids: list[int] = []
        for r in rows:
            parent = r.pop("parent", None)
            m = Message(conversation_id=c.id, author_id=user.id, rev=1, parent_id=ids[parent] if parent is not None else None, **r)
            s.add(m)
            await s.flush()
            ids.append(m.id)
        await s.commit()
    return ids


async def test_the_purge_follows_the_setting_runs_again_a_day_later_and_leaves_no_pin_or_name(sessionmaker, make_user):
    u = await make_user(Role.STAFF)
    now = utcnow()
    day = dt.timedelta(days=1)
    ids = await _seed(sessionmaker, u,
                      {"body": "pinned, names me", "created_at": now - 31 * day, "mentions": [str(u.id)], "pinned_at": now - 31 * day, "pinned_by": u.id},
                      {"body": "young reply", "created_at": now - day, "parent": 0},
                      {"body": "", "created_at": now - 31 * day, "deleted_at": now - 31 * day},  # deleted by its author long ago
                      {"body": "old", "created_at": now - 31 * day},
                      {"body": "at the edge", "created_at": now - 30 * day + dt.timedelta(minutes=1)},
                      {"body": "young", "created_at": now - day})
    first = await housekeeping(sessionmaker, _setting(30), None, now=now)
    async with sessionmaker() as s:
        rows = {m.id: m for m in (await s.execute(select(Message))).scalars()}
    assert sorted(rows) == [ids[0], ids[1], ids[4], ids[5]]
    kept = rows[ids[0]]
    assert (kept.body, kept.mentions, kept.pinned_at, kept.pinned_by, kept.deleted_at is not None) == ("", None, None, None, True)
    second = await housekeeping(sessionmaker, _setting(30), first, now=now + dt.timedelta(hours=25))
    assert second == now + dt.timedelta(hours=25)
    async with sessionmaker() as s:
        left = sorted((await s.execute(select(Message.id))).scalars())
        purged = (await s.execute(select(AuditEvent.detail).where(AuditEvent.event == "messages_purged").order_by(AuditEvent.id))).scalars().all()
    assert left == [ids[0], ids[1], ids[5]]
    assert purged == [{"count": 2, "days": 30}, {"count": 1, "days": 30}]


async def test_the_worker_loop_runs_the_purge_and_a_broken_or_slow_purge_never_stops_the_sync(sessionmaker, make_user, monkeypatch):
    u = await make_user(Role.STAFF)
    await _seed(sessionmaker, u, {"body": "old", "created_at": utcnow() - dt.timedelta(days=400)})
    settings = _setting(365)
    hb, cfg = worker.Heartbeat(sessionmaker), worker.schedule_from(settings)
    cleaned = await worker.one_pass(settings, sessionmaker, None, None, cfg, hb, None)
    assert cleaned is not None and hb.state == "unconfigured"
    async with sessionmaker() as s:
        assert (await s.execute(select(func.count(Message.id)))).scalar_one() == 0

    async def broken(*_a, **_k):
        raise RuntimeError("database gone")

    async def slow(*_a, **_k):
        await asyncio.sleep(5)

    monkeypatch.setattr(worker, "HOUSEKEEPING_SECONDS", 0.05)
    for bad in (broken, slow):
        monkeypatch.setattr(worker, "housekeeping", bad)
        hb.state = "not looked"
        assert await worker.one_pass(settings, sessionmaker, None, None, cfg, hb, cleaned) == cleaned  # tried again next time
        assert hb.state == "unconfigured"  # the sync clock was still read
