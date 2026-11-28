import pytest

from app.demo_data import build_demo
from app.findings_logic import severity_of
from app.models import AuditEvent, Finding, Proposal
from app.permissions import Role
from sqlalchemy import select
from tests.conftest import bearer


def test_severity_thresholds_from_the_plan():
    assert [severity_of(s) for s in (100, 75, 74, 40, 39, 0)] == [
        "high", "high", "medium", "medium", "low", "low",
    ]


@pytest.fixture
async def seeded(sessionmaker):
    findings, proposals = build_demo()
    async with sessionmaker() as s:
        s.add_all(findings)
        await s.flush()
        s.add_all(proposals)
        await s.commit()
    return findings, proposals


async def as_role(role, make_user, login):
    await make_user(role)
    return bearer(await login(f"{role.value}@example.com"))


async def test_alerts_list_sorted_with_counts_and_filter(client, make_user, login, seeded):
    h = await as_role(Role.MANAGEMENT, make_user, login)
    body = (await client.get("/findings", headers=h)).json()
    scores = [i["score"] for i in body["items"]]
    assert scores == sorted(scores, reverse=True)
    assert body["total"] == 7
    assert body["open_counts"] == {"high": 2, "medium": 3, "low": 2}
    assert all(i["source"] == "demo" for i in body["items"])
    only_high = (await client.get("/findings?severity=high", headers=h)).json()
    assert {i["severity"] for i in only_high["items"]} == {"high"}
    assert only_high["total"] == 2
    # the counts ignore the filter, so the chips keep their numbers
    assert only_high["open_counts"] == body["open_counts"]


@pytest.mark.parametrize("role", [Role.MANAGEMENT, Role.REVIEWER, Role.AUDITOR])
async def test_viewers_can_open_a_finding(client, make_user, login, seeded, role):
    h = await as_role(role, make_user, login)
    fid = (await client.get("/findings", headers=h)).json()["items"][0]["id"]
    r = await client.get(f"/findings/{fid}", headers=h)
    assert r.status_code == 200
    assert r.json()["explanation_en"] and r.json()["evidence"]


async def test_icx_admin_sees_no_findings(client, make_user, login, seeded):
    h = await as_role(Role.ICX_ADMIN, make_user, login)
    assert (await client.get("/findings", headers=h)).status_code == 403


async def test_findings_need_a_token(client, seeded):
    assert (await client.get("/findings")).status_code == 401
    assert (await client.get("/review/findings")).status_code == 401


async def test_ack_is_per_person_idempotent_and_audited(client, make_user, login, sessionmaker, seeded):
    h1 = await as_role(Role.MANAGEMENT, make_user, login)
    h2 = await as_role(Role.AUDITOR, make_user, login)
    fid = (await client.get("/findings", headers=h1)).json()["items"][0]["id"]
    for _ in range(2):  # the second call must not fail
        r = await client.post(f"/findings/{fid}/ack", headers=h1)
        assert r.status_code == 200
    assert r.json()["ack_count"] == 1 and r.json()["acked_by_me"] is True
    r2 = await client.get(f"/findings/{fid}", headers=h2)
    assert r2.json()["ack_count"] == 1 and r2.json()["acked_by_me"] is False
    await client.post(f"/findings/{fid}/ack", headers=h2)
    assert (await client.get(f"/findings/{fid}", headers=h2)).json()["ack_count"] == 2
    async with sessionmaker() as s:
        events = (await s.execute(select(AuditEvent).where(AuditEvent.event == "finding_acknowledged"))).scalars().all()
    assert len(events) == 2  # the repeated ack by the same person is not logged twice
    assert (await client.post("/findings/00000000-0000-0000-0000-000000000000/ack", headers=h1)).status_code == 404


async def test_review_queue_is_medium_and_high_open_only_and_reviewer_only(client, make_user, login, seeded):
    hr = await as_role(Role.REVIEWER, make_user, login)
    body = (await client.get("/review/findings", headers=hr)).json()
    assert body["total"] == 5  # 2 high + 3 medium, no low
    assert min(i["score"] for i in body["items"]) >= 40
    for role in (Role.MANAGEMENT, Role.AUDITOR, Role.ICX_ADMIN):
        h = await as_role(role, make_user, login)
        assert (await client.get("/review/findings", headers=h)).status_code == 403


