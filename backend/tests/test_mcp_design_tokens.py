"""Réduire ce que les outils de conception ajoutent au contexte d'un assistant : lectures courtes par défaut, sections, filtres, attente en un appel."""

import json
from datetime import timedelta

import pytest
from django.utils import timezone

from runs.models import Approval, StepRun, WorkflowRun
from tests.test_mcp_design_runs import ask, token_client
from tests.test_mcp_design_write import GRAPH, call
from tests.wf_helpers import launch, node, publish, schema
from workflows import mcp_design_runs
from workflows.mcp_design_common import _ok, _project
from workflows.mcp_design_guide import TOPICS, guide
from workflows.models import Workflow


@pytest.fixture
def version(ws, world):
    v = publish(
        ws,
        "salue",
        [node("a", action="text-stats", inputs={"text": "{{inputs.nom}}"})],
        [],
        inputs=schema(["nom"], nom={"type": "string"}),
        user=world["designer"],
    )
    Workflow.objects.filter(slug="salue").update(
        draft_graph=v.graph
    )  # `publish` n'écrit pas de brouillon : on y met la version
    return v


@pytest.fixture
def c(world, ws):
    user = world["designer"]
    yield token_client(user, ws)
    del user._token


@pytest.fixture(autouse=True)
def _fast_poll(monkeypatch):
    monkeypatch.setattr(mcp_design_runs, "POLL_SECONDS", 0.05)


def size(res) -> int:
    return len(res["content"][0]["text"])


# --- get_workflow -------------------------------------------------------------------------------------------------------------
def test_get_workflow_sends_the_draft_only_by_default_and_the_rest_on_request(ws, world, version, c):
    res, default = call(c, "get_workflow", {"slug": "salue"})
    assert "draft_graph" in default and "published_graph" not in default and "input_schema" not in default
    _, meta = call(c, "get_workflow", {"slug": "salue", "part": "meta"})
    assert "draft_graph" not in meta and meta["nodes_count"] == 1 and meta["draft_revision"] >= 1
    res_all, every = call(c, "get_workflow", {"slug": "salue", "part": "all"})
    assert {"draft_graph", "published_graph", "input_schema"} <= set(every) and size(res_all) > size(res)


def test_get_workflow_can_return_some_steps_or_some_paths(ws, world, c):
    publish(
        ws,
        "deux",
        [node("a", action="text-stats", inputs={"text": "x"}), node("b", action="text-stats", inputs={"text": "y"})],
        [{"from": "a", "to": "b"}],
        user=world["designer"],
    )
    Workflow.objects.filter(slug="deux").update(draft_graph=Workflow.objects.get(slug="deux").latest_version().graph)
    _, one = call(c, "get_workflow", {"slug": "deux", "part": "all", "nodes": ["b", "zz"]})
    assert [n["id"] for n in one["draft_graph"]["nodes"]] == ["b"] and one["draft_graph"]["unknown_nodes"] == ["zz"]
    assert one["draft_graph"]["edges"] == [{"from": "a", "to": "b"}]  # les arêtes qui touchent l'étape demandée
    _, short = call(c, "get_workflow", {"slug": "deux", "fields": ["draft_revision", "nope", "slug"]})
    assert short["fields"]["draft_revision"] >= 1 and short["missing_fields"] == ["nope"] and short["slug"] == "deux"
    assert "draft_graph" not in short


def test_get_pins_lists_the_workflow_versions_an_orchestrator_calls_and_what_differs(ws, world, version, c):
    sub = {
        "id": "s",
        "type": "subworkflow",
        "name": "S",
        "workflow": "salue",
        "version": "1.0.0",
        "inputs": {"nom": "x"},
    }
    chef = publish(ws, "chef", [sub], [], user=world["designer"])
    Workflow.objects.filter(slug="chef").update(draft_graph=chef.graph)
    _, pins = call(c, "get_pins", {"slug": "chef"})
    assert pins["draft"]["s"] == "salue@1.0.0" and pins["published"]["s"] == "salue@1.0.0" and pins["differs"] == []
    wf = Workflow.objects.get(slug="chef")
    wf.draft_graph = {**wf.draft_graph, "nodes": [{**sub, "version": "2.0.0"}]}
    wf.save()
    _, again = call(c, "get_pins", {"slug": "chef"})
    assert again["draft"]["s"] == "salue@2.0.0" and again["differs"] == ["s"]
    assert call(c, "get_pins", {"slug": "absent"})[0]["isError"] is True


