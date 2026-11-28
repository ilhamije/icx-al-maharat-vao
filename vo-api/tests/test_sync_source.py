import httpx
import pytest

from app.sync.source import Cursor, FakeSource, Json2Source, SourceError, parse_dt


def rec(i, wd, **kw):
    return {"id": i, "write_date": wd, **kw}


def test_parse_dt_with_and_without_fraction():
    assert parse_dt("2026-11-26 07:55:37.474108").microsecond == 474108
    assert parse_dt("2026-11-26 07:55:37").second == 37
    with pytest.raises(ValueError):
        parse_dt("26/11/2026")


def test_fake_source_keyset_paging_is_stable_and_complete():
    rows = [rec(3, "2026-11-01 10:00:00"), rec(1, "2026-11-01 10:00:00"), rec(2, "2026-11-01 09:00:00.5"),
            rec(4, "2026-11-02 00:00:00")]
    src = FakeSource({"m": rows})
    seen, cursor = [], None
    while True:
        page = src.page("m", ["x"], cursor, 2)
        if not page:
            break
        seen += [r["id"] for r in page]
        cursor = Cursor(page[-1]["write_date"], page[-1]["id"])
    assert seen == [2, 1, 3, 4]  # by write_date then id, nothing skipped or repeated at the equal timestamps


def test_fake_source_page_returns_only_asked_fields():
    src = FakeSource({"m": [rec(1, "2026-11-01 10:00:00", a=1, b=2)]})
    assert src.page("m", ["a"], None, 10) == [{"id": 1, "write_date": "2026-11-01 10:00:00", "a": 1}]


def test_versions_by_id():
    src = FakeSource({"m": [rec(5, "2026-11-01 10:00:00"), rec(2, "2026-11-01 11:00:00")]})
    assert src.versions("m", 0, 10) == [(2, "2026-11-01 11:00:00"), (5, "2026-11-01 10:00:00")]
    assert src.versions("m", 2, 10) == [(5, "2026-11-01 10:00:00")]


def make_json2(handler, **kw):
    client = httpx.Client(transport=httpx.MockTransport(handler))
    return Json2Source("https://odoo.example.com/", "proddb", "key-123", client=client, sleep=lambda s: None, **kw)


def test_json2_request_shape_and_keyset_domain():
    seen = {}

    def handler(request: httpx.Request):
        seen["url"] = str(request.url)
        seen["auth"] = request.headers["authorization"]
        seen["db"] = request.headers["x-odoo-database"]
        seen["body"] = request.read().decode()
        return httpx.Response(200, json=[{"id": 1, "write_date": "2026-11-01 10:00:00"}])

    src = make_json2(handler)
    out = src.page("account.move", ["name"], Cursor("2026-11-01 09:00:00", 7), 500)
    assert out[0]["id"] == 1
    assert seen["url"] == "https://odoo.example.com/json/2/account.move/search_read"
    assert seen["auth"] == "bearer key-123" and seen["db"] == "proddb"
    import json

    body = json.loads(seen["body"])
    assert body["order"] == "write_date asc, id asc" and body["limit"] == 500
    assert body["domain"] == ["|", ["write_date", ">", "2026-11-01 09:00:00"], "&",
                              ["write_date", "=", "2026-11-01 09:00:00"], ["id", ">", 7]]
    assert body["context"] == {"active_test": False}
    assert body["fields"] == ["id", "name", "write_date"]


def test_json2_first_page_has_empty_domain():
    import json

    bodies = []

    def handler(request):
        bodies.append(json.loads(request.read()))
        return httpx.Response(200, json=[])

    make_json2(handler).page("res.partner", ["name"], None, 10)
    assert bodies[0]["domain"] == []


def test_json2_refuses_any_non_read_method():
    src = make_json2(lambda r: httpx.Response(200, json=True))
    for method in ("write", "create", "unlink", "action_post", "execute_kw"):
        with pytest.raises(SourceError, match="read-only"):
            src._call("account.move", method, {})


def test_json2_retries_429_and_5xx_then_succeeds():
    calls = {"n": 0}

    def handler(request):
        calls["n"] += 1
        return httpx.Response(429 if calls["n"] == 1 else 503 if calls["n"] == 2 else 200, json=5)

    assert make_json2(handler).count("account.move") == 5
    assert calls["n"] == 3


def test_json2_gives_up_after_retries_without_leaking_the_body():
    def handler(request):
        return httpx.Response(500, text="secret customer record")

    with pytest.raises(SourceError) as e:
        make_json2(handler, retries=2).count("account.move")
    assert "secret" not in str(e.value) and "HTTP 500" in str(e.value)


def test_json2_does_not_retry_a_client_error():
    calls = {"n": 0}

    def handler(request):
        calls["n"] += 1
        return httpx.Response(403, json={})

    with pytest.raises(SourceError, match="403"):
        make_json2(handler).count("account.move")
    assert calls["n"] == 1


def test_json2_transport_error_retries_then_fails():
    def handler(request):
        raise httpx.ConnectError("boom")

    with pytest.raises(SourceError, match="ConnectError"):
        make_json2(handler, retries=1).count("account.move")


def test_json2_has_no_write_methods():
    public = [n for n in dir(Json2Source) if not n.startswith("_")]
    assert not {"write", "create", "unlink", "post", "execute"} & set(public)
