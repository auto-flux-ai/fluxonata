"""MCP de conception — tableaux de bord (ADR 0045) : lire, vérifier, créer et modifier des BROUILLONS ; jamais publier ni toucher à un tableau publié."""

import json

import pytest

from audit.models import AuditEvent
from dashboards.mcp import EXAMPLE
from dashboards.models import Dashboard
from tests.conftest import client_for
from tests.test_mcp_design_runs import token_client
from tests.test_mcp_design_write import call
from vault.models import Connection, Secret
from workflows.mcp_design_guide import guide

PUBLISHED_BASE = "/api/v1/workspaces/team-a/dashboards/"


@pytest.fixture
def ws(world):
    ws = world["ws_a"]
    s = Secret(workspace=ws, name="tok")
    s.set_value("sekret-token-123")
    s.save()
    Connection.objects.create(
        workspace=ws,
        name="tickets",
        label="T",
        kind="http_bearer",
        config={"base_url": "https://t.example.org"},
        secret=s,
    )
    return ws


@pytest.fixture
def c(world, ws):
    user = world["designer"]
    yield token_client(user, ws)
    del user._token


@pytest.fixture
def example():
    """L'exemple donné à l'IA, avec la connexion de l'espace de test à la place du texte à remplacer."""
    ex = json.loads(json.dumps(EXAMPLE))
    ex["widgets"][-1]["source"]["connection"] = "tickets"
    return ex


def test_the_guide_explains_dashboards_and_its_example_is_valid_once_the_connection_is_named(ws, world, c, example):
    from dashboards import schema

    out = guide("tableaux_de_bord")
    text = out["guide"]
    assert all(
        w in text
        for w in (
            "BROUILLON",
            "metric",
            "sql",
            "workflow",
            "http",
            "kpi",
            "thresholds",
            "SÉCURITÉ",
            "validate_dashboard",
        )
    )
    assert "dashboard" in out["examples"] and "tableaux_de_bord" in {t["topic"] for t in guide("index")["topics"]}
    clean, problems = schema.check_dashboard(example)
    assert problems == {}
    _, checked = call(c, "validate_dashboard", {"definition": example})
    assert checked == {"valid": True, "problems": {}}


def test_validate_names_the_problems_and_the_connections_that_do_not_exist(ws, world, c, example):
    bad = {**example, "widgets": [{**example["widgets"][0], "source": {"type": "metric", "name": "inconnu"}}]}
    _, out = call(c, "validate_dashboard", {"definition": bad})
    assert out["valid"] is False and "widgets.0.source.name" in out["problems"]
    unknown = {
        **example,
        "widgets": [{**example["widgets"][-1], "source": {"type": "http", "connection": "nope", "path": "/x"}}],
    }
    _, out = call(c, "validate_dashboard", {"definition": unknown})
    assert "widgets.0.source.connection" in out["problems"]


def test_an_assistant_creates_a_draft_that_nobody_without_edit_rights_sees_and_cannot_publish_it(ws, world, c, example):
    res, out = call(c, "create_dashboard", example)
    assert out is not None and "brouillon" in out["status"]
    d = Dashboard.objects.get(slug=out["slug"])
    assert d.published is False and d.is_home is False and d.widgets.count() == 5
    assert client_for(world["viewer"]).get(PUBLISHED_BASE).data["results"] == []  # un simple lecteur ne le voit pas
    _, listed = call(c, "list_dashboards", {})
    assert [r["slug"] for r in listed["results"]] == [out["slug"]] and listed["results"][0]["published"] is False
    _, got = call(c, "get_dashboard", {"slug": out["slug"]})
    assert got["widgets"][0]["reading"]["status"] == "pending" and "data" not in got["widgets"][0]
    assert AuditEvent.objects.filter(action="mcp.design.write", data__tool="create_dashboard").count() == 1
    # l'assistant ne choisit ni l'accueil ni la publication : ces champs ne sont même pas des paramètres
    res, _ = call(
        c,
        "update_dashboard",
        {"slug": out["slug"], "definition": {**example, "is_home": True, "published": True, "for_catalog": True}},
    )
    d.refresh_from_db()
    assert d.published is False and d.is_home is False and d.for_catalog is False


def test_an_assistant_replaces_the_definition_of_a_draft_but_never_touches_a_published_dashboard(ws, world, c, example):
    _, out = call(c, "create_dashboard", {"name": "Brouillon", "widgets": example["widgets"][:1]})
    smaller = {"widgets": example["widgets"][1:2]}
    _, upd = call(c, "update_dashboard", {"slug": out["slug"], "definition": smaller})
    assert upd["widgets"] == 1 and Dashboard.objects.get(slug=out["slug"]).widgets.get().key == "par-jour"
    Dashboard.objects.filter(slug=out["slug"]).update(published=True)  # une personne l'a publié
    res, none = call(c, "update_dashboard", {"slug": out["slug"], "definition": smaller})
    assert res["isError"] and "publié" in res["content"][0]["text"] and none is None


def test_writes_need_the_edit_scope_and_refuse_malformed_definitions(ws, world, example):
    reader = token_client(world["designer"], ws, scopes=("view",))
    res, _ = call(reader, "create_dashboard", example)
    assert res["isError"] and not Dashboard.objects.exists()  # un jeton en lecture seule n'écrit rien
    del world["designer"]._token
    writer = token_client(world["designer"], ws)
    res, _ = call(writer, "create_dashboard", {"name": "Mauvais", "widgets": [{"key": "A B"}]})
    assert res["isError"]
    assert not Dashboard.objects.exists()
    del world["designer"]._token