def test_project_keeps_only_the_asked_paths():
    data = {"run_id": "r", "outputs": {"statut": "ok", "gros": "x" * 1000}, "steps": [{"status": "succeeded"}]}
    out = _project(data, ["outputs.statut", "steps.0.status", "steps.4.status"], ("run_id",))
    assert out == {
        "run_id": "r",
        "fields": {"outputs.statut": "ok", "steps.0.status": "succeeded"},
        "missing_fields": ["steps.4.status"],
    }
    assert _project(data, None) is data and _project(data, []) is data


def test_a_tool_answer_is_written_without_decorative_spaces():
    text = _ok({"a": [1, 2], "b": {"c": "é"}})["content"][0]["text"]
    assert text == '{"a":[1,2],"b":{"c":"é"}}'


# --- get_run ------------------------------------------------------------------------------------------------------------------
def make_run(ws, world, version, big=False):
    run = launch(ws, version, world["designer"], {"nom": "Ada"})
    step = run.steps.first() or run.steps.create(node_id="a", node_type="action")
    step.status, step.output = "succeeded", {"gros": "x" * 6000} if big else {"ok": True}
    step.save()
    return run, step


def test_get_run_is_short_by_default_and_complete_on_request(ws, world, version, c):
    run, step = make_run(ws, world, version, big=True)
    for i in range(30):
        run.events.create(seq=100 + i, type="step_started", node_id="a", message=f"événement {i}")
    short_res, short = call(c, "get_run", {"run_id": str(run.id)})
    assert {"as_of", "progress", "current_steps", "steps", "failed_steps"} <= set(short)
    assert "inputs" not in short and "events" not in short and all("output" not in s for s in short["steps"])
    full_res, full = call(c, "get_run", {"run_id": str(run.id), "summary": False})
    assert full["inputs"] == {"nom": "Ada"} and len(full["events"]) == 10  # les 10 derniers par défaut
    assert full["events"][-1]["message"] == "événement 29"
    assert size(short_res) < size(full_res) / 2
    assert call(c, "get_run", {"run_id": str(run.id), "summary": False, "events": False})[1]["events"] == []
    assert len(call(c, "get_run", {"run_id": str(run.id), "summary": False, "events": 25})[1]["events"]) == 25


def test_a_single_step_does_not_repeat_the_run_inputs_outputs_or_events(ws, world, version, c):
    run, step = make_run(ws, world, version)
    _, one = call(c, "get_run", {"run_id": str(run.id), "step": step.node_id})
    assert [s["step"] for s in one["steps"]] == [step.node_id] and one["steps"][0]["output"] == {"ok": True}
    assert not ({"inputs", "outputs", "events", "children"} & set(one)) and "as_of" in one


def test_get_run_can_project_paths_and_bound_each_field(ws, world, version, c):
    run, step = make_run(ws, world, version, big=True)
    WorkflowRun.objects.filter(pk=run.pk).update(outputs={"statut": "ok", "rapport": "r" * 5000})
    _, got = call(c, "get_run", {"run_id": str(run.id), "fields": ["outputs.statut", "status"]})
    assert got["fields"] == {"outputs.statut": "ok", "status": run.status} and got["run_id"] == str(run.id)
    _, bounded = call(c, "get_run", {"run_id": str(run.id), "max_chars": 300})
    assert bounded["outputs_truncated"] is True and len(bounded["outputs"]["rapport"]) < 400
    _, wide = call(c, "get_run", {"run_id": str(run.id), "max_chars": 10})  # borné vers le haut : pas moins de 200
    assert len(wide["outputs"]["statut"]) == 2


# --- wait_run -----------------------------------------------------------------------------------------------------------------
def test_wait_run_returns_at_once_when_the_condition_is_already_met(ws, world, version, c):
    run, _ = make_run(ws, world, version)
    WorkflowRun.objects.filter(pk=run.pk).update(status="succeeded", finished_at=timezone.now())
    res, out = call(c, "wait_run", {"run_id": str(run.id), "timeout": 5})
    assert (
        out["reached"] == ["finished"]
        and out["timed_out"] is False
        and out["waited_seconds"] == 0
        and out["finished"] is True
    )
    assert size(res) < 1200 and "steps" not in out and "as_of" in out


