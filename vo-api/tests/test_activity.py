"""Agent activity: every statement has a record behind it. Pure rules first, then the endpoint."""

import datetime as dt
import uuid

from app.activity_logic import NODES, Signals, attention_list, node_states, proof_event, run_event
from app.models import AppSetting, AuditEvent, Finding, SyncRun, utcnow
from app.permissions import Role
from app.sync.worker import HEARTBEAT_KEY
from tests.conftest import bearer


def sig(**kw):
    base = dict(worker_seen=True, worker_alive=True, worker_state="idle", last_run_status="ok", last_run_recent=True,
                freshness="ok", proof_recent=True, open_review=0, counts={"worker": 3, "review": 0, "audit": 5})
    base.update(kw)
    return Signals(**base)


NOT_BUILT = {"analytics", "orchestrator", "auditor", "fraud_watch", "compliance", "advisor", "bookkeeper", "visualiser"}


def test_the_agents_the_orchestrator_and_the_analytics_database_are_never_lit():
    states = node_states(sig())
    assert {k for k, v in states.items() if v == "not_built"} == NOT_BUILT
    assert [k for k, built in NODES if not built] and {k for k, built in NODES if not built} == NOT_BUILT
    # even when every signal says "busy" and "attention" they stay not built
    busy = node_states(sig(worker_state="running", last_run_status="running", freshness="stale", open_review=9))
    assert {k for k in NOT_BUILT if busy[k] != "not_built"} == set()


def test_a_node_is_ok_only_with_an_event_of_its_own_and_quiet_without():
    assert node_states(sig())["worker"] == "ok"
    assert node_states(sig(counts={"review": 0, "audit": 0}))["worker"] == "quiet"  # alive, did nothing today
    assert node_states(sig(counts={}))["audit"] == "quiet" and node_states(sig(counts={}))["review"] == "quiet"
    assert node_states(sig(last_run_recent=False))["mirror"] == "quiet"  # the last run is old news
    assert node_states(sig(proof_recent=False))["proof"] == "quiet"


def test_attention_states_come_from_real_trouble():
    assert node_states(sig(freshness="stale"))["proof"] == "attention"
    assert node_states(sig(last_run_status="failed"))["source"] == "attention"
    assert node_states(sig(worker_alive=False))["worker"] == "attention"  # silent
    assert node_states(sig(worker_state="disabled"))["worker"] == "attention"
    assert node_states(sig(open_review=2))["review"] == "attention"


def test_a_worker_that_never_reported_or_is_not_configured_is_off_not_healthy():
    assert node_states(sig(worker_seen=False, worker_alive=False, worker_state=None))["worker"] == "off"
    assert node_states(sig(worker_state="unconfigured"))["worker"] == "off"
    none = node_states(sig(last_run_status=None, freshness="no_data", worker_seen=False, worker_alive=False, worker_state=None))
    assert none["source"] == none["mirror"] == none["proof"] == "off"


def test_a_running_sync_lights_the_source_the_worker_and_the_mirror():
    states = node_states(sig(worker_state="running", last_run_status="running"))
    assert states["worker"] == states["source"] == states["mirror"] == "running"


def test_attention_list_orders_the_urgent_things_and_points_at_the_screen_that_handles_them():
    items = attention_list(freshness="stale", open_errors=2, worker_seen=True, worker_alive=False, worker_state="idle",
                           open_review=3, switch_on=False)
    assert [i["key"] for i in items] == ["stale", "sync_errors", "worker_silent", "switch_off", "review_open"]
    assert {i["key"]: i["path"] for i in items}["review_open"] == "/review"
    assert attention_list(freshness="ok", open_errors=0, worker_seen=False, worker_alive=False, worker_state=None,
                          open_review=0, switch_on=True) == []  # a worker that never reported is not "silent"


def test_run_and_proof_events_carry_counts_only():
    run = SyncRun(id=7, kind="full", status="ok", started_at=utcnow(), finished_at=utcnow(),
                  counts={"res.partner": {"created": 1, "updated": 2, "skipped": 9, "errors": 0, "deleted": 1}, "_failure": "x"},
                  proof={"ok": False, "level": "full", "checks": {"trial_balance": {"mismatches": [{"account": "1100 AR"}]}}})
    e = run_event(run)
    assert e["detail"] == {"run_kind": "full", "created": 1, "updated": 2, "deleted": 1, "repaired": 0, "errors": 0}
    p = proof_event(run)
    assert p["result"] == "failed" and p["detail"] == {"level": "full"}  # the mismatches stay on the Sync status screen
    assert proof_event(SyncRun(id=8, kind="light", status="ok", proof={"ok": None, "error": "x"})) is None


# ------------------------------------------------------------------------------------------ the endpoint
async def as_role(client, make_user, login, role):
    u = await make_user(role)
    return bearer(await login(u.email))


