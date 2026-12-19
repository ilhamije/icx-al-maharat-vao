"""The Invoices screen's API (app/routers/invoices.py) and the chat answer that carries a document. Fake mirror and fake model only: nothing
here reaches Odoo, the network or a paid model."""

import datetime as dt

import pytest

from app import documents as docs
from app.chat.llm import FakeLLM
from app.chat.mirror import FakeMirror, MirrorUnavailable
from app.config import get_settings
from app.main import app
from app.models import SyncRun
from app.permissions import Role
from app.routers.chat import get_llm, get_mirror
from app.routers.dashboards import get_dashboard_mirror, today_local
from tests.conftest import PASSWORD, bearer
from tests.test_documents import TODAY, Books, book_data, books, reads

ROUTES = ["/invoices", "/invoices/10", "/partners?q=noor", "/statements?partner_id=1"]


@pytest.fixture(autouse=True)
def _clean():
    yield
    for dep in (get_dashboard_mirror, today_local, get_llm, get_mirror):
        app.dependency_overrides.pop(dep, None)


def use(mirror):
    app.dependency_overrides[get_dashboard_mirror] = lambda: mirror
    app.dependency_overrides[today_local] = lambda: TODAY
    return mirror


async def headers(make_user, login, role=Role.MANAGEMENT):
    u = await make_user(role)
    return bearer(await login(u.email, PASSWORD))


@pytest.fixture
async def synced(sessionmaker):
    now = dt.datetime.now(dt.UTC)
    async with sessionmaker() as s:
        s.add(SyncRun(kind="light", status="ok", started_at=now, finished_at=now))
        await s.commit()


# ---- who, and when the screen cannot answer ----------------------------------------------------------------------------------------------

async def test_nobody_signed_in_is_401_and_staff_is_403(client, make_user, login, synced):
    use(books())
    h = await headers(make_user, login, Role.STAFF)
    for url in ROUTES:
        assert (await client.get(url)).status_code == 401, url
        assert (await client.get(url, headers=h)).status_code == 403, url


@pytest.mark.parametrize("role", [Role.MANAGEMENT, Role.REVIEWER, Role.AUDITOR, Role.ICX_ADMIN])
async def test_every_role_with_dashboards_reads_all_four(client, make_user, login, synced, role):
    use(books())
    h = await headers(make_user, login, role)
    for url in ROUTES:
        r = await client.get(url, headers=h)
        assert r.status_code == 200, (url, r.text)


async def test_without_the_mirror_503_before_the_first_sync_409_and_a_failing_mirror_502(client, make_user, login, sessionmaker):
    h = await headers(make_user, login)
    app.dependency_overrides[get_dashboard_mirror] = lambda: None  # not configured, whatever a developer's own .env says
    for url in ROUTES:
        assert (await client.get(url, headers=h)).status_code == 503, url  # the mirror is not configured
    use(books())
    for url in ROUTES:
        assert (await client.get(url, headers=h)).status_code == 409, url  # no sync run yet

    class Down(FakeMirror):
        def read(self, *a, **k):
            raise MirrorUnavailable("account.move.search_read: HTTP 500")

    async with sessionmaker() as s:
        now = dt.datetime.now(dt.UTC)
        s.add(SyncRun(kind="light", status="ok", started_at=now, finished_at=now))
        await s.commit()
    use(Down())
    for url in ROUTES:
        r = await client.get(url, headers=h)
        assert r.status_code == 502 and "HTTP 500" not in r.text, url


# ---- the list ----------------------------------------------------------------------------------------------------------------------------

async def test_the_list_with_its_filters_and_paging(client, make_user, login, synced):
    m = use(books())
    h = await headers(make_user, login)
    b = (await client.get("/invoices?q=noor&status=open&limit=2", headers=h)).json()
    assert (b["total"], b["limit"], b["offset"], len(b["rows"])) == (4, 2, 0, 2)
    assert b["rows"][0] == {"id": 18, "number": "INV/2026/00003", "type": "invoice", "partner": "Al Noor Trading, Ahmed", "partner_id": 2,
                            "invoice_date": "2026-12-10", "due_date": "2027-01-09", "days_overdue": None, "total": 60.0, "open_amount": 60.0,
                            "payment_state": "not_paid", "ref": None}
    assert "company currency" in b["note"]
    b = (await client.get("/invoices?kind=supplier&order=largest_total&date_from=2026-10-01&date_to=2026-10-31&offset=1&limit=1", headers=h)).json()
    assert [r["number"] for r in b["rows"]] == ["RBILL/2026/00001"] and b["total"] == 2 and b["offset"] == 1
    _, model, domain, _fields, limit, offset, order = reads(m)[-1]
    assert (model, limit, offset, order) == ("account.move", 1, 1, "amount_total_signed asc, id desc")
    assert ["invoice_date", ">=", "2026-10-01"] in domain


