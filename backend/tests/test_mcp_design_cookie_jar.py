"""MCP de conception : l'assistant externe sait écrire et lire `cookie_jar` (ADR 0046) — rubrique du guide, exemple validé,
écriture par graphe entier et par opérations, refus des valeurs invalides."""

import copy

import pytest

from tests.conftest import client_for
from tests.test_mcp_design_write import call
from tests.wf_helpers import schema
from vault.models import Connection
from workflows.mcp_design_guide import COOKIE_EXAMPLE, guide
from workflows.models import Workflow
from workflows.validation import validate


@pytest.fixture
def ws(world):
    ws = world["ws_a"]
    Connection.objects.create(
        workspace=ws,
        name="opvcsa",
        label="Service SOAP",
        kind="http_none",
        config={"base_url": "https://vc.example.org"},
    )
    return ws


def http_node(nid="h", **extra):
    return {
        "id": nid,
        "type": "http",
        "name": nid,
        "connection": "opvcsa",
        "method": "POST",
        "path": "/sdk",
        "mode": "test",
        **extra,
    }


def errors(out):
    """The blocking problems (the « test mode » warning of a step is expected)."""
    return [i for i in out["issues"] if i["level"] == "error"]


def graph(*nodes):
    return {"inputs": schema(), "nodes": list(nodes), "edges": [], "outputs": {}}


def test_the_guide_has_a_session_cookie_topic_with_a_validated_example(ws):
    index = {t["topic"] for t in guide("index")["topics"]}
    assert "session_cookie" in index
    out = guide("session_cookie")
    text = out["guide"]
    assert "cookie_jar" in text and "run:<nom>" in text and "REFUSÉ" in text and "JAMAIS DE VALEUR DE COOKIE" in text
    assert "cookie_jar" in guide("workflow")["guide"] or "cookie_jar" in guide("all")["guide"]
    example = copy.deepcopy(out["examples"]["cookie_session"])
    assert example == COOKIE_EXAMPLE and [n["cookie_jar"] for n in example["nodes"]] == ["run"] * 3
    for n in example["nodes"]:
        n["connection"] = "opvcsa"
        n["body"] = "<x/>"  # the credentials come from the vault step in a real workflow
    errors = [i for i in validate(example, ws, "x") if i["level"] == "error"]
    assert errors == [], errors


def test_an_external_assistant_writes_and_reads_back_cookie_jar(ws, world):
    c = client_for(world["designer"])
    g = graph(http_node("a", cookie_jar="run:a"), http_node("b", cookie_jar="run"), http_node("c"))
    res, out = call(c, "create_workflow", {"slug": "vc", "name": "VC", "graph": g})
    assert res["isError"] is False and errors(out) == [], out
    stored = {n["id"]: n.get("cookie_jar") for n in Workflow.objects.get(slug="vc").draft_graph["nodes"]}
    assert stored == {"a": "run:a", "b": "run", "c": None}
    _, read = call(c, "get_workflow", {"slug": "vc"})
    nodes = {n["id"]: n.get("cookie_jar") for n in read["draft_graph"]["nodes"]}
    assert nodes == {"a": "run:a", "b": "run", "c": None}


def test_an_invalid_cookie_jar_is_reported_so_the_assistant_can_correct_it(ws, world):
    c = client_for(world["designer"])
    for bad in ("forever", "run:", "run:A b", "run:" + "x" * 33):
        _, out = call(
            c,
            "create_workflow",
            {"slug": "w" + str(abs(hash(bad)) % 9999), "name": "W", "graph": graph(http_node(cookie_jar=bad))},
        )
        codes = {i["code"] for i in out["issues"]}
        assert "bad_http" in codes, (bad, out["issues"])
    public = {
        "id": "p",
        "type": "http_public",
        "name": "P",
        "url": "https://example.org/x",
        "method": "GET",
        "mode": "test",
        "cookie_jar": "run",
    }
    _, out = call(c, "create_workflow", {"slug": "pub", "name": "Pub", "graph": graph(public)})
    assert "bad_http" in {i["code"] for i in out["issues"]}


def test_patch_workflow_sets_and_unsets_cookie_jar(ws, world):
    c = client_for(world["designer"])
    call(c, "create_workflow", {"slug": "p", "name": "P", "graph": graph(http_node("h"))})
    _, out = call(
        c,
        "patch_workflow",
        {
            "slug": "p",
            "revision": 2,
            "operations": [{"op": "set_field", "node": "h", "field": "cookie_jar", "value": "run:session-2"}],
        },
    )
    assert errors(out) == [], out
    assert Workflow.objects.get(slug="p").draft_graph["nodes"][0]["cookie_jar"] == "run:session-2"
    _, bad = call(
        c,
        "patch_workflow",
        {
            "slug": "p",
            "revision": out["revision"],
            "operations": [{"op": "set_field", "node": "h", "field": "cookie_jar", "value": "bad"}],
        },
    )
    assert "bad_http" in {i["code"] for i in bad["issues"]}
    _, gone = call(
        c,
        "patch_workflow",
        {
            "slug": "p",
            "revision": bad["revision"],
            "operations": [{"op": "unset_field", "node": "h", "field": "cookie_jar"}],
        },
    )
    assert errors(gone) == [] and "cookie_jar" not in Workflow.objects.get(slug="p").draft_graph["nodes"][0]
