"""L'étape « Flux RSS / Atom » d'un workflow : lecture d'un flux, filtre, limite, mode test, erreurs, validation."""

import json
import threading
from http.server import HTTPServer

import pytest

from tests.test_feed_triggers import SERVE, Handler, atom, rss
from tests.wf_helpers import ACTIONS, drain, launch, make_action, node, publish, schema
from workflows.validation import validate

ENTRIES = (
    ("a", "Panne réseau à Lyon", "coupure fibre", 5, ["incident"]),
    ("b", "Météo du jour", "soleil", 20, ["divers"]),
    ("c", "Panne électrique", "groupe de secours", 60, ["incident", "energie"]),
)
PANNE = {"version": 1, "rule": {"all": [{"field": "title", "op": "contains", "value": "panne"}]}}


@pytest.fixture
def server(settings):
    srv = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    settings.ORCH_EGRESS_ALLOWLIST = "127.0.0.1"
    SERVE.clear()
    SERVE["body"] = rss(*ENTRIES)
    yield f"http://127.0.0.1:{srv.server_port}"
    srv.shutdown()


@pytest.fixture
def ws(world):
    for slug in ACTIONS:
        make_action(world["ws_a"], slug)
    return world["ws_a"]


def run_feed(ws, world, url, **kw):
    n = node("f", "feed", name="Flux", url=url, mode=kw.pop("mode", "reel"), **kw)
    user = world["designer"]
    v = publish(ws, "w", [n], [], inputs=schema(), user=user)
    return drain(launch(ws, v, user))


def test_the_step_returns_the_items_of_the_feed(ws, world, server):
    run = run_feed(ws, world, f"{server}/rss")
    out = run.steps.get(node_id="f").output
    assert run.status == "succeeded" and out["title"] == "Statut réseau" and out["format"].startswith("rss")
    assert out["count"] == 3 and out["read"] == 3 and out["simulated"] is False
    assert [i["title"] for i in out["items"]][0] == "Panne réseau à Lyon" and out["items"][0]["link"].endswith("/a")


def test_the_filter_keeps_matching_items_and_says_why(ws, world, server):
    run = run_feed(ws, world, f"{server}/rss", item_filter=PANNE)
    out = run.steps.get(node_id="f").output
    assert [i["id"] for i in out["items"]] == ["a", "c"] and out["filtered"] == 1 and out["read"] == 3
    assert all(i["passed"] and i["why"] for i in out["items"])


def test_every_item_can_be_kept_with_its_verdict(ws, world, server):
    run = run_feed(ws, world, f"{server}/rss", item_filter=PANNE, only_matching=False)
    items = run.steps.get(node_id="f").output["items"]
    assert [i["passed"] for i in items] == [True, False, True]


def test_the_number_of_items_is_limited(ws, world, server):
    run = run_feed(ws, world, f"{server}/rss", max_items=2)
    assert run.steps.get(node_id="f").output["count"] == 2


def test_an_atom_feed_works_too(ws, world, server):
    SERVE["body"] = atom(*ENTRIES)
    out = run_feed(ws, world, f"{server}/atom").steps.get(node_id="f").output
    assert out["format"].startswith("atom") and out["items"][0]["author"] == "Anne"


def test_test_mode_reads_nothing(ws, world, server):
    run = run_feed(ws, world, f"{server}/rss", mode="test")
    out = run.steps.get(node_id="f").output
    assert out["simulated"] is True and out["items"] == [] and "hits" not in SERVE


def test_an_unreachable_or_wrong_feed_fails_with_a_clear_code(ws, world, server):
    SERVE["body"] = b"<html>pas un flux</html>"
    run = run_feed(ws, world, f"{server}/rss")
    assert run.status == "failed" and run.error["code"] == "FEED_ERROR"


def test_an_internal_address_is_refused(ws, world, settings):
    settings.ORCH_EGRESS_ALLOWLIST = ""
    run = run_feed(ws, world, "http://169.254.169.254/feed")
    assert run.status == "failed" and run.error["code"] == "FEED_ERROR"


def test_the_address_can_come_from_an_expression(ws, world, server):
    user = world["designer"]
    n = node("f", "feed", name="Flux", url="{{ inputs.u }}", mode="reel")
    v = publish(ws, "w2", [n], [], inputs=schema(["u"], u={"type": "string"}), user=user)
    run = drain(launch(ws, v, user, {"u": f"{server}/rss"}))
    assert run.steps.get(node_id="f").output["count"] == 3


def codes(ws, **n):
    graph = {"inputs": schema(), "nodes": [node("f", "feed", **n)], "edges": [], "outputs": {}}
    return {i["code"] for i in validate(graph, ws, "w")}


def test_validation_checks_address_filter_limit_and_mode(world):
    ws = world["ws_a"]
    assert "missing_url" in codes(ws, mode="reel")
    assert "bad_feed" in codes(ws, url="ftp://x/y", mode="reel")
    assert "bad_feed_filter" in codes(
        ws,
        url="https://x/y",
        mode="reel",
        item_filter={"version": 1, "rule": {"all": [{"field": "title", "op": "nope", "value": "a"}]}},
    )
    assert "bad_feed" in codes(ws, url="https://x/y", mode="reel", max_items=500)
    assert "feed_test_mode" in codes(ws, url="https://x/y", mode="test")
    ok = codes(ws, url="https://x/y", mode="reel", item_filter=PANNE, max_items=10)
    assert not ({"missing_url", "bad_feed", "bad_feed_filter", "unknown_field"} & ok)
    assert json.dumps(PANNE)  # le filtre est le même objet que celui des déclencheurs