def test_wait_run_gives_up_at_the_timeout_and_says_so(ws, world, version, c):
    run, _ = make_run(ws, world, version)
    res, out = call(c, "wait_run", {"run_id": str(run.id), "timeout": 1})
    assert (
        out["timed_out"] is True
        and out["reached"] == []
        and out["finished"] is False
        and "rappelez wait_run" in out["next"]
    )


def test_wait_run_can_stop_on_a_failure_or_on_an_approval_waiting_for_a_person(ws, world, version, c):
    run, step = make_run(ws, world, version)
    WorkflowRun.objects.filter(pk=run.pk).update(status="failed", finished_at=timezone.now())
    assert call(c, "wait_run", {"run_id": str(run.id), "until": ["failed"], "timeout": 1})[1]["reached"] == ["failed"]
    WorkflowRun.objects.filter(pk=run.pk).update(status="running", finished_at=None)
    ap = StepRun.objects.get(pk=step.pk)
    Approval.objects.create(step_run=ap, workspace=ws, title="Valider", requested_by=world["designer"])
    out = call(c, "wait_run", {"run_id": str(run.id), "until": ["waiting_approval", "finished"], "timeout": 1})[1]
    assert out["reached"] == ["waiting_approval"] and out["waiting_approval"] is True


def test_wait_run_is_bounded_and_respects_the_same_visibility_as_get_run(ws, world, version, c, monkeypatch):
    run, _ = make_run(ws, world, version)
    seen = []
    monkeypatch.setattr(mcp_design_runs.time, "sleep", lambda s: seen.append(s))
    waits = iter(
        [0.0, 0.0, 0.0, 99.0, 99.0, 99.0, 99.0, 99.0]
    )  # une fois le délai (borné à 50 s) dépassé, l'attente s'arrête
    monkeypatch.setattr(mcp_design_runs.time, "monotonic", lambda: next(waits))
    out = call(c, "wait_run", {"run_id": str(run.id), "timeout": 100000})[1]
    assert (
        out["timed_out"] is True and 1 <= len(seen) <= 3 and out["waited_seconds"] >= 50
    )  # le délai demandé (100000 s) est ramené à 50 s
    assert call(c, "wait_run", {"run_id": "pas-un-uuid"})[0]["isError"] is True
    assert call(c, "wait_run", {"run_id": "00000000-0000-0000-0000-000000000000"})[0]["isError"] is True


# --- list_runs, request_run, patch_workflow ----------------------------------------------------------------------------------------
def test_list_runs_has_a_compact_format_and_more_filters(ws, world, version, c):
    run, _ = make_run(ws, world, version)
    _, compact = call(c, "list_runs", {"compact": True})
    line = compact["results"][0]
    assert isinstance(line, str) and line.startswith(str(run.id)) and "salue@1.0.0 test" in line
    assert call(c, "list_runs", {"requested_by": "dana"})[1]["count"] == 1
    assert call(c, "list_runs", {"requested_by": "personne"})[1]["count"] == 0
    future = (timezone.now() + timedelta(hours=1)).isoformat()
    assert call(c, "list_runs", {"since": future})[1]["count"] == 0
    assert call(c, "list_runs", {"since": (timezone.now() - timedelta(hours=1)).isoformat()})[1]["count"] == 1
    assert call(c, "list_runs", {"since": "hier"})[0]["isError"] is True


def test_request_run_answers_with_a_short_acknowledgement(ws, world, version, c):
    res, ack = ask(c)
    assert set(ack) == {"request_id", "status", "version", "environment", "expires_at", "automatic", "next"}
    assert size(res) <= 300