async def seed(sm):
    async with sm() as s:
        s.add_all([
            AuditEvent(event="login", email="someone@example.com", ip="10.0.0.9"),
            AuditEvent(event="password_changed", email="someone@example.com"),
            AuditEvent(event="finding_decided", email="reviewer@example.com", detail={"decision": "valid", "ref": "DEMO-1"}),
            AuditEvent(event="sync_requested", email="admin@example.com", detail={"kind": "full"}),
            SyncRun(kind="full", status="ok", started_at=utcnow(), finished_at=utcnow(),
                    counts={"res.partner": {"created": 2, "updated": 0, "skipped": 0, "errors": 0}},
                    proof={"ok": True, "level": "full"}),
            Finding(rule_code="dup_payment", layer=1, score=92, reference="DEMO-PAY-1", title_en="t", title_ar="t",
                    explanation_en="e", explanation_ar="e", source="demo", status="open"),
            AppSetting(key=HEARTBEAT_KEY, value={"at": utcnow().isoformat(), "state": "idle"}),
        ])
        await s.commit()


async def test_every_role_that_reads_the_audit_log_or_its_summary_may_open_it_and_nobody_else(client, make_user, login, sessionmaker):
    for role in Role:
        h = await as_role(client, make_user, login, role)
        # every role but staff (the messenger only) holds one of the two capabilities
        assert (await client.get("/activity", headers=h)).status_code == (403 if role == Role.STAFF else 200)
    assert (await client.get("/activity")).status_code == 401


async def test_the_feed_has_system_events_only_no_sign_ins_and_no_email_addresses(client, make_user, login, sessionmaker):
    await seed(sessionmaker)
    h = await as_role(client, make_user, login, Role.REVIEWER)
    body = (await client.get("/activity", headers=h)).json()
    types = {e["type"] for e in body["events"]}
    assert types >= {"sync_run", "sync_proof", "sync_requested", "finding_decided", "finding_created"}
    assert not types & {"login", "password_changed", "login_failed"}
    text = str(body)
    assert "example.com" not in text and "10.0.0.9" not in text and "@" not in text


async def test_management_gets_the_events_without_detail_and_the_full_roles_get_counts(client, make_user, login, sessionmaker):
    await seed(sessionmaker)
    mgmt = (await client.get("/activity", headers=await as_role(client, make_user, login, Role.MANAGEMENT))).json()
    assert mgmt["detail"] is False and all(e["detail"] is None for e in mgmt["events"])
    full = (await client.get("/activity", headers=await as_role(client, make_user, login, Role.AUDITOR))).json()
    run = next(e for e in full["events"] if e["type"] == "sync_run")
    assert full["detail"] is True and run["detail"]["created"] == 2
    demo = next(e for e in full["events"] if e["type"] == "finding_created")
    assert demo["detail"]["demo"] is True  # demo data is labelled, as everywhere else in the app


async def test_the_nodes_say_only_what_happened(client, make_user, login, sessionmaker):
    h = await as_role(client, make_user, login, Role.REVIEWER)
    empty = {n["key"]: n for n in (await client.get("/activity", headers=h)).json()["nodes"]}
    assert empty["worker"]["state"] == "off" and empty["source"]["state"] == "off" and empty["proof"]["state"] == "off"
    assert empty["analyst"]["state"] == "off" and empty["analyst"]["count"] == 0  # the chat exists but is not switched on here
    await seed(sessionmaker)
    full = (await client.get("/activity", headers=h)).json()
    nodes = {n["key"]: n for n in full["nodes"]}
    assert nodes["worker"]["state"] == "ok" and nodes["worker"]["count"] >= 1 and nodes["proof"]["state"] == "ok"
    assert nodes["review"]["state"] == "attention"  # one open high finding is waiting for a person
    assert nodes["orchestrator"]["state"] == "not_built"
    assert {a["key"] for a in full["attention"]} == {"review_open"}
    assert [n["key"] for n in full["nodes"]] == [k for k, _ in NODES]


async def test_a_stale_mirror_and_a_silent_worker_show_up_as_attention(client, make_user, login, sessionmaker):
    h = await as_role(client, make_user, login, Role.ICX_ADMIN)
    async with sessionmaker() as s:
        s.add_all([
            SyncRun(kind="full", status="ok", started_at=utcnow(), finished_at=utcnow(),
                    proof={"ok": False, "level": "full", "checks": {}}),
            AppSetting(key=HEARTBEAT_KEY, value={"at": (utcnow() - dt.timedelta(minutes=10)).isoformat(), "state": "idle"}),
        ])
        await s.commit()
    body = (await client.get("/activity", headers=h)).json()
    nodes = {n["key"]: n["state"] for n in body["nodes"]}
    assert nodes["proof"] == "attention" and nodes["worker"] == "attention"
    assert [a["key"] for a in body["attention"]][:2] == ["stale", "worker_silent"]


