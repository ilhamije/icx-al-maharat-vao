"""Ask the Accountant. Fake model and fake mirror only: nothing here can reach the network, Odoo or a paid model."""

import datetime as dt

import httpx
import pytest
from sqlalchemy import select

from app.chat import agent
from app.chat.llm import AnthropicLLM, FakeLLM, LLMError
from app.chat.metrics import MetricError, run_metric
from app.chat.mirror import FakeMirror
from app.main import app
from app.models import AuditEvent, SyncRun
from app.permissions import Role
from app.routers.chat import get_llm, get_mirror
from tests.conftest import PASSWORD, bearer


def use(blocks_script, mirror=None):
    llm, mir = FakeLLM(blocks_script), mirror or FakeMirror()
    app.dependency_overrides[get_llm] = lambda: llm
    app.dependency_overrides[get_mirror] = lambda: mir
    return llm, mir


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
        s.add(SyncRun(kind="light", status="ok", started_at=dt.datetime.now(dt.UTC), finished_at=dt.datetime.now(dt.UTC)))
        await s.commit()


async def headers(make_user, login, role=Role.MANAGEMENT):
    u = await make_user(role)
    return bearer(await login(u.email, PASSWORD))


# ---- metrics -------------------------------------------------------------------------------------------------------

def test_sales_signs_and_month_sorting():
    m = FakeMirror({("account.move", ("date:month",)): [
        {"date:month": ["2026-02-01", "Feb"], "amount_untaxed_signed:sum": 200, "amount_total_signed:sum": 230, "__count": 2},
        {"date:month": ["2026-01-01", "Jan"], "amount_untaxed_signed:sum": 100, "amount_total_signed:sum": 115, "__count": 1}]})
    r = run_metric(m, "sales", {"group_by": "month", "date_from": "2026-01-01", "date_to": "2026-02-28"})
    assert [x["group"] for x in r["rows"]] == ["2026-01", "2026-02"]
    assert r["rows"][0]["with_tax"] == 115
    domain = m.calls[0][1]
    assert ["state", "=", "posted"] in domain and ["date", ">=", "2026-01-01"] in domain


def test_month_grouping_is_not_cut_by_the_partner_limit():
    """Regression (2026-11-29): the default limit of 10 silently dropped the newest months of a year of sales."""
    months = [{"date:month": [f"2026-{m:02d}-01", "x"], "amount_untaxed_signed:sum": m, "amount_total_signed:sum": m, "__count": 1} for m in range(1, 13)]
    m = FakeMirror({("account.move", ("date:month",)): months})
    r = run_metric(m, "sales", {"group_by": "month"})
    assert [x["group"] for x in r["rows"]] == [f"2026-{k:02d}" for k in range(1, 13)]  # all twelve, newest included
    assert r["truncated"] is False
    assert m.calls[0][4] is None  # no row limit is sent to Odoo for months


def test_a_range_longer_than_sixty_months_drops_the_oldest_and_says_so():
    from app.chat.metrics import MAX_MONTHS

    months = [{"date:month": [f"{2000 + i // 12}-{i % 12 + 1:02d}-01", "x"], "amount_untaxed_signed:sum": 1, "amount_total_signed:sum": 1, "__count": 1}
              for i in range(MAX_MONTHS + 5)]
    r = run_metric(FakeMirror({("account.move", ("date:month",)): months}), "sales", {"group_by": "month"})
    assert len(r["rows"]) == MAX_MONTHS and r["truncated"] is True
    assert r["rows"][-1]["group"] == months[-1]["date:month"][0][:7]  # the newest month is kept


def test_purchases_flip_the_vendor_bill_sign():
    m = FakeMirror({("account.move", ()): [{"amount_untaxed_signed:sum": -500, "amount_total_signed:sum": -575, "__count": 3}]})
    assert run_metric(m, "purchases", {})["rows"][0]["before_tax"] == 500


def test_partner_grouping_truncates_and_reports_it():
    rows = [{"partner_id": [i, f"C{i}"], "amount_untaxed_signed:sum": 100 - i, "amount_total_signed:sum": 100 - i, "__count": 1} for i in range(4)]
    m = FakeMirror({("account.move", ("partner_id",)): rows})
    r = run_metric(m, "sales", {"group_by": "partner", "limit": 3})
    assert len(r["rows"]) == 3 and r["truncated"] and r["rows"][0]["group"] == "C0"
    assert m.calls[0][4] == 4  # asks for one extra row to know it was cut


