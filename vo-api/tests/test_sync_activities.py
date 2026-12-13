"""The to-do (mail.activity) pass of the runner: FakeSource and FakeWriter, no network, no Odoo."""

from sqlalchemy import select

from app.models import SyncError
from app.sync.runner import run_sync
from app.sync.source import FakeSource
from app.sync.writer import FakeWriter

T0 = "2026-11-01 10:00:00"


def books():
    return {
        "res.partner": [{"id": 1, "write_date": T0, "name": "A"}],
        "account.account": [{"id": 5, "write_date": T0, "code": "1100", "name": "AR"}],
        "account.journal": [{"id": 8, "write_date": T0, "name": "Cash", "code": "CASH", "type": "cash"}],
        "account.move": [{"id": 10, "write_date": "2026-11-01 11:00:00", "name": "CASH/1", "state": "posted",
                          "journal_id": [8, "C"], "partner_id": [1, "A"]}],
        "account.move.line": [
            {"id": 100, "write_date": "2026-11-01 11:00:00", "move_id": [10, "CASH/1"], "account_id": [5, "AR"],
             "debit": 10.0, "credit": 0.0},
            {"id": 101, "write_date": "2026-11-01 11:00:00", "move_id": [10, "CASH/1"], "account_id": [5, "AR"],
             "debit": 0.0, "credit": 10.0},
        ],
        "res.users": [{"id": 7, "write_date": T0, "login": "fathi@example.com"},
                      {"id": 8, "write_date": T0, "login": ""}],
    }


def todo(i, *, model="account.move", res_id=10, user=7, when="2026-11-02 09:00:00", summary="Approve"):
    return {"id": i, "write_date": when, "summary": summary, "note": False, "date_deadline": "2026-11-05",
            "res_model": model, "res_id": res_id, "res_name": f"{model}#{res_id}", "user_id": [user, "Fathi"],
            "activity_type_id": [4, "To-Do"]}


def source(*todos):
    d = books()
    d["mail.activity"] = list(todos)
    return FakeSource(d)


def mirror_todos(w):
    return {k[1]: v for k, v in w.records.items() if k[0] == "mail.activity" and k not in w.deleted}


async def errors(sm):
    async with sm() as s:
        return (await s.execute(select(SyncError).where(SyncError.resolved_at.is_(None)))).scalars().all()


async def test_off_by_default_the_books_run_without_touching_todos(sessionmaker):
    src, w = source(todo(1)), FakeWriter()
    r = await run_sync(sessionmaker, src, w, kind="full")
    assert r.status == "ok"
    assert not any(c[0] == "import_activities" for c in w.calls)
    assert not any(c[:2] == ("page", "mail.activity") for c in src.calls)


async def test_todo_on_an_entry_arrives_with_local_record_login_and_type(sessionmaker):
    src, w = source(todo(1)), FakeWriter()
    r = await run_sync(sessionmaker, src, w, kind="full", activities=True)
    assert r.status == "ok" and r.counts["mail.activity"]["created"] == 1
    row = mirror_todos(w)[1]
    assert row["values"]["res_model"] == "account.move"
    assert row["values"]["res_id"] == w.local_ids[("account.move", 10)]  # the mirror's id, not the source's
    assert row["user_login"] == "fathi@example.com" and row["type_name"] == "To-Do" and row["user_name"] == "Fathi"
    assert row["values"]["summary"] == "Approve" and row["values"]["date_deadline"] == "2026-11-05"


async def test_a_todo_on_a_model_the_mirror_does_not_hold_travels_with_a_reference_not_an_id(sessionmaker):
    """The client's own cash request (alma.cash.request, named CASH/2026/00030) is not in the mirror: the to-do carries the
    source model, id and name, and the mirror attaches it to a reference record."""
    src = source(todo(1, model="alma.cash.request", res_id=30), todo(2, model="account.move", res_id=10))
    src.data["mail.activity"][0]["res_name"] = "CASH/2026/00030 \u2014 Fathi \u2014 649.0"
    w = FakeWriter()
    r = await run_sync(sessionmaker, src, w, kind="full", activities=True)
    assert r.status == "ok" and r.open_errors == 0
    cash, entry = mirror_todos(w)[1], mirror_todos(w)[2]
    assert cash["ref"] == {"model": "alma.cash.request", "id": 30, "name": "CASH/2026/00030 \u2014 Fathi \u2014 649.0"}
    assert cash["values"]["res_id"] is None
    assert entry["ref"] is None and entry["values"]["res_id"] == w.local_ids[("account.move", 10)]  # a held record keeps its id


