"""`patch_workflow` : des opérations sur le brouillon au lieu du graphe entier, avec les gardes de `update_workflow`."""

import json

import pytest

from tests.conftest import client_for
from tests.test_mcp_design_write import GRAPH, call, error_text
from tests.wf_helpers import node, schema
from workflows.mcp_design_patch import MAX_OPERATIONS, PatchError, apply_operations
from workflows.models import Workflow


def two_steps():
    return {
        "inputs": schema(),
        "nodes": [node("a", "wait", seconds=1), node("b", "wait", seconds=2, retry={"max_attempts": 2})],
        "edges": [{"from": "a", "to": "b"}],
        "outputs": {},
    }


def test_each_operation_changes_only_what_it_names_and_the_source_is_untouched():
    g = two_steps()
    out, done = apply_operations(
        g,
        [
            {"op": "set_field", "node": "a", "field": "seconds", "value": 9},
            {"op": "set_field", "node": "b", "field": "retry.max_attempts", "value": 5},
            {"op": "unset_field", "node": "b", "field": "retry"},
            {"op": "add_node", "value": node("c", "wait", seconds=3)},
            {"op": "add_edge", "from": "b", "to": "c", "label": "next"},
            {"op": "remove_edge", "from": "a", "to": "b"},
            {"op": "set_graph", "field": "outputs", "value": {"x": "{{ steps.a.output }}"}},
        ],
    )
    nodes = {n["id"]: n for n in out["nodes"]}
    assert nodes["a"]["seconds"] == 9 and "retry" not in nodes["b"] and nodes["c"]["seconds"] == 3
    assert out["edges"] == [{"from": "b", "to": "c", "label": "next"}] and out["outputs"] == {
        "x": "{{ steps.a.output }}"
    }
    assert len(done) == 7 and g == two_steps()  # le graphe d'origine n'est pas modifié


def test_a_path_reaches_into_lists_and_removing_a_step_removes_its_edges():
    g = {
        "nodes": [{"id": "s", "type": "ssh", "commands": [{"run": "a"}, {"run": "b"}]}, node("z", "wait", seconds=1)],
        "edges": [{"from": "s", "to": "z"}],
    }
    out, done = apply_operations(g, [{"op": "set_field", "node": "s", "field": "commands.1.run", "value": "B"}])
    assert out["nodes"][0]["commands"][1]["run"] == "B"
    out, done = apply_operations(g, [{"op": "remove_node", "node": "z"}])
    assert [n["id"] for n in out["nodes"]] == ["s"] and out["edges"] == [] and "1 arête" in done[0]


@pytest.mark.parametrize(
    "op",
    [
        {"op": "inconnue"},
        {"op": "set_field", "node": "zz", "field": "x", "value": 1},
        {"op": "set_field", "node": "a", "field": "id", "value": "autre"},
        {"op": "set_field", "node": "a", "field": "x"},
        {"op": "set_field", "node": "b", "field": "retry.max_attempts.x", "value": 1},
        {"op": "unset_field", "node": "a", "field": "absent"},
        {"op": "add_node", "value": {"id": "a", "type": "wait"}},
        {"op": "add_node", "value": {"type": "wait"}},
        {"op": "add_edge", "from": "a", "to": "zz"},
        {"op": "add_edge", "from": "a", "to": "b"},
        {"op": "remove_edge", "from": "b", "to": "a"},
        {"op": "set_graph", "field": "nodes", "value": []},
        "pas un objet",
    ],
)
def test_a_wrong_operation_is_refused_with_its_position_and_nothing_is_applied(op):
    with pytest.raises(PatchError, match="opération 2"):
        apply_operations(two_steps(), [{"op": "set_field", "node": "a", "field": "seconds", "value": 5}, op])


def test_the_number_of_operations_is_bounded():
    for bad in ([], "x", [{"op": "set_graph", "field": "note", "value": 1}] * (MAX_OPERATIONS + 1)):
        with pytest.raises(PatchError):
            apply_operations(two_steps(), bad)


def test_the_tool_patches_the_draft_with_the_revision_and_reports_what_was_done(ws, world):
    c = client_for(world["designer"])
    _, made = call(c, "create_workflow", {"slug": "p", "name": "P", "graph": {**two_steps()}})
    _, out = call(
        c,
        "patch_workflow",
        {
            "slug": "p",
            "revision": made["revision"],
            "operations": [{"op": "set_field", "node": "a", "field": "seconds", "value": 7}],
        },
    )
    assert (
        out["revision"] == made["revision"] + 1
        and out["applied"] == ["a : seconds modifié"]
        and out["status"] == "brouillon"
    )
    wf = Workflow.objects.get(slug="p")
    assert (
        wf.draft_revision == made["revision"] + 1
        and wf.draft_graph["nodes"][0]["seconds"] == 7
        and wf.draft_graph["nodes"][1]["seconds"] == 2
    )
    assert wf.versions.count() == 0  # jamais publié


def test_a_stale_revision_and_a_bad_operation_write_nothing(ws, world):
    c = client_for(world["designer"])
    _, made = call(c, "create_workflow", {"slug": "p", "name": "P", "graph": GRAPH})
    rev = made["revision"]
    ops = [{"op": "set_field", "node": "e", "field": "inputs.value", "value": "y"}]
    assert "current_revision" in error_text(
        call(c, "patch_workflow", {"slug": "p", "revision": 9, "operations": ops})[0]
    )
    bad = call(
        c, "patch_workflow", {"slug": "p", "revision": rev, "operations": [{"op": "remove_node", "node": "nope"}]}
    )[0]
    assert bad["isError"] is True and "opération 1" in error_text(bad)
    wf = Workflow.objects.get(slug="p")
    assert wf.draft_revision == rev and wf.draft_graph["nodes"][0]["inputs"] == {"value": "x"}


