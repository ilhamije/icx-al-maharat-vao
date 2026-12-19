"""Chat actions with a confirm step (plans/chat-actions-design.md): the chat proposes a mission or a reminder, and only the asker's Confirm
makes it. Fake model and fake mirror only: nothing here reaches the network, Odoo or a paid model."""

import datetime as dt
import json
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest
from sqlalchemy import func, select
from sqlalchemy import text as sql

from app import control
from app.chat import actions as chat_actions
from app.chat import agent
from app.chat.actions import ActionContext, ActionError, parse_when, resolve_owner
from app.chat.llm import FakeLLM
from app.chat.mirror import FakeMirror
from app.config import Settings, get_settings
from app.main import app
from app.models import AuditEvent, ChatAction, ChatSession, Mission, Reminder, SyncRun, User, as_utc, utcnow
from app.permissions import Role, capabilities_for
from app.routers import chat as chat_router
from app.routers.chat import get_llm, get_mirror, purge_expired, today_text
from app.security import hash_password
from tests.conftest import PASSWORD, bearer

UTC = dt.UTC
TZ = "Asia/Riyadh"
NOW = dt.datetime(2026, 12, 18, 8, 0, tzinfo=UTC)  # 11:00 in Riyadh
LATER = "2030-01-05"  # the endpoint runs on the real clock: a day that stays in the future


def use(script):
    llm = FakeLLM(script)
    app.dependency_overrides[get_llm] = lambda: llm
    app.dependency_overrides[get_mirror] = lambda: FakeMirror()
    return llm


def tool(name, args, id="t1"):
    return {"type": "tool_use", "id": id, "name": name, "input": args}


def text(t):
    return {"type": "text", "text": t}


@pytest.fixture(autouse=True)
def _clean():
    yield
    app.dependency_overrides.pop(get_llm, None)
    app.dependency_overrides.pop(get_mirror, None)


@pytest.fixture
async def synced(sessionmaker):
    async with sessionmaker() as s:
        s.add(SyncRun(kind="light", status="ok", started_at=utcnow(), finished_at=utcnow()))
        await s.commit()


@pytest.fixture
def person(sessionmaker):
    async def _make(role: Role, email: str, name: str, **kw) -> User:
        async with sessionmaker() as s:
            u = User(email=email, full_name=name, password_hash=hash_password(PASSWORD), role=role.value, **kw)
            s.add(u)
            await s.commit()
            return u
    return _make


@pytest.fixture
def sign_in(person, login):
    async def _in(role: Role, email: str = "boss@example.com", name: str = "Mona Boss"):
        u = await person(role, email, name)
        return u, bearer(await login(email, PASSWORD))
    return _in


async def ask(client, h, *uses, answer="It is ready to confirm on the screen.", session_id=None):
    llm = use([list(uses), [text(answer)]])
    body = {"message": "please arrange it"}
    if session_id:
        body["session_id"] = session_id
    r = await client.post("/chat", json=body, headers=h)
    assert r.status_code == 200, r.text
    return llm, r.json()


def mission(id="t1", **kw):
    return tool("propose_mission", {"title": "Call Noor Trading about the overdue invoices", "department": "coll", "due": LATER, **kw}, id)


def reminder(at=f"{LATER}T10:00", t="Check the bank statement", id="t1"):
    return tool("propose_reminder", {"text": t, "at": at}, id)


async def count(sm, model) -> int:
    async with sm() as s:
        return (await s.execute(select(func.count()).select_from(model))).scalar_one()


def ctx_for(s, user: User, now=NOW) -> ActionContext:
    return ActionContext(session=s, user=user, capabilities=capabilities_for(Role(user.role)), tz=TZ, now=now)


# ---- who gets which tool ----------------------------------------------------------------------------------------------------------

def names(tools):
    return [t["name"] for t in tools if t["name"].startswith("propose_")]


def test_the_propose_tools_follow_the_capabilities_not_the_prompt():
    assert names(agent.tool_definitions()) == []  # no capabilities given: the read-only chat
    assert names(agent.tool_definitions(capabilities_for(Role.MANAGEMENT))) == ["propose_mission", "propose_reminder"]
    assert names(agent.tool_definitions(capabilities_for(Role.REVIEWER))) == ["propose_mission", "propose_reminder"]
    assert names(agent.tool_definitions(capabilities_for(Role.ICX_ADMIN))) == ["propose_mission", "propose_reminder"]
    assert names(agent.tool_definitions(capabilities_for(Role.AUDITOR))) == ["propose_reminder"]  # reads missions, may not make them
    assert names(agent.tool_definitions(capabilities_for(Role.STAFF))) == []


def test_the_mission_tool_knows_every_room():
    from typing import get_args

    from app.missions_logic import Department

    enum = chat_actions.TOOLS["propose_mission"]["input_schema"]["properties"]["department"]["enum"]
    assert set(enum) == set(get_args(Department))


async def test_the_model_is_offered_only_what_the_asker_may_use(client, synced, sign_in):
    _, h = await sign_in(Role.AUDITOR)
    llm, _ = await ask(client, h)
    assert names(llm.calls[0]["tools"]) == ["propose_reminder"]


