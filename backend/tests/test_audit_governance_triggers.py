"""Audit de sécurité du 2026-12-04, actions 3 à 5 : gouvernance des sous-runs et de l'exécution directe, portée de l'Idempotency-Key,
propriétaire actif d'un déclencheur au moment du tir."""

import pytest
from rest_framework.test import APIClient

from audit.models import AuditEvent  # noqa: F401
from runs.engine import IdempotencyConflict
from tenancy import governance
from tenancy.models import ApiToken, Environment, Role
from tests.conftest import client_for, make_user
from tests.test_triggers import create_hook, post, signed
from tests.wf_helpers import drain, launch, make_action, node, publish
from triggers.owner import owner_may_run

BASE = "/api/v1/workspaces/team-a"


def promote(ws, version, requester):
    env = Environment.objects.get(workspace=ws, kind="prod")
    reviewer = make_user(f"rev-{version.workflow.slug}", ws, Role.APPROVER)
    promo = governance.request_promotion(version, env, requester, "prêt")
    governance.decide_promotion(promo.pk, reviewer, True, "ok")


@pytest.fixture
def tree(world):
    ws, designer = world["ws_a"], world["designer"]
    make_action(ws, "echo")
    child = publish(ws, "enfant", [node("a", action="echo", inputs={"value": "x"})], [], user=designer)
    parent = publish(ws, "parent", [node("sub", "subworkflow", workflow="enfant", version="latest")], [], user=designer)
    promote(ws, parent, designer)
    return ws, designer, parent, child


def test_an_unpromoted_child_workflow_is_refused_in_production(tree):
    ws, designer, parent, _ = tree
    run = launch(ws, parent, designer, env="prod")
    drain(run)
    step = run.steps.get(node_id="sub")
    assert step.status == "failed" and step.error["code"] == "GOVERNANCE_DENIED"
    assert "promue en production" in step.error["message"]


def test_a_promoted_child_workflow_runs_in_production_and_records_its_decision(tree):
    ws, designer, parent, child = tree
    promote(ws, child, designer)
    run = launch(ws, parent, designer, env="prod")
    drain(run)
    run.refresh_from_db()
    assert run.status == "succeeded"
    assert run.steps.get(node_id="sub").child_runs.get().definition["governance"]["trigger"] == "subworkflow"


def test_a_child_workflow_needs_no_promotion_outside_production(tree):
    ws, designer, parent, _ = tree
    run = launch(ws, parent, designer, env="test")
    drain(run)
    run.refresh_from_db()
    assert run.status == "succeeded"


def test_a_token_limited_to_test_cannot_run_an_action_directly_in_production(world):
    ws = world["ws_a"]
    make_action(ws, "echo")
    designer = world["designer"]
    made = client_for(designer).post(f"{BASE}/me/mcp-tokens/", {"name": "assistant", "hours": 1}, format="json")
    ApiToken.objects.filter(user=designer).update(environments=["test"], scopes=["view", "run", "edit"])
    token_client = APIClient()
    token_client.credentials(HTTP_AUTHORIZATION=f"Bearer {made.json()['token']}")
    body = {"action": "echo", "inputs": {"value": "x"}}
    refused = token_client.post(f"{BASE}/executions/", {**body, "environment": "prod"}, format="json")
    assert refused.status_code == 403 and "environnement" in refused.content.decode()
    allowed = token_client.post(f"{BASE}/executions/", {**body, "environment": "test"}, format="json")
    assert allowed.status_code != 403, allowed.content


def test_an_idempotency_key_is_never_replayed_for_another_workflow_or_caller(world):
    ws, designer = world["ws_a"], world["designer"]
    make_action(ws, "echo")
    one = publish(ws, "un", [node("a", action="echo", inputs={"value": "x"})], [], user=designer)
    two = publish(ws, "deux", [node("a", action="echo", inputs={"value": "x"})], [], user=designer)
    from runs import engine

    env = Environment.objects.get(workspace=ws, kind="test")
    args = {"workspace": ws, "environment": env, "inputs": {}, "idempotency_key": "k1"}
    run, created = engine.start_run(workflow_version=one, user=designer, **args)
    again, created_again = engine.start_run(workflow_version=one, user=designer, **args)
    assert created and not created_again and again.pk == run.pk  # le vrai rejeu fonctionne
    with pytest.raises(IdempotencyConflict):
        engine.start_run(workflow_version=two, user=designer, **args)
    with pytest.raises(IdempotencyConflict):
        engine.start_run(
            workflow_version=one, user=world["viewer"] if "viewer" in world else make_user("tiers", ws), **args
        )


def test_a_webhook_of_a_deactivated_owner_is_refused_uniformly(world):
    make_action(world["ws_a"], "echo")
    publish(world["ws_a"], "wf1", [node("a", action="echo", inputs={"value": "x"})], [], user=world["designer"])
    hook = create_hook(world)
    raw, headers = signed(hook["secret"], {}, delivery="d1")
    assert post(hook, raw, headers).status_code in (200, 202)
    world["designer"].is_active = False
    world["designer"].save()
    raw, headers = signed(hook["secret"], {"v": "autre"}, delivery="d2")
    assert post(hook, raw, headers).status_code == 401


def test_owner_may_run_requires_an_active_member_able_to_run(world):
    ws = world["ws_a"]
    wf = publish(ws, "wfx", [], [], user=world["designer"]).workflow
    assert owner_may_run(world["designer"], ws, wf)
    assert not owner_may_run(None, ws, wf)
    reader = make_user("lecteur", ws, Role.VIEWER)
    assert not owner_may_run(reader, ws, wf)
    stranger = make_user("etranger")
    assert not owner_may_run(stranger, ws, wf)
