"""L'étape « Requête HTTP (sans authentification) » : appel direct d'une adresse publique, sans connexion, rien d'ajouté à la requête."""

import json
import threading
from http.server import HTTPServer

import pytest

from tests.test_http_node import SEEN, Handler
from tests.wf_helpers import ACTIONS, drain, launch, make_action, node, publish, schema
from workflows.validation import validate


@pytest.fixture
def server(settings):
    srv = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    settings.ORCH_EGRESS_ALLOWLIST = "127.0.0.1"
    SEEN.clear()
    yield f"http://127.0.0.1:{srv.server_port}"
    srv.shutdown()


@pytest.fixture
def ws(world):
    for slug in ACTIONS:
        make_action(world["ws_a"], slug)
    return world["ws_a"]


def run_call(ws, world, **fields):
    n = node("h", "http_public", name="Appel", mode=fields.pop("mode", "reel"), **fields)
    user = world["designer"]
    v = publish(ws, "w", [n], [], inputs=schema(), user=user)
    return drain(launch(ws, v, user))


def test_a_public_address_is_called_without_any_connection_or_credential(ws, world, server):
    run = run_call(ws, world, url=f"{server}/ping", method="GET")
    out = run.steps.get(node_id="h").output
    assert run.status == "succeeded" and out["status"] == 200 and out["ok"] and out["simulated"] is False
    assert SEEN[0]["method"] == "GET" and SEEN[0]["path"] == "/ping" and SEEN[0]["auth"] is None


def test_the_query_object_is_added_to_the_parameters_already_in_the_address(ws, world, server):
    run = run_call(ws, world, url=f"{server}/ping?a=1", query={"b": "2", "l": ["x", "y"]})
    assert run.status == "succeeded"
    assert SEEN[0]["path"] == "/ping?a=1&b=2&l=x&l=y"


def test_a_json_body_is_sent_with_its_content_type(ws, world, server):
    run = run_call(ws, world, url=f"{server}/ping", method="POST", body={"nom": "Anne"})
    assert run.status == "succeeded"
    assert json.loads(SEEN[0]["body"]) == {"nom": "Anne"} and SEEN[0]["ctype"] == "application/json"


def test_test_mode_sends_nothing(ws, world, server):
    run = run_call(ws, world, url=f"{server}/ping", mode="test")
    assert run.steps.get(node_id="h").output["simulated"] is True and SEEN == []


def test_an_error_status_fails_the_step_unless_told_otherwise(ws, world, server):
    run = run_call(ws, world, url=f"{server}/missing")
    assert run.status == "failed" and run.error["code"] == "HTTP_404"


@pytest.mark.parametrize("header", ["Authorization", "authorization", "Cookie", "Proxy-Authorization"])
def test_credential_headers_are_refused(ws, world, server, header):
    run = run_call(ws, world, url=f"{server}/ping", headers={header: "x"})
    assert run.status == "failed" and run.error["code"] == "HTTP_CONFIG" and SEEN == []


@pytest.mark.parametrize(
    "url",
    [
        "ftp://exemple.fr/x",
        "exemple.fr/x",
        "https://user:pass@exemple.fr/x",
        "https://exemple.fr/a b",
        "https:///x",
        "",
    ],
)
def test_a_wrong_address_or_one_carrying_a_password_is_refused_at_run_time(url):
    from runs import http_public_node
    from runs.http_node import HttpStepError

    with pytest.raises(HttpStepError) as err:
        http_public_node.clean_url(url)
    assert err.value.code == "HTTP_CONFIG"


def test_an_internal_address_is_still_refused_by_the_network_filter(ws, world, settings):
    settings.ORCH_EGRESS_ALLOWLIST = ""
    run = run_call(ws, world, url="http://169.254.169.254/latest/meta-data")
    assert run.status == "failed"


def test_the_address_can_come_from_an_expression(ws, world, server):
    user = world["designer"]
    n = node("h", "http_public", name="Appel", mode="reel", url="{{ inputs.u }}/ping")
    v = publish(ws, "w2", [n], [], inputs=schema(["u"], u={"type": "string"}), user=user)
    run = drain(launch(ws, v, user, {"u": server}))
    assert run.status == "succeeded" and SEEN[0]["path"] == "/ping"


def codes(ws, **n):
    graph = {"inputs": schema(), "nodes": [node("h", "http_public", **n)], "edges": [], "outputs": {}}
    return {i["code"] for i in validate(graph, ws, "w")}


def test_validation_needs_an_address_and_no_connection(world):
    ws = world["ws_a"]
    assert "missing_url" in codes(ws, mode="reel")
    assert "bad_http" in codes(ws, url="ftp://x/y", mode="reel")
    assert "bad_http" in codes(ws, url="https://u:p@x/y", mode="reel")
    assert "bad_http" in codes(ws, url="https://x/y", method="TRACE", mode="reel")
    ok = codes(ws, url="https://x/y", mode="reel")
    assert not ({"missing_url", "bad_http", "missing_connection", "unknown_connection", "unknown_field"} & ok)
    assert "http_test_mode" in codes(ws, url="https://x/y", mode="test") or "bad_http" not in codes(
        ws, url="https://x/y", mode="test"
    )