async def test_a_tool_that_was_not_offered_is_refused_like_an_unknown_metric(client, synced, sign_in, sessionmaker):
    _, h = await sign_in(Role.AUDITOR)
    llm, body = await ask(client, h, mission())
    assert body["actions"] == [] and await count(sessionmaker, ChatAction) == 0
    assert [(c["tool"], c["ok"]) for c in body["calls"]] == [("unknown", False)]
    assert llm.calls[1]["messages"][-1]["content"][0]["is_error"] is True


async def test_ask_without_an_action_context_offers_no_propose_tool():
    llm = FakeLLM([[mission()], [text("no")]])
    t = await agent.ask(llm, FakeMirror(), "q", [], today="2026-12-18", max_steps=3)
    assert names(llm.calls[0]["tools"]) == [] and t.actions == [] and t.calls[0]["tool"] == "unknown"


# ---- proposing --------------------------------------------------------------------------------------------------------------------

async def test_a_proposal_is_saved_and_nothing_is_created_before_confirm(client, synced, sign_in, sessionmaker):
    me, h = await sign_in(Role.MANAGEMENT)
    llm, body = await ask(client, h, mission(details="Two invoices are 60 days late", reference="INV/2026/0042"))
    assert body["answer"] == "It is ready to confirm on the screen."
    [card] = body["actions"]
    assert (card["kind"], card["state"], card["result_ref"]) == ("mission", "proposed", None)
    s = card["summary"]
    assert (s["title"], s["department"], s["owner"], s["owner_id"], s["reference"], s["details"], s["proof_needed"]) == (
        "Call Noor Trading about the overdue invoices", "coll", "Mona Boss", str(me.id), "INV/2026/0042", "Two invoices are 60 days late",
        None)  # no owner named: the asker
    assert s["due_at"].startswith(f"{LATER}T14:00:00")  # a date alone: 17:00 in Riyadh
    assert dt.datetime.fromisoformat(card["expires_at"]) - utcnow() > dt.timedelta(days=6, hours=23)
    assert body["evidence"] == [] and [(c["tool"], c["ok"], c["rows"], c["evidence"]) for c in body["calls"]] == [("propose_mission", True, None, None)]
    assert await count(sessionmaker, Mission) == 0  # nothing exists until the confirm
    async with sessionmaker() as db:
        row = (await db.execute(select(ChatAction))).scalar_one()
    assert (row.state, str(row.session_id), row.user_id) == ("proposed", body["session_id"], me.id)
    told = json.loads(llm.calls[1]["messages"][-1]["content"][0]["content"])
    assert told["proposed"] is True and told["action"] == row.id and told["note"] == chat_actions.NOTE
    assert told["summary"]["owner"] == "Mona Boss" and told["summary"]["due"] == f"{LATER} 17:00 (Asia/Riyadh)"  # office time, never UTC
    assert "@" not in json.dumps(told)


async def test_bad_proposals_go_back_to_the_model_and_save_nothing(client, synced, sign_in, sessionmaker):
    _, h = await sign_in(Role.REVIEWER)
    bad = [tool("propose_mission", {"title": "x"}, "a"), tool("propose_mission", {"title": "x", "department": "nowhere"}, "b"),
           mission(id="c", due="2020-01-01"), mission(id="d", due="05/01/2030"), tool("propose_mission", {"title": " ", "department": "coll"}, "e"),
           tool("propose_mission", {"title": "x", "department": "coll", "priority": "high"}, "f"), reminder(at="", id="g"),
           tool("propose_mission", {"title": "x", "department": ["coll"]}, "h"), tool("propose_mission", {"title": 5, "department": "coll"}, "i")]
    llm, body = await ask(client, h, *bad)
    assert body["actions"] == [] and await count(sessionmaker, ChatAction) == 0
    assert all(not c["ok"] and c["tool"].startswith("propose_") for c in body["calls"])
    results = llm.calls[1]["messages"][-1]["content"]
    assert all(r["is_error"] for r in results)
    assert "department" in results[0]["content"] and "already passed" in results[2]["content"] and "priority" in results[5]["content"]


async def test_at_most_three_proposals_per_question(client, synced, sign_in, sessionmaker):
    _, h = await sign_in(Role.MANAGEMENT)
    _, body = await ask(client, h, *[reminder(t=f"Thing {i}", id=f"r{i}") for i in range(4)])
    assert len(body["actions"]) == 3 and [c["ok"] for c in body["calls"]] == [True, True, True, False]
    assert await count(sessionmaker, ChatAction) == 3


async def test_a_failed_question_leaves_no_proposal_behind(client, synced, sign_in, sessionmaker):
    _, h = await sign_in(Role.MANAGEMENT)
    use([[mission()]])  # the model proposes, then fails (the fake raises once its script is empty)
    assert (await client.post("/chat", json={"message": "q"}, headers=h)).status_code == 502
    assert await count(sessionmaker, ChatAction) == 0 and await count(sessionmaker, ChatSession) == 0
    async with sessionmaker() as s:
        assert (await s.execute(select(AuditEvent).where(AuditEvent.event == "chat_action_proposed"))).first() is None


