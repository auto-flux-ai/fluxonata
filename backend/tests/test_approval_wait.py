"""Combien de temps un workflow a attendu une approbation : lisible dans les étapes de l'exécution (API) et par get_run (assistant)."""

from datetime import timedelta

from django.utils import timezone

from runs.models import Approval, StepRun
from tests.conftest import client_for
from tests.test_mcp_design_write import call as mcp_call
from tests.wf_helpers import approval_group, drain, launch, node, publish


def waiting_run(ws, world):
    user = world["designer"]
    v = publish(ws, "w", [node("ap", "approval", title="Valider")], [], user=user)
    run = drain(launch(ws, v, user), until=lambda r: Approval.objects.exists())
    return user, run, Approval.objects.get()


def step(user, run):
    rows = client_for(user).get(f"/api/v1/workspaces/team-a/workflow-runs/{run.id}/").json()["steps"]
    return next(s for s in rows if s["node_id"] == "ap")


def test_a_pending_approval_reports_how_long_it_has_been_waiting(ws, world):
    user, run, ap = waiting_run(ws, world)
    Approval.objects.filter(pk=ap.pk).update(created_at=timezone.now() - timedelta(hours=2, minutes=5))
    wait = step(user, run)["approval_wait"]
    assert wait["status"] == "pending" and wait["decided_at"] is None and wait["decided_by"] is None
    assert 7500 <= wait["seconds"] <= 7510


def test_a_decided_approval_keeps_the_time_it_took_and_who_decided(ws, world):
    user, run, ap = waiting_run(ws, world)
    created = timezone.now() - timedelta(minutes=30)
    Approval.objects.filter(pk=ap.pk).update(created_at=created)
    from runs import engine

    engine.decide_approval(ap.pk, _approver(ws), True, "ok")
    wait = step(user, run)["approval_wait"]
    assert wait["status"] == "approved" and wait["decided_by"] and 1799 <= wait["seconds"] <= 1805
    first = wait["seconds"]
    assert step(user, run)["approval_wait"]["seconds"] == first  # figée : elle ne court plus après la décision


def test_a_step_without_approval_has_no_wait(ws, world):
    user = world["designer"]
    v = publish(ws, "n", [node("ap", action="echo", inputs={"value": "x"})], [], user=user)
    run = drain(launch(ws, v, user))
    assert step(user, run)["approval_wait"] is None


def _approver(ws):
    from tenancy.models import Role
    from tests.conftest import make_user

    claire = make_user("claire", ws, Role.APPROVER)
    approval_group(ws)
    return claire


def test_the_assistant_reads_the_wait_in_get_run(ws, world):
    user, run, ap = waiting_run(ws, world)
    Approval.objects.filter(pk=ap.pk).update(created_at=timezone.now() - timedelta(minutes=10))
    _, out = mcp_call(client_for(user), "get_run", {"run_id": str(run.id)})
    row = next(s for s in out["steps"] if s["step"] == "ap")
    assert row["approval_wait"]["status"] == "pending" and 599 <= row["approval_wait"]["seconds"] <= 610
    assert StepRun.objects.filter(pk=ap.step_run_id).exists()
