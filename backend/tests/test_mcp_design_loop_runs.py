"""Les itérations d'une boucle sont visibles dans get_run (statut, durée, identifiant), et chaque exécution fille s'ouvre avec ses étapes."""

import pytest

from runs import engine
from runs.models import Approval
from tenancy.models import Environment, Role
from tests.conftest import make_user
from tests.test_mcp_design_runs import token_client
from tests.test_mcp_design_write import call
from tests.wf_helpers import ACTIONS, drain, launch, make_action, node, publish, schema


@pytest.fixture
def ws(world):
    ws = world["ws_a"]
    Environment.objects.get_or_create(workspace=ws, kind="dev", defaults={"name": "dev"})
    for slug in ACTIONS:
        make_action(ws, slug)
    publish(
        ws,
        "incremente",
        [node("a", action="add", inputs={"a": "{{ inputs.n }}", "b": 1})],
        [],
        inputs=schema(["n"], n={"type": "integer"}),
        outputs={"n": "{{ steps.a.output.sum }}"},
        user=world["designer"],
    )
    return ws


@pytest.fixture
def c(world, ws):
    user = world["designer"]
    yield token_client(user, ws)
    del user._token


@pytest.fixture
def run(ws, world):
    v = publish(
        ws,
        "pour-chaque",
        [
            node(
                "each",
                "foreach",
                workflow="incremente",
                items="inputs.l",
                item_input="n",
                max_iterations=5,
                concurrency=2,
            )
        ],
        [],
        inputs=schema(["l"], l={"type": "array", "items": {"type": "integer"}}),
        user=world["designer"],
    )
    return drain(launch(ws, v, world["designer"], {"l": [1, 2, 3]}), max_rounds=300)


def test_a_loop_step_lists_its_iterations_with_status_and_duration(run, c):
    _, out = call(
        c, "get_run", {"run_id": str(run.id), "step": "each"}
    )  # une étape : la liste complète de ses itérations
    each = out["steps"][0]
    assert [i["index"] for i in each["iterations"]] == [0, 1, 2]
    assert all(
        i["status"] == "succeeded" and i["duration_seconds"] is not None and i["run_id"] for i in each["iterations"]
    )
    _, full = call(c, "get_run", {"run_id": str(run.id), "summary": False})
    assert len(next(s for s in full["steps"] if s["step"] == "each")["iterations"]) == 3


def test_the_short_read_of_a_loop_says_how_far_it_got_without_opening_the_children(run, c):
    _, short = call(c, "get_run", {"run_id": str(run.id)})
    each = next(s for s in short["steps"] if s["step"] == "each")
    assert each["iterations"]["done"] == 3 and each["iterations"]["failed"] == 0 and each["iterations"]["running"] == []
    assert each["iterations"]["total"] == 3
    from runs.models import WorkflowRun

    kid = run.steps.get(node_id="each").child_runs.order_by("child_index").last()
    WorkflowRun.objects.filter(pk=kid.pk).update(status="running", finished_at=None)
    _, mid = call(c, "get_run", {"run_id": str(run.id)})
    it = next(s for s in mid["steps"] if s["step"] == "each")["iterations"]
    assert (
        it["done"] == 2
        and [r["index"] for r in it["running"]] == [kid.child_index]
        and it["running"][0]["run_id"] == str(kid.id)
    )


def test_an_iteration_opens_with_its_own_steps_and_points_to_its_parent(run, c):
    _, out = call(c, "get_run", {"run_id": str(run.id), "step": "each"})
    child = out["steps"][0]["iterations"][1]
    res, one = call(c, "get_run", {"run_id": child["run_id"]})
    assert res["isError"] is False and one["parent"] == {"run_id": str(run.id), "step": "each", "index": 1}
    assert [s["step"] for s in one["steps"]] == ["a"] and one["steps"][0]["duration_seconds"] is not None


def test_an_iteration_opens_only_in_its_own_workspace(run, ws, world):
    from workflows.mcp_design_runs import _run_or_child

    child = run.steps.get(node_id="each").child_runs.first()
    assert _run_or_child(ws, world["designer"], child.id) is not None
    assert _run_or_child(world["ws_b"], world["designer"], child.id) is None  # un autre espace : fermé, comme la racine


def test_a_refusal_says_who_refused_and_why_and_get_run_shows_it_without_digging(ws, world, c):
    approver = make_user("anna", ws, Role.APPROVER)
    v = publish(ws, "refus", [node("ap", "approval", title="Valider")], [], user=world["designer"])
    run = drain(launch(ws, v, world["designer"]), until=lambda r: Approval.objects.exists())
    engine.decide_approval(Approval.objects.get().pk, approver, False, "montant trop élevé")
    run = drain(run)
    assert run.status == "failed"
    _, out = call(c, "get_run", {"run_id": str(run.id)})
    assert out["error_code"] == "APPROVAL_REJECTED" and out["error"].endswith("Refusée par anna : montant trop élevé")
    _, short = call(c, "get_run", {"run_id": str(run.id), "summary": True})
    assert short["failed_steps"] == [
        {"step": "ap", "code": "APPROVAL_REJECTED", "error": "Refusée par anna : montant trop élevé"}
    ]