async def test_decision_resolves_and_leaves_the_queue(client, make_user, login, sessionmaker, seeded):
    hr = await as_role(Role.REVIEWER, make_user, login)
    fid = (await client.get("/review/findings", headers=hr)).json()["items"][0]["id"]
    r = await client.post(f"/review/findings/{fid}/decision", headers=hr, json={"decision": "error", "comment": "wrong account"})
    assert r.status_code == 200
    d = r.json()
    assert d["status"] == "resolved" and d["decision"] == "error"
    assert d["decision_comment"] == "wrong account" and d["decided_by_name"] == "Test reviewer"
    assert (await client.get("/review/findings", headers=hr)).json()["total"] == 4
    # deciding twice is refused, the first decision stays
    again = await client.post(f"/review/findings/{fid}/decision", headers=hr, json={"decision": "valid"})
    assert again.status_code == 409
    assert (await client.get(f"/findings/{fid}", headers=hr)).json()["decision"] == "error"
    async with sessionmaker() as s:
        assert (await s.execute(select(AuditEvent).where(AuditEvent.event == "finding_decided"))).scalars().one().detail["decision"] == "error"


async def test_only_reviewer_decides(client, make_user, login, seeded):
    h = await as_role(Role.MANAGEMENT, make_user, login)
    fid = (await client.get("/findings", headers=h)).json()["items"][0]["id"]
    r = await client.post(f"/review/findings/{fid}/decision", headers=h, json={"decision": "fraud"})
    assert r.status_code == 403
    hr = await as_role(Role.REVIEWER, make_user, login)
    assert (await client.post(f"/review/findings/{fid}/decision", headers=hr, json={"decision": "maybe"})).status_code == 422


async def test_valid_decision_closes_the_open_proposals(client, make_user, login, seeded):
    hr = await as_role(Role.REVIEWER, make_user, login)
    top = (await client.get("/review/findings", headers=hr)).json()["items"][0]  # the duplicate payment, has a proposal
    detail = (await client.get(f"/findings/{top['id']}", headers=hr)).json()
    assert detail["proposals"][0]["state"] == "draft"
    r = await client.post(f"/review/findings/{top['id']}/decision", headers=hr, json={"decision": "valid"})
    assert r.json()["proposals"][0]["state"] == "rejected"


async def test_proposal_edit_approve_and_reject(client, make_user, login, sessionmaker, seeded):
    hr = await as_role(Role.REVIEWER, make_user, login)
    top = (await client.get("/review/findings", headers=hr)).json()["items"][0]
    p = (await client.get(f"/findings/{top['id']}", headers=hr)).json()["proposals"][0]
    # unbalanced entry cannot be approved
    bad = await client.patch(
        f"/review/proposals/{p['id']}", headers=hr,
        json={"lines": [{"account": "A", "debit": "10", "credit": "0"}, {"account": "B", "debit": "0", "credit": "9"}]},
    )
    assert bad.status_code == 200
    assert (await client.post(f"/review/proposals/{p['id']}/approve", headers=hr, json={})).status_code == 422
    fixed = await client.patch(
        f"/review/proposals/{p['id']}", headers=hr,
        json={"summary": "edited", "lines": [{"account": "A", "debit": "10", "credit": "0"}, {"account": "B", "debit": "0", "credit": "10"}]},
    )
    assert fixed.json()["summary"] == "edited"
    ok = await client.post(f"/review/proposals/{p['id']}/approve", headers=hr, json={"comment": "ok"})
    assert ok.status_code == 200 and ok.json()["state"] == "approved"
    # a closed proposal cannot be changed or decided again
    assert (await client.patch(f"/review/proposals/{p['id']}", headers=hr, json={"summary": "x"})).status_code == 409
    assert (await client.post(f"/review/proposals/{p['id']}/reject", headers=hr, json={})).status_code == 409
    async with sessionmaker() as s:
        events = {e.event for e in (await s.execute(select(AuditEvent))).scalars()}
    assert {"proposal_edited", "proposal_approved"} <= events


