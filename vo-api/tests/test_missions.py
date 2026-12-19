"""The mission engine (SOW §07): the lifecycle, the two rules (evidence, reason), the clock, who may do what, and private reminders."""

import datetime as dt
import json

import pytest
from sqlalchemy import select

from app.missions_logic import clock
from app.models import AuditEvent, Finding, Mission, utcnow
from app.permissions import Role
from tests.conftest import PASSWORD, bearer

H = dt.timedelta(hours=1)
T0 = dt.datetime(2026, 12, 16, 8, tzinfo=dt.UTC)


@pytest.fixture
def sign_in(make_user, login):
    async def _in(role: Role, email: str | None = None, **kw):
        u = await make_user(role, email, **kw)
        return u, bearer(await login(u.email, PASSWORD))
    return _in


async def new(client, h, **kw) -> dict:
    r = await client.post("/missions", headers=h, json={"title": "Call the customer", "department": "coll", **kw})
    assert r.status_code == 201, r.text
    return r.json()


async def move(client, h, m, to, **kw):
    return await client.post(f"/missions/{m['id']}/move", headers=h, json={"from_status": m["status"], "to_status": to, **kw})


@pytest.mark.parametrize("now,expected", [
    (T0 + 4 * H, "ok"), (T0 + 5 * H, "half"), (T0 + 10 * H, "overdue"), (T0 + 19 * H, "overdue"), (T0 + 20 * H, "escalated")])
def test_the_clock_follows_the_scopes_ladder(now, expected):
    assert clock("inbox", T0, T0 + 10 * H, now) == expected


def test_no_clock_without_a_due_date_or_once_closed():
    assert clock("inbox", T0, None, T0 + 99 * H) == "none"
    assert clock("done", T0, T0 + H, T0 + 99 * H) == "none"


def test_a_due_date_already_past_at_the_start_is_overdue_not_escalated():
    assert clock("inbox", T0, T0 - H, T0) == "overdue"


async def test_who_may_see_and_work(client, sign_in):
    _, boss = await sign_in(Role.MANAGEMENT)
    _, aud = await sign_in(Role.AUDITOR)
    _, icx = await sign_in(Role.ICX_ADMIN)
    m = await new(client, boss)
    assert (await client.get("/missions", headers=aud)).json()["items"][0]["id"] == m["id"]
    body = {"title": "x", "department": "coll"}
    assert (await client.post("/missions", headers=aud, json=body)).status_code == 403
    assert (await client.patch(f"/missions/{m['id']}", headers=aud, json={"title": "y"})).status_code == 403
    assert (await move(client, aud, m, "planned")).status_code == 403
    assert (await client.post(f"/missions/{m['id']}/notes", headers=aud, json={"text": "y"})).status_code == 403
    assert (await client.post(f"/missions/{m['id']}/block", headers=aud, json={"reason": "y"})).status_code == 403
    assert (await move(client, icx, await new(client, icx), "planned")).status_code == 200
    for path in ("/missions", "/missions/needs", f"/missions/{m['id']}", "/reminders"):
        assert (await client.get(path, headers=icx)).status_code == 200
        assert (await client.get(path)).status_code == 401


async def test_done_needs_evidence_and_the_trail_keeps_it_after_reopening(client, sign_in):
    _, h = await sign_in(Role.REVIEWER)
    m = await new(client, h, evidence_needed="The posted voucher")
    r = await move(client, h, m, "done", evidence="   ")
    assert r.status_code == 422 and r.json()["detail"]["code"] == "evidence_needed"
    assert (await client.get(f"/missions/{m['id']}", headers=h)).json()["status"] == "inbox"
    m = (await move(client, h, m, "done", evidence="Voucher 12 posted")).json()
    assert (m["status"], m["evidence"]) == ("done", "Voucher 12 posted") and m["closed_at"]
    assert (await client.patch(f"/missions/{m['id']}", headers=h, json={"title": "new"})).status_code == 409
    m = (await move(client, h, m, "in_progress")).json()
    assert m["evidence"] is None and m["closed_at"] is None
    assert [e["kind"] for e in m["events"]] == ["created", "moved", "moved"] and m["events"][1]["text"] == "Voucher 12 posted"