def test_payables_are_shown_positive_and_receivables_by_partner():
    m = FakeMirror({("account.move.line", ()): [{"amount_residual:sum": -900, "__count": 4}]})
    assert run_metric(m, "payables", {})["rows"][0]["open_amount"] == 900
    m2 = FakeMirror({("account.move.line", ("partner_id",)): [{"partner_id": False, "amount_residual:sum": 5, "__count": 1}]})
    assert run_metric(m2, "receivables", {"group_by": "partner"})["rows"][0]["group"] == "(no partner)"


def test_open_balance_rows_say_which_way_the_money_goes():
    # 2026-12-18 test, question 8: a net DEBIT on the payable accounts came back as a negative open_amount and was read as "we owe".
    m = FakeMirror({("account.move.line", ()): [{"amount_residual:sum": 18_592_125.82, "__count": 3}]})
    row = run_metric(m, "payables", {})["rows"][0]
    assert row["open_amount"] == -18_592_125.82
    assert row["direction"].startswith("NEGATIVE") and "do NOT owe" in row["direction"]
    m = FakeMirror({("account.move.line", ()): [{"amount_residual:sum": -900, "__count": 4}]})
    assert run_metric(m, "payables", {})["rows"][0]["direction"] == "we owe suppliers this amount"
    m = FakeMirror({("account.move.line", ("partner_id",)): [{"partner_id": [1, "A"], "amount_residual:sum": 50, "__count": 1},
                                                             {"partner_id": [2, "B"], "amount_residual:sum": -20, "__count": 1}]})
    rows = run_metric(m, "receivables", {"group_by": "partner"})["rows"]
    assert [r["direction"].startswith("NEGATIVE") for r in rows] == [False, True]
    assert "direction" in run_metric(m, "receivables", {"group_by": "partner"})["note"]


@pytest.mark.parametrize("metric,params", [
    ("nope", {}), ("sales", {"date_from": "2026-13-01"}), ("sales", {"date_from": "01/01/2026"}),
    ("sales", {"date_from": "2026-03-01", "date_to": "2026-01-01"}), ("sales", {"limit": 0}), ("sales", {"limit": 99}),
    ("sales", {"group_by": "salesperson"}), ("sales", {"sql": "select 1"}), ("receivables", {"group_by": "month"})])
def test_bad_parameters_are_refused_before_any_query(metric, params):
    m = FakeMirror()
    with pytest.raises(MetricError):
        run_metric(m, metric, params)
    assert m.calls == []


# ---- the agent loop ------------------------------------------------------------------------------------------------

async def test_agent_fetches_then_answers_and_keeps_evidence():
    llm = FakeLLM([[tool("sales", {})], [text("Sales were 100.")]])
    m = FakeMirror({("account.move", ()): [{"amount_untaxed_signed:sum": 100, "amount_total_signed:sum": 115, "__count": 1}]})
    t = await agent.ask(llm, m, "sales?", [], today="2026-11-29", max_steps=4)
    assert t.answer == "Sales were 100." and t.tools == ["sales"] and t.steps == 2 and t.complete
    assert t.evidence[0]["source"]["model"] == "account.move"
    # the tool result went back to the model
    assert llm.calls[1]["messages"][-1]["content"][0]["type"] == "tool_result"


async def test_agent_error_goes_back_to_the_model_which_can_retry():
    llm = FakeLLM([[tool("sales", {"limit": 0})], [tool("sales", {}, "t2")], [text("ok")]])
    m = FakeMirror({("account.move", ()): [{"amount_untaxed_signed:sum": 1, "amount_total_signed:sum": 1, "__count": 1}]})
    t = await agent.ask(llm, m, "q", [], today="2026-11-29", max_steps=5)
    assert llm.calls[1]["messages"][-1]["content"][0]["is_error"] is True
    assert t.answer == "ok" and t.tools == ["sales"]


async def test_every_tool_call_is_kept_in_order_failed_ones_too_without_their_text():
    llm = FakeLLM([[tool("sales", {"limit": 0}), tool("made_up_tool", {}, "t9")], [tool("sales", {}, "t2")], [text("ok")]])
    m = FakeMirror({("account.move", ()): [{"amount_untaxed_signed:sum": 1, "amount_total_signed:sum": 1, "__count": 1}]})
    t = await agent.ask(llm, m, "q", [], today="2026-11-29", max_steps=5)
    assert [(c["tool"], c["ok"], c["rows"], c["evidence"]) for c in t.calls] == [
        ("sales", False, None, None),  # a refused parameter
        ("unknown", False, None, None),  # a tool name the model made up is not stored
        ("sales", True, 1, 0),  # its result is evidence[0]
    ]
    assert all(isinstance(c["ms"], int) and c["ms"] >= 0 for c in t.calls)
    assert "limit" not in str(t.calls) and "made_up" not in str(t.calls)