def test_the_patch_goes_through_the_validator_like_an_update(ws, world):
    c = client_for(world["designer"])
    _, made = call(c, "create_workflow", {"slug": "p", "name": "P", "graph": GRAPH})
    _, out = call(
        c,
        "patch_workflow",
        {
            "slug": "p",
            "revision": made["revision"],
            "operations": [{"op": "set_field", "node": "e", "field": "action", "value": "n-existe-pas"}],
        },
    )
    assert "unknown_action" in {i["code"] for i in out["issues"]}


# --- modifications partielles : texte, éléments de liste, réponse minimale ---------------------------------------------------------
def with_script():
    script = "\n".join(f"ligne {i} = {i}" for i in range(200)) + "\nmot = 'a'\nmot2 = 'a'\n"
    return {
        "inputs": schema(),
        "nodes": [
            node("s", "script", language="python", script=script, outputs=[]),
            node(
                "c",
                "script",
                language="python",
                script="x = 1",
                outputs=[],
                commands=[{"run": str(i)} for i in range(10)],
            ),
        ],
        "edges": [{"from": "s", "to": "c"}],
        "outputs": {},
    }


def test_replace_in_field_changes_a_text_without_sending_the_field_and_checks_the_count():
    g = with_script()
    out, done = apply_operations(
        g, [{"op": "replace_in_field", "node": "s", "field": "script", "old": "ligne 7 = 7", "new": "ligne 7 = 70"}]
    )
    assert "ligne 7 = 70" in out["nodes"][0]["script"] and out["nodes"][0]["script"].count("\n") == g["nodes"][0][
        "script"
    ].count("\n")
    assert (
        done == ["s : script : 1 remplacement(s)"] and "ligne 7 = 7" in g["nodes"][0]["script"]
    )  # l'original n'est pas touché
    both, _ = apply_operations(
        g, [{"op": "replace_in_field", "node": "s", "field": "script", "old": "= 'a'", "new": "= 'b'", "count": 2}]
    )
    assert both["nodes"][0]["script"].count("= 'b'") == 2
    for bad in (
        {"old": "= 'a'", "new": "x"},  # présent 2 fois, attendu 1
        {"old": "absent", "new": "x"},
        {"old": "= 'a'", "new": "x", "count": 3},
        {"old": "", "new": "x"},
        {"old": "ligne", "new": 3},
    ):
        with pytest.raises(PatchError, match="opération 1"):
            apply_operations(g, [{"op": "replace_in_field", "node": "s", "field": "script", **bad}])


def test_list_items_are_added_inserted_and_removed_one_by_one():
    g = with_script()
    out, _ = apply_operations(
        g,
        [
            {"op": "append_item", "node": "c", "field": "commands", "value": {"run": "a"}},
            {"op": "insert_item", "node": "c", "field": "commands", "index": 0, "value": {"run": "début"}},
            {"op": "remove_item", "node": "c", "field": "commands", "index": 5},
        ],
    )
    runs = [c["run"] for c in out["nodes"][1]["commands"]]
    assert runs[0] == "début" and runs[-1] == "a" and len(runs) == 11 and "4" not in runs
    created, _ = apply_operations(g, [{"op": "append_item", "node": "s", "field": "notes", "value": "x"}])
    assert created["nodes"][0]["notes"] == ["x"]  # une liste absente se crée à l'ajout
    for bad in (
        {"op": "insert_item", "index": 99, "value": 1},
        {"op": "insert_item", "value": 1},
        {"op": "remove_item", "index": 10},
        {"op": "remove_item", "index": "0"},
        {"op": "append_item"},
    ):
        with pytest.raises(PatchError):
            apply_operations(g, [{"node": "c", "field": "commands", **bad}])
    with pytest.raises(PatchError, match="pas une liste"):
        apply_operations(g, [{"op": "append_item", "node": "s", "field": "script", "value": 1}])


def test_the_requests_stay_small_for_a_big_node(ws, world):
    c = client_for(world["designer"])
    g = with_script()
    _, made = call(c, "create_workflow", {"slug": "gros", "name": "G", "graph": g})
    add = {
        "slug": "gros",
        "revision": made["revision"],
        "return": "minimal",
        "operations": [
            {"op": "append_item", "node": "c", "field": "commands", "value": {"run": "uptime"}},
            {"op": "append_item", "node": "c", "field": "commands", "value": {"run": "df -h"}},
        ],
    }
    assert len(json.dumps(add)) < 400
    res, out = call(c, "patch_workflow", add)
    assert out == {"revision": made["revision"] + 1, "changed_nodes": ["c"]} and len(res["content"][0]["text"]) < 100
    edit = {
        "slug": "gros",
        "revision": out["revision"],
        "return": "minimal",
        "operations": [
            {
                "op": "replace_in_field",
                "node": "s",
                "field": "script",
                "old": f"ligne {i} = {i}",
                "new": f"ligne {i} = {i + 1}",
            }
            for i in (3, 4, 5, 6, 7)
        ],
    }
    assert len(json.dumps(edit)) < 600 and len(g["nodes"][0]["script"]) > 3000
    assert call(c, "patch_workflow", edit)[1]["changed_nodes"] == ["s"]
    assert "ligne 7 = 8" in Workflow.objects.get(slug="gros").draft_graph["nodes"][0]["script"]
