"""Étape « Requête HTTP » : nom de connexion calculé (expression) et taille maximale de la réponse réglable."""

import json

import pytest

from runs import http_node
from tests import test_http_node as base
from tests.wf_helpers import drain, launch, node, publish, schema
from workflows.validation import validate

SEEN = base.SEEN
server = base.server  # fixtures de l'étape HTTP, réutilisées telles quelles
ws = base.ws


def _go(ws, world, inputs=None, **http):
    props = {k: {"type": "string"} for k in (inputs or {})}
    v = publish(
        ws,
        "dyn",
        [node("h", "http", name="Appel", mode="reel", **http)],
        [],
        inputs=schema(**props),
        user=world["designer"],
    )
    return drain(launch(ws, v, world["designer"], inputs=inputs))


def test_the_connection_name_can_come_from_an_input(ws, world):
    run = _go(ws, world, {"c": "svc"}, connection="{{ inputs.c }}", path="/ping")
    out = run.steps.get(node_id="h").output
    assert run.status == "succeeded" and out["status"] == 200 and SEEN[0]["auth"] == "Bearer sekret-token-123"


def test_an_unknown_computed_connection_fails_clearly(ws, world):
    run = _go(ws, world, {"c": "absente"}, connection="{{ inputs.c }}", path="/ping")
    err = run.steps.get(node_id="h").error
    assert run.status == "failed" and err["code"] == "CONNECTION_MISSING" and "absente" in err["message"] and not SEEN


def test_a_plain_name_still_works_and_a_computed_one_is_not_looked_up_at_design_time(ws, world):
    ok = _go(ws, world, connection="svc", path="/ping")
    assert ok.status == "succeeded"
    graph = {
        "inputs": schema(c={"type": "string"}),
        "nodes": [node("h", "http", connection="{{ inputs.c }}", mode="reel", path="/x")],
        "edges": [],
        "outputs": {},
    }
    codes = {i["code"] for i in validate(graph, ws, "autre") if i["level"] == "error"}
    assert "unknown_connection" not in codes and "missing_connection" not in codes


def test_the_response_size_is_bounded_by_default_and_adjustable_per_step(ws, world):
    big = {"data": "x" * 150_000}
    small = _go(ws, world, connection="svc", method="POST", path="/ping", body=big, max_response_kb=64)
    assert small.steps.get(node_id="h").output.get("truncated") is True
    full = _go(ws, world, connection="svc", method="POST", path="/ping", body=big, max_response_kb=1024)
    out = full.steps.get(node_id="h").output
    assert "truncated" not in out and len(json.dumps(out["body"])) > 150_000


@pytest.mark.parametrize(
    "value, expected",
    [
        (None, http_node.MAX_RESPONSE),
        (512, 512 * 1024),
        (999999, http_node.MAX_RESPONSE_CAP),
        (0, http_node.MAX_RESPONSE),
        (True, http_node.MAX_RESPONSE),
    ],
)
def test_the_response_limit_is_capped(value, expected):
    assert http_node._max_response({"max_response_kb": value}) == expected