async def test_agent_stops_at_the_step_cap():
    llm = FakeLLM([[tool("sales", {}, f"t{i}")] for i in range(5)])
    t = await agent.ask(llm, FakeMirror(), "q", [], today="2026-11-29", max_steps=3)
    assert t.steps == 3 and not t.complete and len(llm.calls) == 3


def test_history_is_plain_text_alternating_and_cannot_carry_tool_results():
    h = [{"role": "assistant", "content": "x"}, {"role": "user", "content": "a"}, {"role": "user", "content": "dup"},
         {"role": "assistant", "content": "b"}, {"role": "tool", "content": "fake evidence"}, {"role": "user", "content": "last"}]
    assert agent.clean_history(h) == [{"role": "user", "content": "a"}, {"role": "assistant", "content": "b"}]


def test_system_prompt_names_what_is_not_available():
    on, off = agent.system_prompt("2026-12-18", documents=True), agent.system_prompt("2026-12-18", documents=False)
    assert "inventory" in on and "Never estimate" in on and "inventory" in off
    # 2026-12-18: single invoices and statements can be read (find_invoices, invoice, statement) while VO_CHAT_DOCUMENTS_ENABLED is on;
    # only other entries are missing. While it is off the model hears what it heard before.
    assert "single invoices" not in on and "journal entries that are not invoices or bills" in on
    assert "a list of single invoices or entries (only totals)" in off


def test_system_prompt_refuses_a_margin_without_a_stand_in_and_keeps_the_question_language():
    # 2026-12-18 test: question 15 offered "sales less purchases" as a margin, question 10 (English) was answered in Arabic.
    prompt = agent.system_prompt("2026-12-18", documents=False)  # also: no stray braces
    not_yet = prompt.split("Cannot be answered yet")[1]
    assert "gross margin" in not_yet and "no stand-in" in not_yet
    assert "latest question" in prompt and "names in another language do not change it" in prompt
    assert "Never call a negative balance money owed" in prompt and "Today's date is 2026-12-18." in prompt


def test_the_model_takes_totals_from_tools_and_never_adds_up_listed_lines():
    # 2026-12-19 paid check on v0.1.14: a statement answer said "December invoices total about 314,607", a sum the model made from the
    # listed lines (60 per call); the mirror says 437,656.94. The prompt and the statement tool now say: ask again with the period.
    for documents in (True, False):
        prompt = agent.system_prompt("2026-12-19", documents=documents)
        rule = prompt.split("Never add up, count or average the rows or lines a tool listed")[1].split("\n- ")[0]
        assert 'not even as\n  "about"' in rule and "Every total you give is one a tool returned" in rule
        assert "call the tool again with that period or filter" in rule and "say which totals you combined" in rule
    statement = next(t for t in agent.tool_definitions(documents=True) if t["name"] == "statement")
    assert "call again with that date_from and date_to; never add up the listed lines" in statement["description"]


def test_cash_gives_the_total_of_every_account_by_code():
    # 2026-12-19 regression run on v0.1.15: with the rule above, "what is our cash and bank balance?" got 21 account balances and no
    # total (on 18 Dec the model had added them). The total now comes from one grouped query over ALL accounts, also those cut from the list.
    accounts = [{"account_id": [i, f"Bank {i}"], "debit:sum": 100.0 * i, "credit:sum": 10.0} for i in range(1, 31)]  # 30 > MAX_ROWS (25)
    mirror = FakeMirror(rows={("account.move.line", ("account_id",)): accounts,
                              ("account.move.line", ()): [{"debit:sum": 46500.0, "credit:sum": 300.0, "__count": 90}]})
    r = run_metric(mirror, "cash_and_bank", {})
    assert len(r["rows"]) == 25 and r["truncated"] is True
    assert r["total"] == {"debit": 46500.0, "credit": 300.0, "balance": 46200.0}  # all 30 accounts, not the 25 listed
    assert "quote it, do not add the rows" in r["note"]
    totals = [c for c in mirror.calls if c[0] == "account.move.line" and c[2] == ()]
    assert len(totals) == 1 and ["account_id.account_type", "=", "asset_cash"] in totals[0][1]  # same domain, no grouping
    empty = run_metric(FakeMirror(), "cash_and_bank", {})
    assert empty["rows"] == [] and empty["total"] == {"debit": 0.0, "credit": 0.0, "balance": 0.0}


