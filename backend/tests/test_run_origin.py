"""Exécutions planifiées : le filtre « origin » et l'indicateur « scheduled » de la liste (ne pas noyer les lancements humains)."""

from runs.models import WorkflowRun
from tests.conftest import client_for
from tests.wf_helpers import launch, node, publish

URL = "/api/v1/workspaces/team-a/workflow-runs/"


def make_runs(ws, world):
    user = world["designer"]
    v = publish(ws, "w", [node("a", "action", action="echo", inputs={"value": "x"})], [], user=user)
    manual = launch(ws, v, user)
    sched = launch(ws, v, user)
    WorkflowRun.objects.filter(pk=sched.pk).update(idempotency_key="sched-12-2026-12-16T20:00:00+00:00")
    hook = launch(ws, v, user)
    WorkflowRun.objects.filter(pk=hook.pk).update(idempotency_key="hook-3-abc")
    return user, manual, sched, hook


def ids(resp):
    body = resp.json()
    return {r["id"] for r in (body["results"] if isinstance(body, dict) else body)}


def test_origin_filter_separates_scheduled_runs_from_the_others(ws, world):
    user, manual, sched, hook = make_runs(ws, world)
    c = client_for(user)
    assert ids(c.get(URL)) == {str(manual.id), str(sched.id), str(hook.id)}  # sans filtre : tout
    assert ids(c.get(URL + "?origin=scheduled")) == {str(sched.id)}
    assert ids(c.get(URL + "?origin=unscheduled")) == {str(manual.id), str(hook.id)}  # webhook et main restent visibles
    assert ids(c.get(URL + "?origin=n-importe-quoi")) == {
        str(manual.id),
        str(sched.id),
        str(hook.id),
    }  # valeur inconnue : ignorée


def test_the_list_flags_scheduled_runs(ws, world):
    user, manual, sched, _ = make_runs(ws, world)
    body = client_for(user).get(URL).json()
    rows = {r["id"]: r for r in (body["results"] if isinstance(body, dict) else body)}
    assert rows[str(sched.id)]["scheduled"] is True
    assert rows[str(manual.id)]["scheduled"] is False


def test_the_csv_export_follows_the_origin_filter(ws, world):
    user, manual, sched, _ = make_runs(ws, world)
    csv = client_for(user).get(URL + "export/?origin=scheduled").content.decode()
    assert str(sched.id) in csv and str(manual.id) not in csv