async def test_a_proposal_in_a_stored_conversation_joins_it(client, synced, sign_in, sessionmaker):
    _, h = await sign_in(Role.MANAGEMENT)
    _, first = await ask(client, h, mission())
    sid = first["session_id"]
    _, second = await ask(client, h, reminder(), session_id=sid)
    assert second["session_id"] == sid and len(second["actions"]) == 1
    async with sessionmaker() as s:
        rows = (await s.execute(select(ChatAction).order_by(ChatAction.id))).scalars().all()
    assert [str(a.session_id) for a in rows] == [sid, sid]
    msgs = (await client.get(f"/chat/sessions/{sid}", headers=h)).json()["messages"]
    assert [[c["kind"] for c in m["reply"]["actions"]] for m in msgs if m["role"] == "assistant"] == [["mission"], ["reminder"]]


async def test_a_failed_second_question_keeps_the_first_card_and_saves_no_new_one(client, synced, sign_in, sessionmaker):
    _, h = await sign_in(Role.MANAGEMENT)
    _, first = await ask(client, h, mission())
    sid = first["session_id"]
    use([[reminder()]])  # proposes, then the model fails
    r = await client.post("/chat", json={"message": "and remind me", "session_id": sid}, headers=h)
    assert r.status_code == 502
    async with sessionmaker() as s:
        rows = (await s.execute(select(ChatAction))).scalars().all()
        assert await s.get(ChatSession, rows[0].session_id) is not None
    assert [(a.id, a.kind, str(a.session_id)) for a in rows] == [(first["actions"][0]["id"], "mission", sid)]
    msgs = (await client.get(f"/chat/sessions/{sid}", headers=h)).json()["messages"]
    assert [c["id"] for c in msgs[1]["reply"]["actions"]] == [first["actions"][0]["id"]]


async def test_the_same_proposal_twice_is_one_card(client, synced, sign_in, sessionmaker):
    """The person types "yes, do it" instead of tapping Confirm; the model, which sees only the words of earlier answers, proposes the same
    thing again. No second card is made, so no second mission can be."""
    _, h = await sign_in(Role.MANAGEMENT)
    _, once = await ask(client, h, mission(id="a"), mission(id="b"))  # twice in one question
    assert len(once["actions"]) == 1 and [c["ok"] for c in once["calls"]] == [True, True]
    aid, sid = once["actions"][0]["id"], once["session_id"]
    llm, again = await ask(client, h, mission(), session_id=sid)  # again in the next question of the same conversation
    assert again["actions"] == [] and await count(sessionmaker, ChatAction) == 1
    told = json.loads(llm.calls[1]["messages"][-1]["content"][0]["content"])
    assert (told["proposed"], told["already_on_screen"], told["action"], told["note"]) == (False, True, aid, chat_actions.TWIN_NOTE)
    _, changed = await ask(client, h, mission(due="2030-01-06"), session_id=sid)  # another due date is another proposal
    assert len(changed["actions"]) == 1
    _, elsewhere = await ask(client, h, mission())  # another conversation does not see this one's cards
    assert len(elsewhere["actions"]) == 1
    await client.post(f"/chat/actions/{aid}/dismiss", headers=h)
    _, after = await ask(client, h, mission(), session_id=sid)  # once dismissed, asking again makes a new card
    assert len(after["actions"]) == 1 and await count(sessionmaker, ChatAction) == 4


# ---- the owner ----------------------------------------------------------------------------------------------------------------------

async def test_the_owner_is_found_by_part_of_the_name_or_the_email(sessionmaker, person):
    me = await person(Role.MANAGEMENT, "mona@example.com", "Mona Boss")
    sara = await person(Role.REVIEWER, "s.noor@example.com", "Sara  Noor")
    ali = await person(Role.REVIEWER, "ahmed.ali@example.com", "Ahmed Ali")
    await person(Role.ICX_ADMIN, "ahmed.saleh@example.com", "Ahmed Ali Saleh")
    await person(Role.MANAGEMENT, "hassan@example.com", "Ahmed Hassan")
    await person(Role.AUDITOR, "audit@example.com", "Ahmed Auditor")  # reads missions, cannot own one
    await person(Role.REVIEWER, "gone@example.com", "Ahmed Gone", is_active=False)
    async with sessionmaker() as s:
        assert (await resolve_owner(s, me, None)).id == me.id  # nobody named: the person asking
        assert (await resolve_owner(s, me, "sara")).id == sara.id
        assert (await resolve_owner(s, me, "SARA NOOR")).id == sara.id  # any case, any spacing
        assert (await resolve_owner(s, me, "s.noor")).id == sara.id  # the email's local part
        assert (await resolve_owner(s, me, "ahmed ali")).id == ali.id  # one exact full name wins over "Ahmed Ali Saleh"
        with pytest.raises(ActionError) as several:
            await resolve_owner(s, me, "ahmed")
        with pytest.raises(ActionError) as nobody:
            await resolve_owner(s, me, "zz top")
        with pytest.raises(ActionError):
            await resolve_owner(s, me, "a")
    msg = str(several.value)
    assert "Ahmed Ali" in msg and "Ahmed Hassan" in msg and "Ahmed Ali Saleh" in msg
    assert "Auditor" not in msg and "Gone" not in msg and "@" not in msg  # full names of possible owners only, never an email
    assert "Nobody" in str(nobody.value)