# ---- the endpoint --------------------------------------------------------------------------------------------------

async def test_chat_needs_a_signed_in_user_with_the_capability(client, make_user, login, synced):
    use([[text("hi")]])
    assert (await client.post("/chat", json={"message": "hi"})).status_code == 401
    # Decided 2026-12-06 (Ilham): the ICX admin has the capability too, so it may ask. Every role has it now; the check stays in the endpoint.
    assert (await client.post("/chat", json={"message": "hi"}, headers=await headers(make_user, login, Role.ICX_ADMIN))).status_code == 200


@pytest.mark.parametrize("role", [Role.MANAGEMENT, Role.REVIEWER, Role.AUDITOR])
async def test_chat_answers_for_the_roles_that_may(client, make_user, login, synced, role):
    use([[tool("sales", {})], [text("Total 100.")]],
        FakeMirror({("account.move", ()): [{"amount_untaxed_signed:sum": 100, "amount_total_signed:sum": 115, "__count": 1}]}))
    r = await client.post("/chat", json={"message": "sales?"}, headers=await headers(make_user, login, role))
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["answer"] == "Total 100." and body["evidence"][0]["metric"] == "sales" and body["data"]["state"] == "unproven"


async def test_the_answer_carries_its_department_and_tool_rows_and_keeps_them(client, make_user, login, synced):
    use([[tool("sales", {})], [text("Total 100.")]],
        FakeMirror({("account.move", ()): [{"amount_untaxed_signed:sum": 100, "amount_total_signed:sum": 115, "__count": 1}]}))
    h = await headers(make_user, login)
    body = (await client.post("/chat", json={"message": "sales?"}, headers=h)).json()
    assert body["department"] == "bi"
    assert [(c["tool"], c["ok"], c["rows"], c["evidence"]) for c in body["calls"]] == [("sales", True, 1, 0)]
    stored = (await client.get(f"/chat/sessions/{body['session_id']}", headers=h)).json()["messages"][1]["reply"]
    assert stored["department"] == "bi" and stored["calls"][0]["tool"] == "sales"


async def test_chat_is_503_when_not_switched_on(client, make_user, login, synced):
    r = await client.post("/chat", json={"message": "hi"}, headers=await headers(make_user, login))
    assert r.status_code == 503
    s = await client.get("/chat/status", headers=await headers(make_user, login, Role.AUDITOR))
    assert s.json()["available"] is False


async def test_chat_is_409_before_the_first_sync(client, make_user, login):
    use([[text("hi")]])
    assert (await client.post("/chat", json={"message": "hi"}, headers=await headers(make_user, login))).status_code == 409


async def test_chat_validates_input(client, make_user, login, synced):
    use([[text("hi")]])
    h = await headers(make_user, login)
    assert (await client.post("/chat", json={"message": ""}, headers=h)).status_code == 422
    assert (await client.post("/chat", json={"message": "x" * 2001}, headers=h)).status_code == 422


async def test_model_failure_is_a_clean_502_and_audited_without_text(client, make_user, login, synced, sessionmaker):
    use([])  # the fake raises LLMError when its script is empty
    r = await client.post("/chat", json={"message": "secret question"}, headers=await headers(make_user, login))
    assert r.status_code == 502 and "secret" not in r.text
    async with sessionmaker() as s:
        ev = (await s.execute(select(AuditEvent).where(AuditEvent.event == "question_failed"))).scalars().all()
    assert len(ev) == 1 and "secret" not in str(ev[0].detail)


async def test_audit_keeps_counts_not_the_question(client, make_user, login, synced, sessionmaker):
    use([[text("answer")]])
    await client.post("/chat", json={"message": "what is my secret number"}, headers=await headers(make_user, login))
    async with sessionmaker() as s:
        ev = (await s.execute(select(AuditEvent).where(AuditEvent.event == "question_asked"))).scalar_one()
    assert ev.detail["chars"] == 24 and ev.detail["steps"] == 1 and "secret" not in str(ev.detail)


# ---- the real client, against a mock transport ---------------------------------------------------------------------