def test_patch_workflow_names_the_changed_steps_and_can_skip_the_validation(ws, world, c):
    _, made = call(c, "create_workflow", {"slug": "p", "name": "P", "graph": GRAPH})
    rev = made["revision"]
    res, out = call(
        c,
        "patch_workflow",
        {
            "slug": "p",
            "revision": rev,
            "operations": [{"op": "set_field", "node": "e", "field": "inputs.value", "value": "z"}],
        },
    )
    assert out["changed_nodes"] == ["e"] and "issues" in out
    res2, quiet = call(
        c,
        "patch_workflow",
        {
            "slug": "p",
            "revision": out["revision"],
            "validate": False,
            "operations": [{"op": "set_field", "node": "e", "field": "inputs.value", "value": "w"}],
        },
    )
    assert (
        quiet["changed_nodes"] == ["e"]
        and "issues" not in quiet
        and "hints" not in quiet
        and quiet["validated"] is False
    )
    assert size(res2) < size(res)


# --- guide ----------------------------------------------------------------------------------------------------------------------
def test_the_guide_gives_a_short_index_by_default_and_one_topic_with_its_own_examples(ws, world, c):
    res, index = call(c, "get_authoring_guide")
    assert (
        index["topic"] == "index" and {t["topic"] for t in index["topics"]} == set(TOPICS) and "examples" not in index
    )
    assert "ÉCONOMIE DE CONTEXTE" in index["guide"] and size(res) < 9000
    res_foreach, foreach = call(c, "get_authoring_guide", {"topic": "foreach"})
    assert set(foreach["examples"]) == {"other_nodes"} and "foreach" in foreach["guide"].lower()
    res_all, every = call(c, "get_authoring_guide", {"topic": "all"})
    assert len(every["examples"]) >= 12 and size(res_all) > 3 * size(res_foreach)
    assert size(res) < size(res_all) / 5


def test_every_topic_of_the_guide_is_listed_in_the_tool_schema_and_has_a_summary(ws, world):
    from workflows.mcp_design import all_tools

    enum = all_tools()["get_authoring_guide"][0]["inputSchema"]["properties"]["topic"]["enum"]
    assert set(enum) == {"index", "all", *TOPICS}
    assert all(guide(t)["topic"] == t for t in TOPICS)
    json.dumps(guide("index"), ensure_ascii=False)


def test_get_autonomy_tells_which_contract_the_server_speaks(ws, world, c):
    _, out = call(c, "get_autonomy")
    assert (
        out["serveur"]["contrat"] == mcp_design_runs.DESIGN_CONTRACT
        and "diff_workflow" in out["outils_exposes"]["noms"]
    )
    descriptions = {t["name"]: t["description"] for t in rpc_tools(c)}
    assert "iterations" in descriptions["get_run"] and "etat_peut_etre_en_retard" in descriptions["get_run"]
    assert "accusé" in descriptions["request_run"] and "wait_run" in descriptions["request_run"]
    assert "600" in descriptions["wait_run"] and "50 s" in descriptions["wait_run"]


def rpc_tools(c):
    from tests.test_mcp_design import rpc

    return rpc(c, "tools/list").json()["result"]["tools"]


# --- lire la structure sans les corps ----------------------------------------------------------------------------------------------
def big_workflow(ws, world, count=40, lines=40):
    nodes = [
        node(
            f"n{i:02d}",
            "script",
            language="python",
            script="\n".join(f"x{j} = {j}  # étape {i}" for j in range(lines)),
            outputs=[],
            inputs={"a": "1", "b": "2"},
        )
        for i in range(count)
    ]
    nodes[5] = {
        "id": "n05",
        "type": "subworkflow",
        "name": "Appel",
        "workflow": "salue",
        "version": "1.0.0",
        "inputs": {"nom": "x"},
    }
    edges = [{"from": f"n{i:02d}", "to": f"n{i + 1:02d}"} for i in range(count - 1)]
    v = publish(ws, "grand", nodes, edges, user=world["designer"])
    Workflow.objects.filter(slug="grand").update(draft_graph=v.graph)
    return v


def test_the_outline_of_a_forty_step_workflow_fits_in_two_and_a_half_thousand_characters(ws, world, version, c):
    big_workflow(ws, world)
    res, out = call(c, "get_workflow", {"slug": "grand", "part": "outline"})
    plan = out["outline"]
    assert plan["nodes_count"] == 40 and len(plan["edges"]) == 39 and plan["edges"][0] == "n00>n01"
    assert size(res) < 2500, size(res)
    assert (
        "→salue@1.0.0" in plan["nodes"][5]
        and plan["nodes"][0].split()[:2] == ["n00", "script"]
        and " L40 " in plan["nodes"][0] + " "
    )
    assert "x1 = 1" not in json.dumps(out)  # aucun corps de script
    full = call(c, "get_workflow", {"slug": "grand"})[0]
    assert size(full) > 10 * size(res)