async def test_cancelled_needs_a_reason(client, sign_in):
    _, h = await sign_in(Role.MANAGEMENT)
    m = await new(client, h)
    r = await move(client, h, m, "cancelled")
    assert r.status_code == 422 and r.json()["detail"]["code"] == "reason_needed"
    m = (await move(client, h, m, "cancelled", reason="Paid already")).json()
    assert m["events"][-1]["text"] == "Paid already" and m["events"][-1]["by"] == "Test management"


async def test_a_move_from_a_stale_screen_is_refused(client, sign_in):
    _, h = await sign_in(Role.MANAGEMENT)
    m = await new(client, h)
    assert (await move(client, h, m, "planned")).status_code == 200
    assert (await move(client, h, m, "in_review")).status_code == 409  # still says it is in the inbox
    assert (await client.get(f"/missions/{m['id']}", headers=h)).json()["status"] == "planned"


async def test_blocked_keeps_its_column_and_closing_lifts_it(client, sign_in):
    _, h = await sign_in(Role.MANAGEMENT)
    m = await new(client, h)
    url = f"/missions/{m['id']}/block"
    assert (await client.post(url, headers=h, json={"reason": "  "})).status_code == 422
    b = (await client.post(url, headers=h, json={"reason": "Waiting for customs"})).json()
    assert (b["status"], b["blocked_reason"]) == ("inbox", "Waiting for customs")
    assert (await client.post(url, headers=h, json={"reason": None})).json()["blocked_reason"] is None
    await client.post(url, headers=h, json={"reason": "Again"})
    assert (await move(client, h, m, "done", evidence="ok")).json()["blocked_reason"] is None
    assert (await client.post(url, headers=h, json={"reason": "x"})).status_code == 409


async def test_edit_changes_only_what_is_sent_and_null_empties(client, sign_in):
    u, h = await sign_in(Role.MANAGEMENT)
    due = (utcnow() + 5 * H).isoformat()
    m = await new(client, h, owner_id=str(u.id), due_at=due, detail="Balance question")
    url = f"/missions/{m['id']}"
    e = (await client.patch(url, headers=h, json={"title": "Visit", "due_at": due})).json()
    assert (e["title"], e["detail"], e["owner"]["name"]) == ("Visit", "Balance question", "Test management")
    assert e["events"][-1]["text"] == "title"  # the same due date is no change
    e = (await client.patch(url, headers=h, json={"owner_id": None, "due_at": None})).json()
    assert e["owner"] is None and e["due_at"] is None and e["clock"] == "none"
    assert (await client.patch(url, headers=h, json={"title": None})).status_code == 422
    assert len((await client.patch(url, headers=h, json={"title": "Visit"})).json()["events"]) == len(e["events"])


async def test_only_active_people_who_work_missions_can_own_one(client, sign_in, make_user):
    _, h = await sign_in(Role.MANAGEMENT)
    auditor = await make_user(Role.AUDITOR)
    gone = await make_user(Role.REVIEWER, "gone@example.com", is_active=False)
    for who in (auditor, gone):
        r = await client.post("/missions", headers=h, json={"title": "x", "department": "coll", "owner_id": str(who.id)})
        assert r.status_code == 422
    body = (await client.get("/missions", headers=h)).json()
    assert [p["name"] for p in body["people"]] == ["Test management"] and "@" not in json.dumps(body)


@pytest.mark.parametrize("bad", [
    {"title": "  "}, {"department": "nowhere"}, {"due_at": "2026-12-20T10:00:00"}, {"source": "finding"}, {"source": "voice"}])
async def test_bad_input_is_refused(client, sign_in, bad):
    _, h = await sign_in(Role.MANAGEMENT)
    r = await client.post("/missions", headers=h, json={"title": "x", "department": "coll", **bad})
    assert r.status_code == 422


async def test_a_mission_from_a_finding_takes_its_reference(client, sign_in, sessionmaker):
    _, h = await sign_in(Role.REVIEWER)
    async with sessionmaker() as s:
        f = Finding(rule_code="r", layer=1, score=90, reference="BILL/1", title_en="t", title_ar="t", explanation_en="e", explanation_ar="e")
        s.add(f)
        await s.commit()
    m = await new(client, h, source="finding", finding_id=str(f.id), reference="something else")
    assert (m["reference"], m["finding_id"]) == ("BILL/1", str(f.id))