async def test_proposal_rejects_bad_amounts_and_roles(client, make_user, login, seeded):
    hr = await as_role(Role.REVIEWER, make_user, login)
    top = (await client.get("/review/findings", headers=hr)).json()["items"][0]
    p = (await client.get(f"/findings/{top['id']}", headers=hr)).json()["proposals"][0]
    for amount in ("abc", "-5", "NaN"):
        r = await client.patch(f"/review/proposals/{p['id']}", headers=hr, json={"lines": [{"account": "A", "debit": amount}]})
        assert r.status_code == 422, amount
    hm = await as_role(Role.MANAGEMENT, make_user, login)
    assert (await client.post(f"/review/proposals/{p['id']}/approve", headers=hm, json={})).status_code == 403
    assert (await client.post(f"/review/proposals/{p['id']}/reject", headers=hm, json={})).status_code == 403


async def test_advice_only_proposal_can_be_approved(client, make_user, login, seeded):
    hr = await as_role(Role.REVIEWER, make_user, login)
    body = (await client.get("/review/findings", headers=hr)).json()["items"]
    vat = next(i for i in body if i["rule_code"] == "no_vat_number_b2b")
    p = (await client.get(f"/findings/{vat['id']}", headers=hr)).json()["proposals"][0]
    assert p["lines"] == []
    assert (await client.post(f"/review/proposals/{p['id']}/approve", headers=hr, json={})).status_code == 200


# ------------------------------------------------------------------------------------------ search, sort, rule, seen-by
async def test_search_matches_title_or_record_in_any_case_and_treats_wildcards_as_text(client, make_user, login, seeded):
    h = await as_role(Role.REVIEWER, make_user, login)
    by_title = (await client.get("/findings?q=DUPLICATE", headers=h)).json()
    assert [i["reference"] for i in by_title["items"]] == ["DEMO-PAY-0001"]
    by_record = (await client.get("/findings?q=demo-bill", headers=h)).json()
    assert by_record["total"] == 1 and by_record["items"][0]["reference"] == "DEMO-BILL-0310"
    assert (await client.get("/findings?q=%25", headers=h)).json()["total"] == 0  # "%" is a character, not "everything"
    assert (await client.get("/findings?q=" + "a" * 201, headers=h)).status_code == 422
    # the review queue takes the same search, and stays Medium and above
    assert (await client.get("/review/findings?q=round", headers=h)).json()["total"] == 0  # a low finding is not in the queue


async def test_sort_by_score_or_date_and_filter_by_check(client, make_user, login, seeded):
    h = await as_role(Role.REVIEWER, make_user, login)
    asc = [i["score"] for i in (await client.get("/findings?sort=score_asc", headers=h)).json()["items"]]
    assert asc == sorted(asc)
    newest = (await client.get("/findings?sort=date_desc", headers=h)).json()["items"]
    dates = [i["created_at"] for i in newest]
    assert dates == sorted(dates, reverse=True)
    one = (await client.get("/findings?rule=dup_payment", headers=h)).json()
    assert one["total"] == 1 and one["items"][0]["rule_code"] == "dup_payment"
    assert (await client.get("/findings?sort=nonsense", headers=h)).status_code == 422


async def test_the_list_says_when_it_holds_demo_data_and_the_rows_carry_the_friendly_check_name(client, make_user, login, seeded):
    h = await as_role(Role.REVIEWER, make_user, login)
    body = (await client.get("/findings", headers=h)).json()
    assert body["has_demo"] is True
    dup = next(i for i in body["items"] if i["rule_code"] == "dup_payment")
    assert dup["rule_name_en"] and dup["rule_name_ar"] and dup["rule_name_en"] != "dup_payment"


async def test_opening_records_who_saw_it_with_the_time_and_the_detail_carries_currency_and_typed_amounts(client, make_user, login, seeded):
    h = await as_role(Role.REVIEWER, make_user, login)
    fid = (await client.get("/findings?rule=dup_payment", headers=h)).json()["items"][0]["id"]
    before = (await client.get(f"/findings/{fid}", headers=h)).json()
    assert before["seen_by"] == [] and before["currency"] == "SAR"
    amount = next(e for e in before["evidence"] if e["kind"] == "amount")
    assert amount["value"] == "12500.00"  # a plain number: the app formats it
    after = (await client.post(f"/findings/{fid}/ack", headers=h)).json()
    assert [(s["name"], s["me"]) for s in after["seen_by"]] == [("Test reviewer", True)]
    assert after["seen_by"][0]["at"]
    again = (await client.post(f"/findings/{fid}/ack", headers=h)).json()  # opening twice does not add a second row
    assert len(again["seen_by"]) == 1