async def test_the_page_size_is_capped_at_one_hundred(client, make_user, login, synced):
    m = use(books())
    h = await headers(make_user, login)
    assert (await client.get("/invoices?limit=100", headers=h)).status_code == 200
    assert reads(m)[-1][4] == 100
    calls = len(m.calls)
    for bad in ("limit=101", "limit=0", "offset=-1"):
        r = await client.get(f"/invoices?{bad}", headers=h)
        assert r.status_code == 400 and ("limit" in r.json()["detail"] or "offset" in r.json()["detail"]), bad
    assert len(m.calls) == calls  # refused before the mirror was asked
    assert (await client.get("/invoices?limit=ten", headers=h)).status_code == 422  # not a number at all: FastAPI's own answer


@pytest.mark.parametrize("query,word", [("kind=vendor", "kind"), ("status=late", "status"), ("order=oldest", "order"),
                                        ("date_from=2026-13-01", "date_from"), ("date_from=2026-03-01&date_to=2026-01-01", "after"),
                                        ("q=" + "x" * 101, "q must be")])
async def test_bad_list_parameters_are_400_with_the_reason(client, make_user, login, synced, query, word):
    use(books())
    r = await client.get(f"/invoices?{query}", headers=await headers(make_user, login))
    assert r.status_code == 400 and word in r.json()["detail"]


# ---- one document ------------------------------------------------------------------------------------------------------------------------

async def test_one_invoice_with_lines_and_payments(client, make_user, login, synced):
    use(books())
    b = (await client.get("/invoices/10", headers=await headers(make_user, login))).json()
    assert b["header"]["number"] == "INV/2026/00001" and b["header"]["days_overdue"] == 17 and b["header"]["narration"] == "<p>Thank you</p>"
    assert (b["header"]["untaxed"], b["header"]["tax"], b["header"]["total"], b["header"]["open_amount"]) == (100, 15, 115, 50)
    assert [ln["type"] for ln in b["lines"]] == ["line_section", "product"] and b["lines"][1]["taxes"] == "15%"
    assert [(p["kind"], p["number"], p["amount"]) for p in b["payments"]] == [("credit_note", "RINV/2026/00001", 15), ("payment", "P/2026/0001", 50)]
    assert b["source"]["model"] == "account.move" and b["note"]


@pytest.mark.parametrize("path", ["/invoices/999", "/invoices/16", "/invoices/17", "/invoices/0"])
async def test_not_there_not_an_invoice_or_not_posted_is_404(client, make_user, login, synced, path):
    use(books())
    assert (await client.get(path, headers=await headers(make_user, login))).status_code == 404


# ---- partners and the statement ----------------------------------------------------------------------------------------------------------

async def test_partners_for_the_picker(client, make_user, login, synced):
    m = use(books())
    h = await headers(make_user, login)
    assert (await client.get("/partners?q=madar&kind=customer", headers=h)).json() == [
        {"id": 3, "name": "Madar", "ref": "C002", "city": "Jeddah"}, {"id": 4, "name": "Madar Group", "ref": "C003", "city": None}]
    assert reads(m)[-1][4] == 20  # at most twenty
    for bad in ("/partners?q=a", "/partners", "/partners?q=noor&kind=both"):
        assert (await client.get(bad, headers=h)).status_code == 400, bad


async def test_the_statement(client, make_user, login, synced):
    m = use(books())
    h = await headers(make_user, login)
    b = (await client.get("/statements?partner_id=1", headers=h)).json()
    assert b["partner"] == {"id": 1, "name": "Al Noor Trading", "ref": "C001"} and (b["date_from"], b["date_to"]) == ("2026-01-01", "2026-12-18")
    assert (b["opening"], b["debit"], b["credit"], b["closing"], b["truncated"]) == (200, 175, 73, 302, False)
    assert [r["balance"] for r in b["rows"]] == [315, 292, 242, 302]
    assert reads(m, "account.move.line")[-1][4] == 501  # at most 500 lines, one more read to know it was cut
    b = (await client.get("/statements?partner_id=5&kind=supplier&date_from=2026-10-01&date_to=2026-10-31", headers=h)).json()
    assert (b["kind"], b["closing"]) == ("supplier", -46)