def test_one_script_or_a_range_of_its_lines_can_be_read_alone(ws, world, version, c):
    big_workflow(ws, world)
    _, one = call(c, "get_workflow", {"slug": "grand", "nodes": ["n03"], "fields": ["script"]})
    row = one["draft_graph"]["nodes"][0]
    assert set(row) == {"id", "type", "name", "script"} and row["script"].count("\n") == 39
    _, part = call(c, "get_workflow", {"slug": "grand", "nodes": ["n03"], "fields": ["script"], "lines": "5-7"})
    cut = part["draft_graph"]["nodes"][0]["script"]
    assert (
        cut["lines"] == "5-7"
        and cut["of"] == 40
        and cut["text"].splitlines() == ["x4 = 4  # étape 3", "x5 = 5  # étape 3", "x6 = 6  # étape 3"]
    )
    _, absent = call(c, "get_workflow", {"slug": "grand", "nodes": ["n03"], "fields": ["nope"]})
    assert absent["draft_graph"]["missing_fields"] == ["n03.nope"]
    _, as_lines = call(c, "get_workflow", {"slug": "grand", "nodes": ["n03"], "script_format": "lines"})
    assert (
        isinstance(as_lines["draft_graph"]["nodes"][0]["script"], list)
        and len(as_lines["draft_graph"]["nodes"][0]["script"]) == 40
    )
    from workflows.mcp_design_view import line_range

    assert line_range("a\nb", "0-1") is None and line_range("a\nb", "2-1") is None and line_range("a\nb", "x") is None


# --- listes : pagination, filtres, une ligne par élément ----------------------------------------------------------------------------
def many_workflows(ws, world, count=65):
    v = publish(ws, "w000", [node("a", action="text-stats", inputs={"text": "x"})], [], user=world["designer"])
    for i in range(count):
        Workflow.objects.create(
            workspace=ws,
            slug=f"flux-{i:03d}",
            name=f"Flux numéro {i}",
            description="d" * 300,
            folder="Réseau/Nettoyage" if i % 5 == 0 else "Divers",
            tags=["reseau"] if i % 3 == 0 else [],
        )
    return v


def test_a_list_says_its_total_and_whether_there_is_a_next_page(ws, world, c):
    many_workflows(ws, world)
    _, first = call(c, "list_workflows", {"limit": 25})
    assert first["total"] == 66 and first["count"] == 25 and first["next_cursor"] == "25"
    _, second = call(c, "list_workflows", {"limit": 25, "cursor": first["next_cursor"]})
    assert second["count"] == 25 and second["next_cursor"] == "50"
    _, last = call(c, "list_workflows", {"limit": 25, "cursor": "50"})
    assert last["count"] == 16 and last["next_cursor"] is None
    seen = {r["slug"] for r in first["results"] + second["results"] + last["results"]}
    assert len(seen) == 66  # aucune ligne perdue ni répétée d'une page à l'autre
    assert call(c, "list_workflows", {"cursor": "abc"})[0]["isError"] is True


def test_the_folder_and_tag_filters_are_really_applied(ws, world, c):
    many_workflows(ws, world)
    _, in_folder = call(c, "list_workflows", {"folder": "Réseau", "limit": 50})
    assert in_folder["total"] == 13 and all(r["folder"].startswith("Réseau") for r in in_folder["results"])
    _, exact = call(c, "list_workflows", {"folder": "Réseau/Nettoyage", "limit": 50})
    assert exact["total"] == 13
    _, none = call(c, "list_workflows", {"folder": "Réseau/Absent"})
    assert none["total"] == 0 and none["results"] == []
    _, tagged = call(c, "list_workflows", {"tag": "reseau", "limit": 50})
    assert tagged["total"] == 22 and all("reseau" in r["tags"] for r in tagged["results"])
    _, both = call(c, "list_workflows", {"q": "numéro 1", "folder": "Divers", "limit": 50})
    assert both["total"] > 0 and all(r["folder"] == "Divers" and "numéro 1" in r["name"] for r in both["results"])