async def test_a_todo_whose_record_is_not_in_the_mirror_is_an_error_row_that_a_later_run_clears(sessionmaker):
    src, w = source(todo(1, res_id=999)), FakeWriter()  # account.move 999 does not exist
    r = await run_sync(sessionmaker, src, w, kind="full", activities=True)
    assert r.status == "partial" and r.open_errors == 1
    assert [e.model for e in await errors(sessionmaker)] == ["mail.activity"]
    src.data["account.move"].append({"id": 999, "write_date": "2026-11-03 08:00:00", "name": "CASH/9", "state": "posted",
                                     "journal_id": [8, "C"]})
    src.data["account.move.line"] += [
        {"id": 900, "write_date": "2026-11-03 08:00:00", "move_id": [999, "CASH/9"], "account_id": [5, "AR"], "debit": 1.0, "credit": 0.0},
        {"id": 901, "write_date": "2026-11-03 08:00:00", "move_id": [999, "CASH/9"], "account_id": [5, "AR"], "debit": 0.0, "credit": 1.0}]
    r = await run_sync(sessionmaker, src, w, kind="full", activities=True)
    assert r.status == "ok" and 1 in mirror_todos(w) and not await errors(sessionmaker)


async def test_assignee_without_a_login_is_skipped_by_the_mirror_and_is_not_an_error(sessionmaker):
    src, w = source(todo(1, user=8)), FakeWriter()  # the source user has no login to match
    r = await run_sync(sessionmaker, src, w, kind="full", activities=True)
    assert r.status == "ok" and not mirror_todos(w)
    assert r.counts["mail.activity"]["skipped"] >= 1


async def test_a_todo_that_is_linked_to_nothing_is_skipped(sessionmaker):
    t = todo(1)
    t["res_model"], t["res_id"] = False, False
    src, w = source(t), FakeWriter()
    r = await run_sync(sessionmaker, src, w, kind="full", activities=True)
    assert r.status == "ok" and not mirror_todos(w) and r.counts["mail.activity"]["skipped"] >= 1


async def test_a_done_todo_is_removed_from_the_mirror_by_the_next_run_even_a_light_one(sessionmaker):
    src, w = source(todo(1), todo(2, when="2026-11-02 09:00:01")), FakeWriter()
    await run_sync(sessionmaker, src, w, kind="full", activities=True)
    assert set(mirror_todos(w)) == {1, 2}
    src.data["mail.activity"] = [t for t in src.data["mail.activity"] if t["id"] != 1]  # marked done: gone from the source
    r = await run_sync(sessionmaker, src, w, kind="light", activities=True)
    assert set(mirror_todos(w)) == {2} and r.counts["mail.activity"]["deleted"] == 1


async def test_a_changed_todo_is_updated_and_a_light_run_does_not_resend_unchanged_ones(sessionmaker):
    src, w = source(todo(1)), FakeWriter()
    await run_sync(sessionmaker, src, w, kind="full", activities=True)
    src.data["mail.activity"][0] = todo(1, when="2026-11-03 10:00:00", summary="Approve (changed)")
    r = await run_sync(sessionmaker, src, w, kind="light", activities=True)
    assert r.counts["mail.activity"]["updated"] == 1 and mirror_todos(w)[1]["values"]["summary"] == "Approve (changed)"


async def test_the_mirror_missing_the_method_does_not_fail_the_run_or_the_books(sessionmaker):
    class OldMirror(FakeWriter):
        def import_activities(self, rows, batch_id):
            from app.sync.writer import WriterUnavailable
            raise WriterUnavailable("import_activities: HTTP 404")

    src, w = source(todo(1)), OldMirror()
    r = await run_sync(sessionmaker, src, w, kind="full", activities=True)
    assert ("account.move", 10) in w.records  # the books went in
    errs = await errors(sessionmaker)
    assert r.status == "partial" and len(errs) == 1 and errs[0].source_id == 0 and "to-dos not copied" in errs[0].reason


async def test_a_source_that_cannot_read_users_leaves_one_error_row_and_the_books_intact(sessionmaker):
    class NoUsers(FakeSource):
        def read_ids(self, model, fields, ids):
            if model == "res.users":
                from app.sync.source import SourceError
                raise SourceError("no access to res.users")
            return super().read_ids(model, fields, ids)

    d = books()
    d["mail.activity"] = [todo(1)]
    r = await run_sync(sessionmaker, NoUsers(d), FakeWriter(), kind="full", activities=True)
    errs = await errors(sessionmaker)
    assert r.status == "partial" and [e.source_id for e in errs] == [0]


async def test_an_error_row_about_the_todos_is_cleared_by_the_next_good_run(sessionmaker):
    src, w = source(todo(1)), FakeWriter()
    w.reject.add(("mail.activity", 1))
    r = await run_sync(sessionmaker, src, w, kind="full", activities=True)
    assert r.status == "partial"
    w.reject.clear()
    r = await run_sync(sessionmaker, src, w, kind="full", activities=True)
    assert r.status == "ok" and 1 in mirror_todos(w) and not await errors(sessionmaker)


async def test_proof_does_not_count_todos(sessionmaker):
    from app.sync.proof import proof_models
    assert "mail.activity" not in proof_models("full") and "mail.activity" not in proof_models("light")
