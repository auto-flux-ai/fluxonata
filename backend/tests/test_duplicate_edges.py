"""Deux connexions entre les mêmes étapes : le validateur les refuse (l'éditeur aussi), et le moteur reste correct si elles existent
déjà dans un workflow enregistré avant ce contrôle."""

import pytest

from tests.wf_helpers import drain, edge, launch, node, publish, schema, step
from workflows.models import WorkflowVersion
from workflows.validation import pin_graph, validate


def _graph(first="boom"):
    return {
        "inputs": schema(),
        "nodes": [
            node("x", action=first),
            node("j", "join"),
            node("after", action="echo", inputs={"value": "suite"}),
        ],
        # le lien normal ET le lien « En cas d'erreur » de x vers la même jonction
        "edges": [edge("x", "j"), edge("x", "j", "error"), edge("j", "after")],
        "outputs": {"r": "{{ steps.after.output.value }}"},
    }


def test_two_links_between_the_same_steps_are_an_error(ws):
    issues = [i for i in validate(_graph(), ws, "t") if i["code"] == "duplicate_edge"]
    assert len(issues) == 1 and issues[0]["level"] == "error" and issues[0]["node"] == "x"
    assert "deux points de jonction" in issues[0]["message"]


def test_one_link_per_pair_and_two_links_to_different_steps_stay_valid(ws):
    ok = {
        "inputs": schema(),
        "nodes": [
            node("x", action="boom"),
            node("a", action="echo", inputs={"value": "a"}),
            node("h", action="echo", inputs={"value": "h"}),
        ],
        "edges": [edge("x", "a"), edge("x", "h", "error")],
    }
    assert not [i for i in validate(ok, ws, "t") if i["code"] == "duplicate_edge"]
    via_two_joins = {
        "inputs": schema(),
        "nodes": [
            node("x", action="boom"),
            node("j1", "join"),
            node("j2", "join"),
            node("after", action="echo", inputs={"value": "s"}),
        ],
        "edges": [edge("x", "j1"), edge("x", "j2", "error"), edge("j1", "after"), edge("j2", "after")],
    }
    assert not [i for i in validate(via_two_joins, ws, "t") if i["code"] == "duplicate_edge"]


def test_publishing_is_refused_for_a_duplicate_link(ws, world):
    with pytest.raises(AssertionError, match="duplicate_edge"):
        publish(ws, "dup", _graph()["nodes"], _graph()["edges"], user=world["designer"])


@pytest.mark.parametrize("first,failed", [("echo", False), ("boom", True)])
def test_the_engine_runs_a_workflow_saved_with_a_duplicate_link_once_and_in_order(ws, world, first, failed):
    """Un workflow enregistré avant le contrôle : la jonction ne part qu'une fois, que l'étape réussisse ou échoue."""
    g = _graph(first)
    if first == "echo":
        g["nodes"][0]["inputs"] = {"value": "x"}
    from workflows.models import Workflow

    wf = Workflow.objects.create(workspace=ws, slug="dup", name="dup")
    v = WorkflowVersion.objects.create(
        workflow=wf, version="1.0.0", graph=pin_graph(g, ws), input_schema=g["inputs"], created_by=world["designer"]
    )
    run = drain(launch(ws, v, world["designer"]))
    assert run.status == "succeeded" and run.outputs == {"r": "suite"}
    assert step(run, "x").status == ("failed" if failed else "succeeded")
    assert step(run, "j").status == "succeeded" and step(run, "after").status == "succeeded"
    assert run.steps.filter(node_id="j").count() == 1 and run.steps.filter(node_id="after").count() == 1