async def test_the_board_drops_what_was_closed_long_ago(client, sign_in, sessionmaker):
    _, h = await sign_in(Role.MANAGEMENT)
    old, recent, open_ = await new(client, h), await new(client, h), await new(client, h)
    await move(client, h, old, "done", evidence="ok")
    await move(client, h, recent, "done", evidence="ok")
    async with sessionmaker() as s:
        (await s.get(Mission, old["id"])).closed_at = utcnow() - dt.timedelta(days=15)
        await s.commit()
    assert [x["id"] for x in (await client.get("/missions", headers=h)).json()["items"]] == [open_["id"], recent["id"]]
    assert (await client.get(f"/missions/{old['id']}", headers=h)).status_code == 200  # still there, by its number


async def test_needs_you(client, sign_in, sessionmaker):
    boss, hb = await sign_in(Role.MANAGEMENT)
    rev, hr = await sign_in(Role.REVIEWER)
    soon = await new(client, hb, owner_id=str(rev.id), due_at=(utcnow() + 2 * H).isoformat())
    await new(client, hb, owner_id=str(rev.id), due_at=(utcnow() + 72 * H).isoformat())  # plenty of time
    waiting = await new(client, hb, owner_id=str(rev.id))
    await move(client, hb, waiting, "waiting")
    late = await new(client, hb, due_at=(utcnow() + H).isoformat())  # nobody's, and it ran to twice its time
    async with sessionmaker() as s:
        m = await s.get(Mission, late["id"])
        m.created_at, m.due_at = utcnow() - 4 * H, utcnow() - 3 * H
        await s.commit()
    ids = lambda r: {x["id"] for x in r.json()["missions"]}  # noqa: E731
    assert ids(await client.get("/missions/needs", headers=hr)) == {soon["id"], waiting["id"]}
    assert ids(await client.get("/missions/needs", headers=hb)) == {late["id"]}


async def test_reminders_are_private(client, sign_in):
    _, a = await sign_in(Role.MANAGEMENT)
    _, b = await sign_in(Role.AUDITOR)
    past = (await client.post("/reminders", headers=a, json={"text": "Call", "due_at": (utcnow() - H).isoformat()})).json()
    later = (await client.post("/reminders", headers=a, json={"text": "Later", "due_at": (utcnow() + H).isoformat()})).json()
    assert (past["due"], later["due"]) == (True, False)
    assert (await client.get("/reminders", headers=b)).json() == []
    assert (await client.post(f"/reminders/{past['id']}/done", headers=b)).status_code == 404
    assert [r["id"] for r in (await client.get("/missions/needs", headers=a)).json()["reminders"]] == [past["id"]]
    assert (await client.post(f"/reminders/{past['id']}/done", headers=a)).status_code == 204
    assert [r["id"] for r in (await client.get("/reminders", headers=a)).json()] == [later["id"]]
    assert (await client.post("/reminders", headers=a, json={"text": "x", "due_at": past["due_at"], "mission_id": 999})).status_code == 404


async def test_the_audit_log_holds_ids_and_never_the_text(client, sign_in, sessionmaker):
    _, h = await sign_in(Role.MANAGEMENT)
    m = await new(client, h, title="SECRET title", detail="SECRET detail")
    await client.post(f"/missions/{m['id']}/notes", headers=h, json={"text": "SECRET note"})
    await client.post(f"/missions/{m['id']}/block", headers=h, json={"reason": "SECRET reason"})
    await client.patch(f"/missions/{m['id']}", headers=h, json={"title": "SECRET again"})
    await move(client, h, m, "done", evidence="SECRET evidence")
    async with sessionmaker() as s:
        rows = (await s.execute(select(AuditEvent).where(AuditEvent.event.like("mission%")).order_by(AuditEvent.id))).scalars().all()
    assert [r.event for r in rows] == ["mission_created", "mission_blocked", "mission_edited", "mission_moved"]
    assert "SECRET" not in json.dumps([r.detail for r in rows])


# ---- a mission made from a messenger message (SOW S12 "convert a message into a task", R17; migration 0019, 2026-12-19) ----------------