async def test_an_arabic_name_is_found_with_its_usual_spelling_variants(sessionmaker, person):
    me = await person(Role.MANAGEMENT, "mona@example.com", "Mona Boss")
    ahmed = await person(Role.REVIEWER, "a.ali@example.com", "أحمد علي")
    mustafa = await person(Role.REVIEWER, "m.salem@example.com", "مصطفى سالم")
    async with sessionmaker() as s:
        assert (await resolve_owner(s, me, "احمد")).id == ahmed.id  # bare alef for alef with hamza
        assert (await resolve_owner(s, me, "أَحْمَد عَلِي")).id == ahmed.id  # with short vowels
        assert (await resolve_owner(s, me, "مصطفي")).id == mustafa.id  # yeh for alef maqsura
        await person(Role.REVIEWER, "a.hassan@example.com", "إحمد حسن")
        with pytest.raises(ActionError) as several:
            await resolve_owner(s, me, "احمد")
    assert "أحمد علي" in str(several.value) and "إحمد حسن" in str(several.value)


async def test_a_mission_for_somebody_else_names_them_on_the_card(client, synced, sign_in, person):
    await person(Role.REVIEWER, "ahmed@example.com", "Ahmed Ali")
    _, h = await sign_in(Role.MANAGEMENT)
    _, body = await ask(client, h, mission(owner="ahmed"))
    assert body["actions"][0]["summary"]["owner"] == "Ahmed Ali"


# ---- dates and times ------------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("value,kind,utc", [
    ("2026-12-20", "mission", "2026-12-20T14:00:00+00:00"),  # 17:00 Riyadh
    ("2026-12-20", "reminder", "2026-12-20T06:00:00+00:00"),  # 09:00 Riyadh
    ("2026-12-20T10:30", "mission", "2026-12-20T07:30:00+00:00"),
    ("2026-12-20 10:30", "reminder", "2026-12-20T07:30:00+00:00"),
    ("2026-12-18", "mission", "2026-12-18T14:00:00+00:00"),  # today, 17:00: still ahead at 11:00
])
def test_dates_and_times_are_read_in_riyadh_time(value, kind, utc):
    assert parse_when(value, key="due", kind=kind, tz=TZ, now=NOW).isoformat() == utc


@pytest.mark.parametrize("value,kind", [("2026-12-18T10:59", "mission"), ("2026-12-18", "reminder"), ("2026-12-17", "mission"),
                                        ("2026-12-18T11:00", "reminder")])
def test_a_time_already_past_is_refused_and_the_model_is_told_the_time_now(value, kind):
    with pytest.raises(ActionError) as e:
        parse_when(value, key="at", kind=kind, tz=TZ, now=NOW)
    assert "already passed" in str(e.value) and "2026-12-18 11:00" in str(e.value)


@pytest.mark.parametrize("value", ["20/12/2026", "2026-02-30", "2026-12-20T25:00", "2026-12-20T10", "tomorrow", 20261220, None])
def test_a_date_in_another_shape_is_refused(value):
    with pytest.raises(ActionError):
        parse_when(value, key="due", kind="mission", tz=TZ, now=NOW)


def test_arabic_indic_digits_are_read_as_digits():
    latin = parse_when("2026-12-20T10:30", key="due", kind="mission", tz=TZ, now=NOW)
    assert parse_when("٢٠٢٦-١٢-٢٠T١٠:٣٠", key="due", kind="mission", tz=TZ, now=NOW) == latin


def test_today_is_the_office_day_with_its_weekday():
    assert today_text(dt.datetime(2026, 12, 18, 22, 0, tzinfo=UTC), TZ) == "2026-12-19 (Saturday)"  # already Saturday in Riyadh
    assert today_text(NOW, TZ) == "2026-12-18 (Friday)"


async def test_propose_saves_with_its_expiry(sessionmaker, person):
    me = await person(Role.MANAGEMENT, "mona@example.com", "Mona Boss")
    async with sessionmaker() as s:
        ctx = ctx_for(s, me)
        out = await chat_actions.propose(ctx, "propose_reminder", {"text": "Check the bank", "at": "2026-12-19T10:00"})
        await s.commit()
    assert out["summary"] == {"text": "Check the bank", "at": "2026-12-19 10:00 (Asia/Riyadh)", "for": "the person asking only"}
    async with sessionmaker() as s:
        row = await s.get(ChatAction, out["action"])
    assert row.payload == {"text": "Check the bank", "due_at": "2026-12-19T07:00:00+00:00"}
    assert as_utc(row.expires_at) == NOW + dt.timedelta(days=7) and row.session_id is None


# ---- confirm and dismiss -------------------------------------------------------------------------------------------------------------

async def test_confirm_creates_exactly_one_and_a_second_tap_is_409(client, synced, sign_in, sessionmaker):
    me, h = await sign_in(Role.MANAGEMENT)
    _, body = await ask(client, h, mission(details="Two invoices", proof_needed="The promise to pay"))
    aid = body["actions"][0]["id"]
    r = await client.post(f"/chat/actions/{aid}/confirm", headers=h)
    assert r.status_code == 200, r.text
    out = r.json()
    assert (out["state"], out["result_ref"], out["reminder_id"]) == ("confirmed", f"M-{out['mission_id']}", None)
    async with sessionmaker() as s:
        m = (await s.execute(select(Mission))).scalar_one()
        ev = (await s.execute(select(AuditEvent).where(AuditEvent.event == "mission_created"))).scalar_one()
    assert (m.id, m.title, m.department, m.source, m.owner_id, m.created_by, m.status) == (
        out["mission_id"], "Call Noor Trading about the overdue invoices", "coll", "chat", me.id, me.id, "inbox")
    assert (m.detail, m.evidence_needed, m.finding_id) == ("Two invoices", "The promise to pay", None)
    assert as_utc(m.due_at) == dt.datetime(2030, 1, 5, 14, 0, tzinfo=UTC)
    assert ev.detail == {"mission": m.id, "department": "coll", "source": "chat"}  # the same event as POST /missions
    again = await client.post(f"/chat/actions/{aid}/confirm", headers=h)
    assert again.status_code == 409 and again.json()["detail"]["state"] == "confirmed"
    assert (await client.post(f"/chat/actions/{aid}/dismiss", headers=h)).status_code == 409
    assert await count(sessionmaker, Mission) == 1
    board = (await client.get("/missions", headers=h)).json()["items"]
    assert [(x["id"], x["source"]) for x in board] == [(m.id, "chat")]