async def test_running_is_true_only_while_a_run_is_in_progress(client, make_user, login, sessionmaker):
    h = await as_role(client, make_user, login, Role.REVIEWER)
    assert (await client.get("/activity", headers=h)).json()["running"] is False
    async with sessionmaker() as s:
        s.add(SyncRun(kind="light", status="running", started_at=utcnow()))
        await s.commit()
    body = (await client.get("/activity", headers=h)).json()
    assert body["running"] is True and {n["key"]: n["state"] for n in body["nodes"]}["mirror"] == "running"


# ---- the chat agent on the map (2026-11-29) --------------------------------------------------------------------------

def test_the_analyst_is_built_but_only_lit_by_its_own_events():
    assert dict(NODES)["analyst"] is True
    assert node_states(sig())["analyst"] == "off"  # chat not ready: not running
    assert node_states(sig(chat_ready=True))["analyst"] == "quiet"  # ready, nothing in 24 h
    assert node_states(sig(chat_ready=True, counts={"analyst": 2}))["analyst"] == "ok"
    assert node_states(sig(chat_ready=True, counts={"analyst": 2}, last_question_failed=True))["analyst"] == "attention"
    # other agents stay dark whatever the analyst does
    assert node_states(sig(chat_ready=True, counts={"analyst": 9}))["auditor"] == "not_built"


def test_question_events_have_a_process_a_piece_and_a_real_result():
    from app.activity_logic import EVENT_NODE, audit_result, process_of

    assert EVENT_NODE["question_asked"] == EVENT_NODE["question_failed"] == "analyst"
    assert process_of("question_asked") == process_of("question_failed") == "answer_question"
    assert process_of("sync_run") == "sync" and process_of("finding_decided") == "review"
    assert process_of("something_new") is None  # an unknown event gets no invented process
    assert audit_result("question_failed", {}) == "failed"
    assert audit_result("question_asked", {"complete": True}) == "ok"
    assert audit_result("question_asked", {"complete": False}) == "partial"  # stopped by the step cap: not a success
    assert audit_result("question_asked", None) == "partial"
    assert audit_result("finding_decided", {}) == "info"


async def test_question_events_reach_the_feed_with_process_and_steps(client, make_user, login, sessionmaker, monkeypatch):
    from app.config import get_settings

    monkeypatch.setattr(type(get_settings()), "chat_ready", property(lambda self: True))
    async with sessionmaker() as s:
        s.add(AuditEvent(event="question_asked", email="x@example.com",
                         detail={"chars": 20, "steps": 2, "tools": ["sales", "receivables"], "complete": True}))
        s.add(AuditEvent(event="question_failed", email="x@example.com", detail={"reason": "LLMError"}))
        await s.commit()
    full = (await client.get("/activity", headers=await as_role(client, make_user, login, Role.AUDITOR))).json()
    asked = next(e for e in full["events"] if e["type"] == "question_asked")
    assert asked["node"] == "analyst" and asked["process"] == "answer_question" and asked["result"] == "ok"
    assert asked["detail"]["tools"] == ["sales", "receivables"]
    assert next(e for e in full["events"] if e["type"] == "question_failed")["result"] == "failed"
    nodes = {n["key"]: n for n in full["nodes"]}
    assert nodes["analyst"]["state"] == "attention" and nodes["analyst"]["count"] == 2  # the newest question failed
    # management sees the event but not its detail (no tool names, no counts)
    mgmt = (await client.get("/activity", headers=await as_role(client, make_user, login, Role.MANAGEMENT))).json()
    assert next(e for e in mgmt["events"] if e["type"] == "question_asked")["detail"] is None


async def test_the_demo_flag_is_off_by_default_and_on_only_when_the_instance_is_a_demo(client, make_user, login, monkeypatch):
    from app.config import get_settings

    h = await as_role(client, make_user, login, Role.MANAGEMENT)
    assert (await client.get("/activity", headers=h)).json()["demo"] is False
    monkeypatch.setattr(get_settings(), "demo_mode", True)  # the cached settings object of this process
    assert (await client.get("/activity", headers=h)).json()["demo"] is True


async def test_the_audit_log_node_has_a_last_event_when_it_has_events(client, make_user, login, sessionmaker):
    """Regression (2026-11-30): the audit node was 'active, 4 events in 24 h' with 'last event: none'."""
    h = await as_role(client, make_user, login, Role.AUDITOR)  # signing in itself writes audit events
    nodes = {n["key"]: n for n in (await client.get("/activity", headers=h)).json()["nodes"]}
    assert nodes["audit"]["count"] > 0 and nodes["audit"]["last_at"] is not None
    # a piece with no event of its own still has no last event: nothing is invented
    assert nodes["analyst"]["last_at"] is None
