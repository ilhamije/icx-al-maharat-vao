"""Every figure leaves out records that were deleted in the client's Odoo (the mirror keeps them, flagged). Mock transport: no network."""

import json

import httpx
import pytest

from app.chat.metrics import METRICS, run_metric
from app.chat.mirror import FakeMirror, Json2Mirror, live_only

LEAF = {"account.move": ["x_source_deleted_at", "=", False], "account.payment": ["x_source_deleted_at", "=", False],
        "account.move.line": ["move_id.x_source_deleted_at", "=", False]}


@pytest.mark.parametrize("metric", sorted(METRICS))
def test_every_metric_asks_the_mirror_for_live_records_only(metric):
    sent = []

    def handler(request):
        sent.append((request.url.path.split("/")[-2], json.loads(request.content)["domain"]))
        return httpx.Response(200, json=[])

    m = Json2Mirror("http://mirror", "db", "key", client=httpx.Client(transport=httpx.MockTransport(handler)))
    run_metric(m, metric, {})
    assert sent and all(domain.count(LEAF[model]) == 1 for model, domain in sent)


def test_the_query_shown_to_the_user_carries_the_filter():
    assert LEAF["account.payment"] in run_metric(FakeMirror(), "collections", {})["source"]["domain"]


def test_the_filter_is_added_once_and_other_models_are_left_alone():
    once = live_only("account.move", [["state", "=", "posted"]])
    assert live_only("account.move", once) == once == [["state", "=", "posted"], LEAF["account.move"]]
    assert live_only("res.partner", [["id", "=", 1]]) == [["id", "=", 1]]