async def test_the_loaded_conversation_reads_each_cards_state_from_the_table(client, synced, sign_in):
    _, h = await sign_in(Role.MANAGEMENT)
    _, body = await ask(client, h, mission(), reminder(id="t2"))
    first, second = (c["id"] for c in body["actions"])
    stored = (await client.get(f"/chat/sessions/{body['session_id']}", headers=h)).json()["messages"][1]["reply"]["actions"]
    assert [c["state"] for c in stored] == ["proposed", "proposed"]
    made = (await client.post(f"/chat/actions/{first}/confirm", headers=h)).json()
    await client.post(f"/chat/actions/{second}/dismiss", headers=h)
    stored = (await client.get(f"/chat/sessions/{body['session_id']}", headers=h)).json()["messages"][1]["reply"]["actions"]
    assert [(c["id"], c["state"], c["result_ref"]) for c in stored] == [(first, "confirmed", made["result_ref"]), (second, "dismissed", None)]


async def test_nobody_else_may_confirm_or_dismiss_and_an_unknown_id_looks_the_same(client, synced, sign_in, person, login):
    _, h = await sign_in(Role.MANAGEMENT)
    _, body = await ask(client, h, mission())
    aid = body["actions"][0]["id"]
    await person(Role.MANAGEMENT, "other@example.com", "Other Boss")
    other = bearer(await login("other@example.com", PASSWORD))
    for verb in ("confirm", "dismiss"):
        assert (await client.post(f"/chat/actions/{aid}/{verb}", headers=other)).status_code == 404
        assert (await client.post(f"/chat/actions/{aid + 99}/{verb}", headers=h)).status_code == 404
    assert (await client.post(f"/chat/actions/{aid}/confirm", headers=h)).status_code == 200  # the asker still can


async def test_an_expired_proposal_is_410_and_shows_as_expired(client, synced, sign_in, sessionmaker):
    _, h = await sign_in(Role.MANAGEMENT)
    _, body = await ask(client, h, mission(), reminder(id="t2"))
    first, second = (c["id"] for c in body["actions"])
    async with sessionmaker() as s:
        for a in (await s.execute(select(ChatAction))).scalars():
            a.expires_at = utcnow() - dt.timedelta(minutes=1)
        await s.commit()
    url = f"/chat/sessions/{body['session_id']}"
    assert [c["state"] for c in (await client.get(url, headers=h)).json()["messages"][1]["reply"]["actions"]] == ["expired", "expired"]
    r = await client.post(f"/chat/actions/{first}/confirm", headers=h)
    assert r.status_code == 410 and r.json()["detail"]["code"] == "expired"
    assert (await client.post(f"/chat/actions/{second}/dismiss", headers=h)).status_code == 410
    assert (await client.post(f"/chat/actions/{first}/confirm", headers=h)).status_code == 410  # still gone, not "decided"
    async with sessionmaker() as s:
        assert sorted(a.state for a in (await s.execute(select(ChatAction))).scalars()) == ["expired", "expired"]
    assert await count(sessionmaker, Mission) == 0 and await count(sessionmaker, Reminder) == 0


async def test_the_capability_is_checked_again_at_confirm(client, synced, sign_in, sessionmaker):
    me, h = await sign_in(Role.MANAGEMENT)
    _, body = await ask(client, h, mission())
    aid = body["actions"][0]["id"]
    async with sessionmaker() as s:
        (await s.get(User, me.id)).role = Role.AUDITOR.value  # demoted after the proposal: may still chat, may no longer make missions
        await s.commit()
    assert (await client.post(f"/chat/actions/{aid}/confirm", headers=h)).status_code == 403
    assert await count(sessionmaker, Mission) == 0
    async with sessionmaker() as s:
        assert (await s.get(ChatAction, aid)).state == "proposed"


async def test_dismiss_creates_nothing_and_is_final(client, synced, sign_in, sessionmaker):
    _, h = await sign_in(Role.REVIEWER)
    _, body = await ask(client, h, mission())
    aid = body["actions"][0]["id"]
    r = await client.post(f"/chat/actions/{aid}/dismiss", headers=h)
    assert r.status_code == 200 and r.json()["state"] == "dismissed"
    c = await client.post(f"/chat/actions/{aid}/confirm", headers=h)
    assert c.status_code == 409 and c.json()["detail"]["state"] == "dismissed"
    assert await count(sessionmaker, Mission) == 0