def test_the_compact_list_of_sixty_five_workflows_fits_in_five_thousand_characters(ws, world, c):
    many_workflows(ws, world)
    res, out = call(c, "list_workflows", {"compact": True, "limit": 50})
    res2, more = call(c, "list_workflows", {"compact": True, "limit": 50, "cursor": out["next_cursor"]})
    assert out["results"][0].count("@") == 1 and size(res) + size(res2) < 5000, size(res) + size(res2)
    full = call(c, "list_workflows", {"limit": 50, "description": "full"})[0]
    assert size(full) > 4 * size(res)


def test_descriptions_are_short_and_defaults_are_not_repeated_unless_asked(ws, world, c):
    many_workflows(ws, world, count=3)
    row = next(r for r in call(c, "list_workflows", {"q": "numéro 0"})[1]["results"])
    assert len(row["description"]) == 121 and row["description"].endswith("…")
    assert (
        not ({"cache", "mcp_exposed", "in_catalog"} & set(row)) and row["version"] is None
    )  # jamais publié : dit explicitement
    full = next(r for r in call(c, "list_workflows", {"q": "numéro 0", "description": "full"})[1]["results"])
    assert len(full["description"]) == 300
    only = next(r for r in call(c, "list_workflows", {"q": "numéro 0", "fields": ["folder"]})[1]["results"])
    assert set(only) == {"slug", "folder"}


def test_the_other_lists_are_paginated_in_the_same_way(ws, world, version, c):
    for name in (
        "list_runs",
        "list_skills",
        "list_forms",
        "list_controls",
        "list_inventories",
        "list_connections",
        "list_triggers",
    ):
        _, out = call(c, name, {"limit": 1})
        assert {"total", "count", "next_cursor", "results"} <= set(out), name
    launch(ws, version, world["designer"], {"nom": "Ada"})
    launch(ws, version, world["designer"], {"nom": "Bob"})
    _, runs = call(c, "list_runs", {"limit": 1})
    assert runs["total"] == 2 and runs["next_cursor"] == "1"
    _, page2 = call(c, "list_runs", {"limit": 1, "cursor": "1", "compact": True})
    assert page2["count"] == 1 and page2["next_cursor"] is None


# --- paramètres inconnus -------------------------------------------------------------------------------------------------------------
def test_an_unknown_parameter_is_refused_naming_the_valid_ones_instead_of_being_ignored(ws, world, c):
    res, _ = call(c, "list_workflows", {"dossier": "x"})
    text = res["content"][0]["text"]
    assert res["isError"] is True and "Paramètre inconnu : dossier" in text and "folder" in text and "limit" in text
    two, _ = call(c, "get_run", {"run_id": "00000000-0000-0000-0000-000000000000", "b": 1, "a": 2})
    assert "Paramètre inconnu : a, b" in two["content"][0]["text"]
    assert call(c, "list_workflows", {"folder": "x"})[0]["isError"] is False  # un paramètre déclaré reste accepté
    assert call(c, "get_autonomy", {})[0]["isError"] is False  # un outil sans paramètre accepte un objet vide
    assert call(c, "get_autonomy", {"x": 1})[0]["isError"] is True


def test_every_tool_declares_the_parameters_its_tests_use():
    from workflows.mcp_design import all_tools

    for name, (spec, _) in all_tools().items():
        assert "properties" in spec["inputSchema"], (
            name
        )  # sans schéma de paramètres, la validation ne peut rien refuser


# --- get_run : chemins quelconques, enfants en échec, champs dans wait_run ----------------------------------------------------------------
def test_get_run_fields_reads_any_path_including_the_inputs_without_the_full_read(ws, world, version, c):
    run, step = make_run(ws, world, version)
    WorkflowRun.objects.filter(pk=run.pk).update(outputs={"statut": "ok"})
    res, got = call(
        c,
        "get_run",
        {"run_id": str(run.id), "fields": ["inputs", "outputs.statut", "steps.0.status", "inputs.nom", "nope"]},
    )
    assert (
        got["fields"]["inputs"] == {"nom": "Ada"}
        and got["fields"]["outputs.statut"] == "ok"
        and got["fields"]["inputs.nom"] == "Ada"
    )
    assert got["fields"]["steps.0.status"] == "succeeded" and got["missing_fields"] == ["nope"]
    assert size(res) < 700
    short = call(c, "get_run", {"run_id": str(run.id)})[1]
    assert "inputs" not in short  # les entrées ne sortent qu'à la demande