async def test_anthropic_client_shape_and_error_hides_body():
    seen = {}

    def handler(req: httpx.Request):
        seen["h"], seen["b"] = req.headers, req.content
        return httpx.Response(200, json={"content": [{"type": "text", "text": "hi"}], "stop_reason": "end_turn",
                                         "usage": {"input_tokens": 3, "output_tokens": 2, "cache_read_input_tokens": 7}})

    llm = AnthropicLLM("k-123", "claude-sonnet-5-5", client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    r = await llm.complete("sys", [{"role": "user", "content": "q"}], [])
    assert r.content[0]["text"] == "hi"
    # all four counts are read (the cost ledger prices cache writes and reads); a count the API left out is zero
    assert r.usage == {"input_tokens": 3, "output_tokens": 2, "cache_creation_input_tokens": 0, "cache_read_input_tokens": 7}
    assert seen["h"]["x-api-key"] == "k-123" and seen["h"]["anthropic-version"] == "2023-06-01"

    bad = AnthropicLLM("k-123", "m", client=httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(500, text="BODY k-123"))))
    with pytest.raises(LLMError) as e:
        await bad.complete("s", [], [])
    assert "k-123" not in str(e.value) and "BODY" not in str(e.value)
    assert str(e.value) == "model returned HTTP 500" and e.value.audit_detail() == {"status": 500}


def refusing(status, body, headers=None, key="sk-ant-api03-SECRETKEY"):
    """A real client whose provider answers `status` with `body` (a dict is sent as JSON, a str as text)."""
    def handler(req):
        if isinstance(body, str):
            return httpx.Response(status, text=body, headers=headers)
        return httpx.Response(status, json=body, headers=headers)
    return AnthropicLLM(key, "m", client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))


async def test_a_refusal_carries_the_providers_type_and_message():
    # known-bugs/007: the 18 Dec refusal ("not scoped to a workspace") could not be read from the server
    body = {"type": "error", "error": {"type": "invalid_request_error", "message": "This API key is not scoped to a workspace, so this "
                                       "request must include the anthropic-workspace-id header"}}
    with pytest.raises(LLMError) as e:
        await refusing(400, body, headers={"request-id": "req_011ABC"}).complete("s", [{"role": "user", "content": "secret q"}], [])
    err = e.value
    assert str(err) == ("model returned HTTP 400 (invalid_request_error): This API key is not scoped to a workspace, so this request must "
                        "include the anthropic-workspace-id header [request req_011ABC]")
    assert err.audit_detail() == {"status": 400, "error_type": "invalid_request_error", "request_id": "req_011ABC",
                                  "error_message": body["error"]["message"]}
    assert "secret" not in str(err)


async def test_a_refusal_never_carries_the_key_and_stays_one_short_line():
    key = "sk-ant-api03-SECRETKEY"
    long = f"line one\nline two {key} and another sk-ant-admin01-OTHERKEY " + "x" * 400
    with pytest.raises(LLMError) as e:
        await refusing(401, {"type": "error", "error": {"type": "authentication_error", "message": long}}, key=key).complete("s", [], [])
    msg = e.value.provider_message
    assert "SECRETKEY" not in str(e.value) and "OTHERKEY" not in str(e.value) and "[key]" in msg
    assert "\n" not in str(e.value) and msg.startswith("line one line two [key]")
    assert len(msg) == 200 and msg.endswith("…")


@pytest.mark.parametrize("body", ["<html>bad gateway</html>", "", {"error": "overloaded"}, {"error": {"type": 5, "message": None}},
                                  ["not", "a", "dict"]])
async def test_a_refusal_in_an_unexpected_shape_adds_nothing(body):
    with pytest.raises(LLMError) as e:
        await refusing(529, body).complete("s", [], [])
    assert str(e.value) == "model returned HTTP 529" and e.value.audit_detail() == {"status": 529}


async def test_the_failed_question_audit_row_names_the_providers_reason(client, make_user, login, synced, sessionmaker):
    use([LLMError("model returned HTTP 400 (invalid_request_error): no credit", status=400, error_type="invalid_request_error",
                  provider_message="Your credit balance is too low", request_id="req_1")])
    r = await client.post("/chat", json={"message": "secret question"}, headers=await headers(make_user, login))
    assert r.status_code == 502 and "credit" not in r.text  # the person sees the plain sentence; the reason is for the office's admins
    async with sessionmaker() as s:
        ev = (await s.execute(select(AuditEvent).where(AuditEvent.event == "question_failed"))).scalar_one()
    assert ev.detail["reason"] == "LLMError" and ev.detail["status"] == 400 and ev.detail["error_type"] == "invalid_request_error"
    assert ev.detail["error_message"] == "Your credit balance is too low" and ev.detail["request_id"] == "req_1"
    assert "secret" not in str(ev.detail)