async def test_a_reminder_is_the_askers_own(client, synced, sign_in, person, login):
    me, h = await sign_in(Role.AUDITOR)  # may not make missions, may keep reminders
    _, body = await ask(client, h, reminder())
    r = (await client.post(f"/chat/actions/{body['actions'][0]['id']}/confirm", headers=h)).json()
    assert r["state"] == "confirmed" and r["result_ref"] == f"R-{r['reminder_id']}" and r["mission_id"] is None
    mine = (await client.get("/reminders", headers=h)).json()
    assert [(x["id"], x["text"], x["due_at"]) for x in mine] == [(r["reminder_id"], "Check the bank statement", f"{LATER}T07:00:00Z")]
    await person(Role.MANAGEMENT, "other@example.com", "Other Boss")
    assert (await client.get("/reminders", headers=bearer(await login("other@example.com", PASSWORD)))).json() == []


async def test_edits_on_the_card_are_checked_like_post_missions(client, synced, sign_in, person, sessionmaker):
    _, h = await sign_in(Role.MANAGEMENT)
    auditor = await person(Role.AUDITOR, "audit@example.com", "Ali Auditor")
    sara = await person(Role.REVIEWER, "sara@example.com", "Sara Noor")
    _, body = await ask(client, h, mission())
    url = f"/chat/actions/{body['actions'][0]['id']}/confirm"
    for bad in ({"owner_id": str(auditor.id)}, {"department": "nowhere"}, {"title": "   "}, {"due_at": "2030-01-05T10:00:00"},
                {"text": "a reminder field"}, {"title": "x" * 201}):
        r = await client.post(url, headers=h, json=bad)
        assert r.status_code == 422, (bad, r.text)
    assert await count(sessionmaker, Mission) == 0
    r = await client.post(url, headers=h, json={"title": "Visit Noor Trading", "owner_id": str(sara.id), "due_at": None, "reference": "  "})
    assert r.status_code == 200, r.text
    s = r.json()["summary"]
    assert (s["title"], s["owner"], s["owner_id"], s["due_at"], s["reference"], s["department"]) == (
        "Visit Noor Trading", "Sara Noor", str(sara.id), None, None, "coll")
    async with sessionmaker() as db:
        m = (await db.execute(select(Mission))).scalar_one()
    assert (m.title, m.owner_id, m.due_at, m.reference) == ("Visit Noor Trading", sara.id, None, None)


async def test_a_reminder_takes_only_its_own_fields(client, synced, sign_in):
    _, h = await sign_in(Role.MANAGEMENT)
    _, body = await ask(client, h, reminder())
    url = f"/chat/actions/{body['actions'][0]['id']}/confirm"
    assert (await client.post(url, headers=h, json={"title": "x"})).status_code == 422
    assert (await client.post(url, headers=h, json={"text": " "})).status_code == 422
    r = await client.post(url, headers=h, json={"text": "Call the bank", "due_at": "2030-02-01T06:00:00Z"})
    assert r.status_code == 200 and r.json()["summary"] == {"text": "Call the bank", "due_at": "2030-02-01T06:00:00+00:00"}


async def test_confirming_works_while_the_office_is_paused(client, synced, sign_in):
    _, h = await sign_in(Role.MANAGEMENT)
    _, body = await ask(client, h, mission())
    assert (await client.post("/control-tower/pause", json={"paused": True}, headers=h)).status_code == 200
    assert (await client.post("/chat", json={"message": "q"}, headers=h)).status_code == 503  # a paid call is stopped
    assert (await client.post(f"/chat/actions/{body['actions'][0]['id']}/confirm", headers=h)).status_code == 200  # a person's act is not


@pytest.mark.parametrize("verb", ["confirm", "dismiss"])
async def test_two_taps_at_once_decide_the_card_once(client, synced, sign_in, sessionmaker, monkeypatch, verb):
    """The second tap read the card as "proposed", and the first tap's answer was written before the second writes its own. The row lock does
    not exist on SQLite, so this proves the compare-and-set: the second tap makes nothing and is told the state the first one gave."""
    _, h = await sign_in(Role.MANAGEMENT)
    _, body = await ask(client, h, mission())
    aid = body["actions"][0]["id"]
    real = chat_router.own_action

    async def read_then_lose(session, user, action_id):
        a = await real(session, user, action_id)  # seen as "proposed" ...
        conn = await session.connection()  # ... then the other tap wins (written past the ORM, so this request still holds "proposed")
        await conn.execute(sql("UPDATE chat_actions SET state = 'confirmed', result_ref = 'M-99' WHERE id = :i"), {"i": action_id})
        return a

    monkeypatch.setattr(chat_router, "own_action", read_then_lose)
    r = await client.post(f"/chat/actions/{aid}/{verb}", headers=h)
    assert r.status_code == 409, r.text
    assert (r.json()["detail"]["state"], r.json()["detail"]["action"]["result_ref"]) == ("confirmed", "M-99")
    assert await count(sessionmaker, Mission) == 0
    async with sessionmaker() as s:
        assert (await s.execute(select(AuditEvent).where(AuditEvent.event.like("chat_action_%ed"), AuditEvent.event != "chat_action_proposed"))
                ).first() is None


