"""Profondeur maximale des sous-workflows : réglage par espace (5 par défaut), appliqué par le moteur."""

import pytest

from audit.models import AuditEvent
from tenancy.models import Role
from tests.conftest import client_for, make_user
from tests.wf_helpers import drain, launch, node, publish


def chain(ws, user, levels):
    """`levels` workflows qui s'appellent en cascade ; renvoie la version du premier."""
    publish(ws, "c0", [node("w", action="echo", inputs={"value": "x"})], [], user=user)
    for i in range(1, levels + 1):
        v = publish(ws, f"c{i}", [node("s", "subworkflow", workflow=f"c{i - 1}")], [], user=user)
    return v


def test_the_default_limit_is_five_and_the_sixth_level_fails(ws, world):
    user = world["designer"]
    assert ws.max_subworkflow_depth == 5
    ok = drain(launch(ws, chain(ws, user, 5), user), max_rounds=400)
    assert ok.status == "succeeded"
    six = publish(ws, "c6", [node("s", "subworkflow", workflow="c5")], [], user=user)
    too_deep = drain(launch(ws, six, user), max_rounds=400)
    assert too_deep.status == "failed"


def test_a_lower_limit_stops_earlier_and_a_higher_one_lets_deeper_chains_run(ws, world):
    user = world["designer"]
    top = chain(ws, user, 3)
    ws.max_subworkflow_depth = 2
    ws.save()
    cut = drain(launch(ws, top, user), max_rounds=400)
    assert cut.status == "failed"
    ws.max_subworkflow_depth = 3
    ws.save()
    assert drain(launch(ws, top, user), max_rounds=400).status == "succeeded"


def test_the_error_names_the_limit_of_the_space(ws, world):
    from runs.models import StepRun

    user = world["designer"]
    ws.max_subworkflow_depth = 1
    ws.save()
    drain(launch(ws, chain(ws, user, 2), user), max_rounds=400)
    err = StepRun.objects.filter(error__code="DEPTH_EXCEEDED").first()
    assert err is not None and "(1)" in err.error["message"]


@pytest.mark.parametrize("bad", [0, 101, -1, "5", None, True, 2.5])
def test_the_setting_refuses_values_out_of_bounds(ws, world, bad):
    c = client_for(make_user("ada", ws, Role.ADMIN))
    r = c.put(f"/api/v1/workspaces/{ws.slug}/ops/subworkflow-depth/", {"max_subworkflow_depth": bad}, format="json")
    assert r.status_code == 400
    ws.refresh_from_db()
    assert ws.max_subworkflow_depth == 5


def test_an_administrator_reads_and_changes_it_and_the_change_is_audited(ws, world):
    c = client_for(make_user("ada", ws, Role.ADMIN))
    url = f"/api/v1/workspaces/{ws.slug}/ops/subworkflow-depth/"
    assert c.get(url).json() == {"max_subworkflow_depth": 5, "ceiling": 100}
    assert c.put(url, {"max_subworkflow_depth": 8}, format="json").json()["max_subworkflow_depth"] == 8
    ws.refresh_from_db()
    assert ws.max_subworkflow_depth == 8
    ev = AuditEvent.objects.get(action="workspace.subworkflow_depth")
    assert ev.actor.username == "ada"


def test_only_an_administrator_may_change_it(ws, world):
    url = f"/api/v1/workspaces/{ws.slug}/ops/subworkflow-depth/"
    c = client_for(world["designer"])
    assert c.get(url).status_code == 403
    assert c.put(url, {"max_subworkflow_depth": 9}, format="json").status_code == 403


@pytest.mark.parametrize("good", [1, 100])
def test_the_bounds_themselves_are_accepted(ws, good):
    c = client_for(make_user("ada", ws, Role.ADMIN))
    r = c.put(f"/api/v1/workspaces/{ws.slug}/ops/subworkflow-depth/", {"max_subworkflow_depth": good}, format="json")
    assert r.status_code == 200 and r.json()["max_subworkflow_depth"] == good
