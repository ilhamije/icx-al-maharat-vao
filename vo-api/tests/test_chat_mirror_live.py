"""Every figure leaves out records that were deleted in the client's Odoo (the mirror keeps them, flagged). Mock transport: no network."""

import json
import socket

import httpx
import pytest

from app.chat.metrics import METRICS, run_metric
from app.chat.mirror import FakeMirror, Json2Mirror, live_only

LEAF = {"account.move": ["x_source_deleted_at", "=", False], "account.payment": ["x_source_deleted_at", "=", False],
        "account.move.line": ["move_id.x_source_deleted_at", "=", False],
        # 2026-12-18, for the documents: a contact and a matching deleted in the source are flagged too
        "account.partial.reconcile": ["x_source_deleted_at", "=", False], "res.partner": ["x_source_deleted_at", "=", False]}
# 2026-12-18 (review): a ledger line also carries its own flag (a line deleted from an entry that stays live), so lines get both leaves
LEAVES = {**{m: [leaf] for m, leaf in LEAF.items()}, "account.move.line": [["x_source_deleted_at", "=", False], LEAF["account.move.line"]]}
# the tools that cannot run without a parameter (the invoice's number, the statement's partner)
NEEDS = {"invoice": {"number": "INV/2026/00001"}, "statement": {"partner": "Al Noor"}}


@pytest.mark.parametrize("metric", sorted(METRICS))
def test_every_metric_asks_the_mirror_for_live_records_only(metric):
    sent = []

    def handler(request):
        model, method = request.url.path.split("/")[-2:]
        sent.append((model, json.loads(request.content)["domain"]))
        if method == "search_count":
            return httpx.Response(200, json=0)
        if method == "search_read" and model in ("account.move", "res.partner"):  # one document or partner, so the tool reads on
            return httpx.Response(200, json=[{"id": 7, "name": "INV/2026/00001", "move_type": "out_invoice"}])
        return httpx.Response(200, json=[])

    m = Json2Mirror("http://mirror", "db", "key", client=httpx.Client(transport=httpx.MockTransport(handler)))
    run_metric(m, metric, NEEDS.get(metric, {}))
    assert sent and all(domain.count(leaf) == 1 for model, domain in sent for leaf in LEAVES[model])


def test_the_query_shown_to_the_user_carries_the_filter():
    assert LEAF["account.payment"] in run_metric(FakeMirror(), "collections", {})["source"]["domain"]


def test_the_filter_is_added_once_and_other_models_are_left_alone():
    once = live_only("account.move", [["state", "=", "posted"]])
    assert live_only("account.move", once) == once == [["state", "=", "posted"], LEAF["account.move"]]
    # account.tax is read by id only, for the names of a line's taxes (app/chat/mirror.py); res.partner has had the filter since 2026-12-18
    assert live_only("account.tax", [["id", "=", 1]]) == [["id", "=", 1]]


def test_a_ledger_line_is_left_out_when_it_or_its_entry_was_deleted():
    assert live_only("account.move.line", [["parent_state", "=", "posted"]]) == [["parent_state", "=", "posted"], *LEAVES["account.move.line"]]
    once = live_only("account.move.line", [])
    assert live_only("account.move.line", once) == once  # each leaf once, however often the domain passes


def test_no_test_can_open_a_network_connection():
    # the conftest guard (2026-12-18): a real mirror, Odoo or model is never reached from a test
    with pytest.raises(RuntimeError, match="network connection"):
        socket.create_connection(("127.0.0.1", 9), timeout=0.1)