@pytest.mark.parametrize("change", [{"is_active": False}, {"role": Role.AUDITOR.value}])
async def test_an_owner_who_may_no_longer_own_missions_is_refused_at_confirm(client, synced, sign_in, person, sessionmaker, change):
    _, h = await sign_in(Role.MANAGEMENT)
    sara = await person(Role.REVIEWER, "sara@example.com", "Sara Noor")
    _, body = await ask(client, h, mission(owner="sara"))
    aid = body["actions"][0]["id"]
    async with sessionmaker() as s:
        u = await s.get(User, sara.id)
        for k, v in change.items():
            setattr(u, k, v)
        await s.commit()
    r = await client.post(f"/chat/actions/{aid}/confirm", headers=h)
    assert r.status_code == 422 and r.json()["detail"] == "This person cannot own a mission"
    assert await count(sessionmaker, Mission) == 0
    async with sessionmaker() as s:
        assert (await s.get(ChatAction, aid)).state == "proposed"  # refused before anything was decided: it can still be edited


async def test_a_time_already_past_is_refused_on_confirm_too(client, synced, sign_in, sessionmaker):
    _, h = await sign_in(Role.MANAGEMENT)
    _, body = await ask(client, h, mission(), reminder(id="t2"))
    m_id, r_id = (c["id"] for c in body["actions"])
    for aid in (m_id, r_id):  # edited to a time already past
        r = await client.post(f"/chat/actions/{aid}/confirm", headers=h, json={"due_at": "2020-01-01T10:00:00Z"})
        assert r.status_code == 422 and r.json()["detail"]["code"] == "past"
    async with sessionmaker() as s:  # confirmed days after it was proposed, once its own time had passed
        a = await s.get(ChatAction, m_id)
        a.payload = {**a.payload, "due_at": "2020-01-01T14:00:00+00:00"}
        await s.commit()
    assert (await client.post(f"/chat/actions/{m_id}/confirm", headers=h)).status_code == 422
    assert await count(sessionmaker, Mission) == 0 and await count(sessionmaker, Reminder) == 0
    async with sessionmaker() as s:
        assert [a.state for a in (await s.execute(select(ChatAction).order_by(ChatAction.id))).scalars()] == ["proposed", "proposed"]
    r = await client.post(f"/chat/actions/{m_id}/confirm", headers=h, json={"due_at": None})  # no due time at all is fine
    assert r.status_code == 200 and r.json()["summary"]["due_at"] is None


async def test_arabic_words_pass_unchanged_from_the_proposal_to_the_mission(client, synced, sign_in, person, sessionmaker):
    _, h = await sign_in(Role.MANAGEMENT)
    ahmed = await person(Role.REVIEWER, "a.ali@example.com", "أحمد علي")
    title, details = "اتصل بمؤسسة النور بخصوص الفواتير المتأخرة", "فاتورتان متأخرتان ٦٠ يوماً"
    _, body = await ask(client, h, mission(title=title, details=details, owner="احمد"))
    card = body["actions"][0]
    assert (card["summary"]["title"], card["summary"]["details"], card["summary"]["owner"]) == (title, details, "أحمد علي")
    made = (await client.post(f"/chat/actions/{card['id']}/confirm", headers=h)).json()
    async with sessionmaker() as s:
        m = await s.get(Mission, made["mission_id"])
    assert (m.title, m.detail, m.owner_id) == (title, details, ahmed.id)


async def test_the_off_switch_hides_the_tools_and_stops_confirms(client, synced, sign_in, sessionmaker, monkeypatch):
    _, h = await sign_in(Role.MANAGEMENT)
    _, body = await ask(client, h, mission(), reminder(id="t2"))
    first, second = (c["id"] for c in body["actions"])
    monkeypatch.setattr(get_settings(), "chat_actions_enabled", False)  # the cached settings object of this process
    llm, _ = await ask(client, h)
    assert names(llm.calls[0]["tools"]) == []  # the chat still answers, with no propose tool
    r = await client.post(f"/chat/actions/{first}/confirm", headers=h)
    assert r.status_code == 503 and r.json()["detail"]["code"] == "actions_off"
    assert (await client.post(f"/chat/actions/{second}/dismiss", headers=h)).status_code == 200  # dismissing makes nothing: still allowed
    assert await count(sessionmaker, Mission) == 0 and await count(sessionmaker, Reminder) == 0
    off = Settings(database_url="sqlite+aiosqlite://", jwt_secret="x" * 40, chat_enabled=True, anthropic_api_key="k", chat_actions_enabled=False,
                   sync_mirror_url="http://mirror.test", sync_mirror_db="m", sync_mirror_key="k")
    async with sessionmaker() as s:
        rows = {r["action"]: r for r in await control.autonomy(s, off, utcnow())}
    assert rows["chat_actions"]["level"] == "off" and rows["answer_questions"]["level"] == "act"


# ---- privacy and the trail ----------------------------------------------------------------------------------------------------------

async def test_deleting_the_conversation_deletes_its_cards_but_not_what_they_made(client, synced, sign_in, sessionmaker):
    _, h = await sign_in(Role.MANAGEMENT)
    _, body = await ask(client, h, mission(), reminder(id="t2"))
    await client.post(f"/chat/actions/{body['actions'][0]['id']}/confirm", headers=h)
    assert (await client.delete(f"/chat/sessions/{body['session_id']}", headers=h)).status_code == 204
    assert await count(sessionmaker, ChatAction) == 0 and await count(sessionmaker, Mission) == 1