async def test_a_statement_of_more_than_five_hundred_lines_is_cut_and_says_so(client, make_user, login, synced):
    from tests.test_documents import INV, NOOR, _line

    data = book_data()
    data["account.move.line"] += [_line(7000 + i, INV, "payment_term", "asset_receivable", debit=1, partner_id=NOOR, date="2026-11-02")
                                  for i in range(500)]
    use(Books(data))
    b = (await client.get("/statements?partner_id=1", headers=await headers(make_user, login))).json()
    assert len(b["rows"]) == 500 and b["truncated"] is True and b["closing"] == 802 and "first 500 of 504 lines" in b["note"]


@pytest.mark.parametrize("query,code", [("", 400), ("partner_id=99", 404), ("partner_id=1&kind=both", 400),
                                        ("partner_id=1&date_from=2026-12-31&date_to=2026-01-01", 400), ("partner_id=x", 422)])
async def test_bad_statement_parameters(client, make_user, login, synced, query, code):
    use(books())
    assert (await client.get(f"/statements?{query}", headers=await headers(make_user, login))).status_code == code


# ---- the chat answer carries the document ------------------------------------------------------------------------------------------------

async def test_the_chat_answer_keeps_the_document_keys_for_the_browser(client, make_user, login, synced, monkeypatch):
    """EvidenceOut lets the tools' own keys through (before 2026-12-18 pydantic dropped them from the answer)."""
    monkeypatch.setattr(docs, "local_today", lambda: TODAY)
    monkeypatch.setattr(get_settings(), "chat_documents_enabled", True)
    llm = FakeLLM([[{"type": "tool_use", "id": "t1", "name": "invoice", "input": {"number": "INV/2026/00001"}},
                    {"type": "tool_use", "id": "t2", "name": "statement", "input": {"partner": "Al Noor Trading"}},
                    {"type": "tool_use", "id": "t3", "name": "find_invoices", "input": {"q": "noor"}}],
                   [{"type": "text", "text": "INV/2026/00001 has 50.00 open."}]])
    mirror = books()
    app.dependency_overrides[get_llm] = lambda: llm
    app.dependency_overrides[get_mirror] = lambda: mirror
    h = await headers(make_user, login)
    body = (await client.post("/chat", json={"message": "Is INV/2026/00001 paid?"}, headers=h)).json()
    inv, st, found = body["evidence"]
    assert inv["metric"] == "invoice" and inv["header"]["id"] == 10 and len(inv["payments"]) == 2
    assert st["metric"] == "statement" and st["partner"]["id"] == 1
    assert (st["opening"], st["closing"], st["debit"], st["credit"]) == (200, 302, 175, 73)
    assert (st["date_from"], st["date_to"], st["kind"]) == ("2026-01-01", "2026-12-18", "customer")
    assert found["metric"] == "find_invoices" and found["total"] == 4
    # and the stored conversation has the same
    stored = (await client.get(f"/chat/sessions/{body['session_id']}", headers=h)).json()["messages"][1]["reply"]["evidence"]
    assert stored[0]["header"]["number"] == "INV/2026/00001" and stored[1]["closing"] == 302


async def test_the_chat_follows_the_documents_setting_and_dates_its_prompt_in_riyadh(client, make_user, login, synced, monkeypatch):
    """VO_CHAT_DOCUMENTS_ENABLED off (the default): the route offers no document tool and the status does not list them. On: both do. The
    prompt's date is the office's (documents.local_today), the date the tools count overdue on, not the server's UTC date (2026-12-18, review)."""
    monkeypatch.setattr(docs, "local_today", lambda: dt.date(2026, 12, 19))
    h = await headers(make_user, login)
    for on in (False, True):
        monkeypatch.setattr(get_settings(), "chat_documents_enabled", on)
        llm = FakeLLM([[{"type": "text", "text": "Hello."}]])
        app.dependency_overrides[get_llm] = lambda: llm
        app.dependency_overrides[get_mirror] = lambda: books()
        assert (await client.post("/chat", json={"message": "hi"}, headers=h)).status_code == 200
        offered = {t["name"] for t in llm.calls[0]["tools"]}
        assert ("invoice" in offered) is on and ("find_invoices" in offered) is on and "sales" in offered
        assert "Today's date is 2026-12-19 (Saturday)." in llm.calls[0]["system"]
        titles = (await client.get("/chat/status", headers=h)).json()["metrics"]
        assert any("statement" in t.lower() for t in titles) is on