async def _group_with_message(client, h, *people, body="Please call Al-Rawabi before Thursday", parent=None) -> tuple[int, dict]:
    r = await client.post("/messenger/conversations", headers=h, json={"kind": "group", "name": "Collections", "member_ids": [str(p.id) for p in people]})
    assert r.status_code == 201, r.text
    cid = r.json()["id"]
    r = await client.post(f"/messenger/conversations/{cid}/messages", headers=h, json={"body": body, **({"parent_id": parent} if parent else {})})
    assert r.status_code == 201, r.text
    return cid, r.json()


async def test_a_member_makes_a_mission_from_a_message_and_it_links_back(client, sign_in, sessionmaker):
    boss, bh = await sign_in(Role.MANAGEMENT)
    rev, rh = await sign_in(Role.REVIEWER)
    cid, msg = await _group_with_message(client, bh, rev)
    m = await new(client, rh, source="message", message_id=msg["id"], detail="Please call Al-Rawabi before Thursday")
    assert m["source"] == "message"
    assert m["message"] == {"id": msg["id"], "conversation_id": cid, "parent_id": None}
    assert (await client.get("/missions", headers=bh)).json()["items"][0]["source"] == "message"
    async with sessionmaker() as s:
        detail = (await s.execute(select(AuditEvent.detail).where(AuditEvent.event == "mission_created"))).scalar_one()
    assert detail == {"mission": m["id"], "department": "coll", "source": "message", "message": msg["id"]}  # ids only, never the text


async def test_a_reply_in_a_thread_keeps_its_thread(client, sign_in):
    _, bh = await sign_in(Role.MANAGEMENT)
    cid, top = await _group_with_message(client, bh)
    r = await client.post(f"/messenger/conversations/{cid}/messages", headers=bh, json={"body": "Done by Thursday?", "parent_id": top["id"]})
    reply = r.json()
    m = await new(client, bh, source="message", message_id=reply["id"])
    assert m["message"] == {"id": reply["id"], "conversation_id": cid, "parent_id": top["id"]}


async def test_a_message_the_person_cannot_read_does_not_exist(client, sign_in):
    _, bh = await sign_in(Role.MANAGEMENT)
    _, other = await sign_in(Role.MANAGEMENT, "outsider@example.com")  # may make missions, but is not in the group
    _, msg = await _group_with_message(client, bh)
    body = {"title": "x", "department": "coll", "source": "message"}
    assert (await client.post("/missions", headers=other, json={**body, "message_id": msg["id"]})).status_code == 404
    assert (await client.post("/missions", headers=bh, json={**body, "message_id": 999_999})).status_code == 404
    assert (await client.delete(f"/messenger/messages/{msg['id']}", headers=bh)).status_code == 204
    assert (await client.post("/missions", headers=bh, json={**body, "message_id": msg["id"]})).status_code == 404  # deleted: gone


async def test_source_and_message_go_together(client, sign_in):
    _, bh = await sign_in(Role.MANAGEMENT)
    _, msg = await _group_with_message(client, bh)
    body = {"title": "x", "department": "coll"}
    assert (await client.post("/missions", headers=bh, json={**body, "source": "message"})).status_code == 422
    assert (await client.post("/missions", headers=bh, json={**body, "message_id": msg["id"]})).status_code == 422


async def test_staff_in_the_conversation_still_cannot_make_missions(client, sign_in):
    _, bh = await sign_in(Role.MANAGEMENT)
    staff, sh = await sign_in(Role.STAFF)
    _, msg = await _group_with_message(client, bh, staff)
    r = await client.post("/missions", headers=sh, json={"title": "x", "department": "coll", "source": "message", "message_id": msg["id"]})
    assert r.status_code == 403


async def test_the_mission_stays_when_the_purge_deletes_its_message(client, sign_in, sessionmaker):
    _, bh = await sign_in(Role.MANAGEMENT)
    _, msg = await _group_with_message(client, bh)
    m = await new(client, bh, source="message", message_id=msg["id"])
    async with sessionmaker() as s:  # what the retention purge does to an old message (app/messenger_logic.py)
        from app.models import Message
        await s.delete(await s.get(Message, msg["id"]))
        await s.commit()
    r = await client.get(f"/missions/{m['id']}", headers=bh)
    assert r.status_code == 200 and r.json()["message"] is None and r.json()["source"] == "message"
    assert (await client.get("/missions", headers=bh)).status_code == 200