def test_children_failed_lists_the_failing_iterations_with_their_error(ws, world, version, c):
    parent = launch(ws, version, world["designer"], {"nom": "Ada"})
    each = parent.steps.create(node_id="each", node_type="foreach", status="running", output={"count": 3})
    for i, (status, error) in enumerate(
        [("succeeded", None), ("failed", {"code": "SSH_TIMEOUT", "message": "délai dépassé"}), ("running", None)]
    ):
        child = launch(ws, version, world["designer"], {"nom": f"n{i}"})
        WorkflowRun.objects.filter(pk=child.pk).update(parent_step=each, child_index=i, status=status, error=error)
    _, out = call(c, "get_run", {"run_id": str(parent.id), "children": "failed"})
    assert [(k["index"], k["status"], k["error_code"]) for k in out["children"]] == [(1, "failed", "SSH_TIMEOUT")]
    assert out["children"][0]["error"] == "délai dépassé" and out["children"][0]["step"] == "each"
    _, running = call(c, "get_run", {"run_id": str(parent.id), "children": "running"})
    assert [k["index"] for k in running["children"]] == [2]
    assert "children" not in call(c, "get_run", {"run_id": str(parent.id)})[1]


def test_wait_run_can_return_a_few_fields_in_the_same_answer(ws, world, version, c):
    run, _ = make_run(ws, world, version)
    WorkflowRun.objects.filter(pk=run.pk).update(
        status="succeeded", finished_at=timezone.now(), outputs={"statut": "ok", "gros": "x" * 5000}
    )
    res, out = call(c, "wait_run", {"run_id": str(run.id), "timeout": 1, "return_fields": ["outputs.statut", "nope"]})
    assert (
        out["reached"] == ["finished"]
        and out["fields"] == {"outputs.statut": "ok"}
        and out["missing_fields"] == ["nope"]
    )
    assert size(res) < 700


# --- mesure ---------------------------------------------------------------------------------------------------------------------------
def test_every_answer_carries_its_size_outside_the_text_the_model_reads(ws, world, version, c):
    res, _ = call(c, "list_workflows", {})
    meta = res["_meta"]
    assert meta["size_chars"] == size(res) and meta["tokens_estimate"] == round(size(res) / 3.5)
    assert "_meta" not in res["content"][0]["text"]  # rien n'est ajouté au texte relu à chaque tour
    refused, _ = call(c, "list_workflows", {"bidon": 1})
    assert refused["_meta"]["size_chars"] == size(refused)  # une erreur est mesurée aussi


def test_usage_report_totals_calls_and_sizes_by_tool_and_never_the_content(ws, world, version, c):
    for _ in range(3):
        call(c, "list_workflows", {})
    call(c, "get_workflow", {"slug": "salue", "part": "all"})
    _, out = call(c, "usage_report", {"days": 1})
    by = {t["tool"]: t for t in out["tools"]}
    assert by["list_workflows"]["calls"] == 3 and by["get_workflow"]["calls"] == 1
    assert (
        by["list_workflows"]["chars"] >= 3 * 100 and by["list_workflows"]["max_chars"] <= by["list_workflows"]["chars"]
    )
    assert by["list_workflows"]["avg_chars"] == round(by["list_workflows"]["chars"] / 3)
    assert [t["chars"] for t in out["tools"]] == sorted(
        (t["chars"] for t in out["tools"]), reverse=True
    )  # les plus lourds d'abord
    assert out["total_calls"] >= 4 and out["total_chars"] == sum(t["chars"] for t in out["tools"])
    assert "salue" not in json.dumps(out)  # des compteurs : jamais le contenu d'une réponse
    from workflows.models import McpToolUsage

    assert (
        McpToolUsage.objects.filter(workspace=ws, tool="list_workflows").count() == 1
    )  # une ligne par outil et par jour


def test_usage_is_counted_per_workspace(ws, world, version, c):
    call(c, "list_workflows", {})
    other = world["ws_b"]
    from workflows.models import McpToolUsage

    assert McpToolUsage.objects.filter(workspace=other).count() == 0