async def test_the_retention_purge_deletes_the_cards_too(sessionmaker, person):
    me = await person(Role.MANAGEMENT, "mona@example.com", "Mona Boss")
    async with sessionmaker() as s:
        old = ChatSession(user_id=me.id, title="old", updated_at=utcnow() - dt.timedelta(days=200))
        s.add(old)
        await s.flush()
        s.add(ChatAction(session_id=old.id, user_id=me.id, kind="reminder", payload={"text": "x", "due_at": None}, expires_at=utcnow()))
        await s.commit()
    async with sessionmaker() as s:
        assert await purge_expired(s, utcnow(), 90) == 1
        await s.commit()
    assert await count(sessionmaker, ChatAction) == 0


async def test_the_audit_log_holds_ids_and_never_the_words(client, synced, sign_in, sessionmaker):
    _, h = await sign_in(Role.MANAGEMENT)
    _, body = await ask(client, h, mission(title="SECRET title", details="SECRET detail", reference="SECRET ref"),
                        reminder(t="SECRET reminder", id="t2"))
    first, second = (c["id"] for c in body["actions"])
    made = (await client.post(f"/chat/actions/{first}/confirm", headers=h, json={"title": "SECRET edited"})).json()
    await client.post(f"/chat/actions/{second}/dismiss", headers=h)
    async with sessionmaker() as s:
        rows = (await s.execute(select(AuditEvent).where(AuditEvent.event.like("chat_action%")).order_by(AuditEvent.id))).scalars().all()
        everything = [e.detail for e in (await s.execute(select(AuditEvent))).scalars()]
    assert [(r.event, r.detail) for r in rows] == [
        ("chat_action_proposed", {"action": first, "kind": "mission"}), ("chat_action_proposed", {"action": second, "kind": "reminder"}),
        ("chat_action_confirmed", {"action": first, "kind": "mission", "mission": made["mission_id"]}),
        ("chat_action_dismissed", {"action": second, "kind": "reminder"})]
    assert "SECRET" not in json.dumps(everything)


# ---- the prompt and the control tower ----------------------------------------------------------------------------------------------

def test_the_prompt_says_the_chat_proposes_and_the_person_confirms():
    assert "You can only read" not in agent.SYSTEM
    rule = agent.SYSTEM.split("You cannot change anything in Odoo")[1].split("\n- ")[0]
    assert "approve money" in rule and "PROPOSE a mission or a reminder" in rule and "only when the person asks" in rule
    assert "never say it is done" in rule and "ready to confirm" in rule
    for documents in (False, True):  # no stray braces, with and without the document tools (merged with the invoices build)
        assert "Today's date is 2026-12-18 (Friday)." in agent.system_prompt("2026-12-18 (Friday)", documents=documents)


async def test_autonomy_has_the_chat_actions_row_with_its_evidence(sessionmaker):
    on = Settings(database_url="sqlite+aiosqlite://", jwt_secret="x" * 40, chat_enabled=True, anthropic_api_key="k",
                  sync_mirror_url="http://mirror.test", sync_mirror_db="m", sync_mirror_key="k")
    async with sessionmaker() as s:
        for event, n in (("chat_action_proposed", 3), ("chat_action_confirmed", 2), ("chat_action_dismissed", 1)):
            s.add_all([AuditEvent(event=event, detail={"action": i, "kind": "mission"}) for i in range(n)])
        s.add(AuditEvent(event="chat_action_confirmed", at=utcnow() - dt.timedelta(days=31)))  # outside the 30 days
        await s.commit()
        rows = {r["action"]: r for r in await control.autonomy(s, on, utcnow())}
    assert rows["chat_actions"]["level"] == "approve_then_act"
    ev = rows["chat_actions"]["evidence"]
    assert (ev["proposed"], ev["confirmed"], ev["dismissed"]) == (3, 2, 1)
    assert rows["write_odoo"]["level"] == "locked" and rows["approve_money"]["level"] == "locked"  # still nothing writes to Odoo or approves money


# ---- the migration ------------------------------------------------------------------------------------------------------------------

def test_migration_0016_goes_up_down_and_up_again(tmp_path):
    """On a throwaway SQLite file, in a separate process (the app's own settings are cached here). It runs in an empty folder, so no
    settings file is read."""
    api = Path(__file__).resolve().parents[1]
    ini = tmp_path / "alembic.ini"
    ini.write_text(f"[alembic]\nscript_location = {api / 'alembic'}\nprepend_sys_path = {api}\n")
    db = tmp_path / "vo.db"
    env = {**os.environ, "VO_DATABASE_URL": f"sqlite+aiosqlite:///{db}"}

    def alembic(*args: str) -> None:
        subprocess.run([sys.executable, "-m", "alembic", "-c", str(ini), *args], cwd=tmp_path, env=env, check=True, capture_output=True)

    def tables() -> set[str]:
        with sqlite3.connect(db) as c:
            return {r[0] for r in c.execute("select name from sqlite_master where type in ('table', 'index')")}

    alembic("upgrade", "head")
    assert {"chat_actions", "ix_chat_actions_user_id_state", "ix_chat_actions_session_id"} <= tables()
    alembic("downgrade", "0015")
    assert not any("chat_actions" in t for t in tables()) and "missions" in tables()
    alembic("upgrade", "head")
    assert "chat_actions" in tables()
