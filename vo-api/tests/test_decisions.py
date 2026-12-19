"""The decision log (SOW S06, "who decided what, when"; 2026-12-19): recorded by those who work missions, read by those who see them, never
edited, withdrawn with a reason; links to a mission and to a message only the person can read; ids only in the audit log."""

import datetime as dt

import pytest
from sqlalchemy import select

from app.documents import local_today
from app.models import AuditEvent, Message
from app.permissions import Role
from tests.conftest import PASSWORD, bearer


@pytest.fixture
def sign_in(make_user, login):
    async def _in(role: Role, email: str | None = None, **kw):
        u = await make_user(role, email, **kw)
        return u, bearer(await login(u.email, PASSWORD))
    return _in


async def record(client, h, **kw) -> dict:
    r = await client.post("/decisions", headers=h, json={"text": "Hold large Grohe quotes until customs release.", **kw})
    assert r.status_code == 201, r.text
    return r.json()


async def test_record_and_read_the_log_newest_first(client, sign_in):
    boss, bh = await sign_in(Role.MANAGEMENT)
    _, aud = await sign_in(Role.AUDITOR)
    old = await record(client, bh, decided_on=(local_today() - dt.timedelta(days=5)).isoformat(), standing=True,
                       text="Cash expense requests need no VAT handling.", context="  Standing rule  ")
    new = await record(client, bh)
    assert new["decided_by"] == {"id": str(boss.id), "name": boss.full_name} and new["decided_on"] == local_today().isoformat()
    assert new["recorded_by"] == boss.full_name and new["withdrawn"] is None and new["mission"] is None and new["message"] is None
    assert old["standing"] is True and old["context"] == "Standing rule"
    log = (await client.get("/decisions", headers=aud)).json()  # the auditor reads it
    assert [d["id"] for d in log["items"]] == [new["id"], old["id"]] and log["today"] == local_today().isoformat()
    assert boss.full_name in [p["name"] for p in log["people"]] and log["truncated"] is False


async def test_who_may_record_and_withdraw(client, sign_in):
    _, bh = await sign_in(Role.MANAGEMENT)
    _, aud = await sign_in(Role.AUDITOR)
    _, staff = await sign_in(Role.STAFF)
    d = await record(client, bh)
    assert (await client.post("/decisions", headers=aud, json={"text": "x"})).status_code == 403
    assert (await client.post(f"/decisions/{d['id']}/withdraw", headers=aud, json={"reason": "x"})).status_code == 403
    assert (await client.get("/decisions", headers=staff)).status_code == 403


async def test_naming_who_decided_and_when(client, sign_in, make_user):
    _, bh = await sign_in(Role.MANAGEMENT)
    owner, _ = await sign_in(Role.MANAGEMENT, "owner@example.com")
    gone = await make_user(Role.REVIEWER, "gone@example.com", is_active=False)
    assert (await record(client, bh, decided_by=str(owner.id)))["decided_by"]["name"] == owner.full_name
    tomorrow = (local_today() + dt.timedelta(days=1)).isoformat()
    assert (await client.post("/decisions", headers=bh, json={"text": "x", "decided_on": tomorrow})).status_code == 422
    assert (await client.post("/decisions", headers=bh, json={"text": "x", "decided_by": str(gone.id)})).status_code == 422
    for bad in ({"text": "  "}, {"text": "x" * 501}, {"text": "x", "context": "y" * 121}):
        assert (await client.post("/decisions", headers=bh, json=bad)).status_code == 422


async def test_withdrawn_once_with_a_reason_and_still_in_the_log(client, sign_in):
    _, bh = await sign_in(Role.MANAGEMENT)
    rev, rh = await sign_in(Role.REVIEWER)
    d = await record(client, bh)
    url = f"/decisions/{d['id']}/withdraw"
    assert (await client.post(url, headers=rh, json={"reason": " "})).status_code == 422
    w = (await client.post(url, headers=rh, json={"reason": "Customs released the container."})).json()
    assert w["withdrawn"]["by"] == rev.full_name and w["withdrawn"]["reason"] == "Customs released the container." and w["text"] == d["text"]
    assert (await client.post(url, headers=rh, json={"reason": "again"})).status_code == 409
    assert (await client.post("/decisions/999999/withdraw", headers=rh, json={"reason": "x"})).status_code == 404
    assert (await client.get("/decisions", headers=bh)).json()["items"][0]["withdrawn"] is not None


async def test_links_to_a_mission_and_only_a_readable_message(client, sign_in):
    _, bh = await sign_in(Role.MANAGEMENT)
    _, other = await sign_in(Role.MANAGEMENT, "outsider@example.com")
    m = (await client.post("/missions", headers=bh, json={"title": "Call Al-Rawabi", "department": "coll"})).json()
    r = await client.post("/messenger/conversations", headers=bh, json={"kind": "group", "name": "Sales", "member_ids": []})
    cid = r.json()["id"]
    msg = (await client.post(f"/messenger/conversations/{cid}/messages", headers=bh, json={"body": "Hold the quotes"})).json()
    d = await record(client, bh, mission_id=m["id"], message_id=msg["id"])
    assert d["mission"] == {"id": m["id"], "title": "Call Al-Rawabi"}
    assert d["message"] == {"id": msg["id"], "conversation_id": cid, "parent_id": None}
    assert [x["id"] for x in (await client.get(f"/decisions?mission_id={m['id']}", headers=bh)).json()["items"]] == [d["id"]]
    assert (await client.get("/decisions?mission_id=999999", headers=bh)).json()["items"] == []
    assert (await client.post("/decisions", headers=other, json={"text": "x", "message_id": msg["id"]})).status_code == 404  # not a member
    assert (await client.post("/decisions", headers=bh, json={"text": "x", "mission_id": 999999})).status_code == 404


async def test_the_decision_stays_when_its_message_is_purged(client, sign_in, sessionmaker):
    _, bh = await sign_in(Role.MANAGEMENT)
    cid = (await client.post("/messenger/conversations", headers=bh, json={"kind": "group", "name": "g", "member_ids": []})).json()["id"]
    msg = (await client.post(f"/messenger/conversations/{cid}/messages", headers=bh, json={"body": "ok"})).json()
    d = await record(client, bh, message_id=msg["id"])
    async with sessionmaker() as s:
        await s.delete(await s.get(Message, msg["id"]))
        await s.commit()
    item = (await client.get("/decisions", headers=bh)).json()["items"][0]
    assert item["id"] == d["id"] and item["message"] is None


async def test_the_audit_log_gets_ids_never_the_text(client, sign_in, sessionmaker):
    _, bh = await sign_in(Role.MANAGEMENT)
    d = await record(client, bh, text="secret-decision")
    await client.post(f"/decisions/{d['id']}/withdraw", headers=bh, json={"reason": "secret-reason"})
    async with sessionmaker() as s:
        rows = (await s.execute(select(AuditEvent.event, AuditEvent.detail).where(AuditEvent.event.like("decision_%")))).all()
    assert sorted((e, dt_) for e, dt_ in [(e, d_ == {"decision": d["id"]}) for e, d_ in rows]) == [("decision_recorded", True), ("decision_withdrawn", True)]
    assert "secret" not in str(rows)
