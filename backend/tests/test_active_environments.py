"""Environnements ouverts sur un serveur (Plate-forme → Environnements) : un serveur de production n'en garde qu'un, sans toucher à un fichier."""

import pytest

from audit.models import AuditEvent
from runs.models import WorkflowRun
from tenancy.models import (
    ACTIVE_ENVIRONMENTS_KEY,
    Environment,
    PlatformOption,
    active_environment_kinds,
    reset_active_environments_cache,
)
from tests.conftest import client_for, make_user
from tests.wf_helpers import launch, node, publish, schema

RUNS = "/api/v1/workspaces/team-a/workflow-runs/"
API = "/api/v1/platform/environments/"


def kinds_of_me(user):
    me = client_for(user).get("/api/v1/auth/me/").json()
    return [e["kind"] for w in me["workspaces"] if w["slug"] == "team-a" for e in w["environments"]]


def open_only(*kinds):
    PlatformOption.objects.update_or_create(key=ACTIVE_ENVIRONMENTS_KEY, defaults={"value": {"kinds": list(kinds)}})
    reset_active_environments_cache()


@pytest.fixture
def wf(ws, world):
    return publish(
        ws, "w", [node("a", action="echo", inputs={"value": "x"})], [], inputs=schema(), user=world["designer"]
    )


@pytest.fixture
def root(db):
    u = make_user("root")
    u.is_superuser = True
    u.save()
    return u


@pytest.mark.parametrize(
    "value, expected",
    [
        ({"kinds": ["dev", "test", "prod"]}, ("dev", "test", "prod")),
        ({"kinds": ["prod"]}, ("prod",)),
        ({"kinds": [" PROD ", "test"]}, ("test", "prod")),
        ({"kinds": []}, ("dev", "test", "prod")),
        ({"kinds": ["inconnu"]}, ("dev", "test", "prod")),  # jamais un serveur sans aucun environnement
        ({}, ("dev", "test", "prod")),
    ],
)
def test_the_option_is_read_leniently(db, value, expected):
    PlatformOption.objects.create(key=ACTIVE_ENVIRONMENTS_KEY, value=value)
    assert active_environment_kinds() == expected


def test_without_any_option_every_environment_is_offered(world):
    assert kinds_of_me(world["designer"]) == ["prod", "test"]


def test_a_production_server_offers_only_production(world):
    open_only("prod")
    assert kinds_of_me(world["designer"]) == ["prod"]
    assert Environment.objects.filter(workspace=world["ws_a"]).count() == 1
    assert Environment.all_objects.filter(workspace=world["ws_a"]).count() == 2  # les lignes existent toujours


def test_a_disabled_environment_cannot_start_a_run_but_the_active_one_can(ws, world, wf):
    open_only("test")
    c = client_for(world["designer"])
    refused = c.post(
        "/api/v1/workspaces/team-a/workflows/w/runs/", {"environment": "prod", "inputs": {}}, format="json"
    )
    assert refused.status_code == 400 and "indisponible" in str(refused.json())
    ok = c.post("/api/v1/workspaces/team-a/workflows/w/runs/", {"environment": "test", "inputs": {}}, format="json")
    assert ok.status_code in (200, 202)


def test_the_history_of_a_disabled_environment_stays_readable(ws, world, wf):
    run = launch(ws, wf, world["designer"], env="test")  # fait quand « test » était ouvert
    open_only("prod")
    c = client_for(world["designer"])
    assert str(run.pk) in [r["id"] for r in c.get(RUNS).json()["results"]]
    detail = c.get(f"{RUNS}{run.pk}/")
    assert detail.status_code == 200 and detail.json()["environment"] == "test"
    assert WorkflowRun.objects.get(pk=run.pk).environment.kind == "test"


def test_the_platform_administrator_sets_it_from_the_interface_and_it_is_audited(root, world):
    c = client_for(root)
    rows = {r["kind"]: r for r in c.get(API).json()["results"]}
    assert all(r["active"] for r in rows.values()) and set(rows) == {"dev", "test", "prod"}
    out = c.put(API, {"active": ["prod"]}, format="json")
    assert out.status_code == 200 and [r["kind"] for r in out.json()["results"] if r["active"]] == ["prod"]
    assert active_environment_kinds() == ("prod",) and kinds_of_me(world["designer"]) == ["prod"]
    assert AuditEvent.objects.filter(action="platform.environments_set").count() == 1
    assert c.put(API, {"active": ["dev", "test", "prod"]}, format="json").status_code == 200  # on peut rouvrir


def test_at_least_one_environment_stays_open_and_bad_values_are_refused(root):
    c = client_for(root)
    for bad in ([], ["inconnu"], "prod", None, ["prod", "nope"]):
        assert c.put(API, {"active": bad}, format="json").status_code == 400
    assert active_environment_kinds() == ("dev", "test", "prod")


def test_an_environment_with_runs_in_progress_cannot_be_closed(ws, world, wf, root):
    run = launch(ws, wf, world["designer"], env="test")  # en attente : pas encore terminée
    assert run.status in ("queued", "running")
    r = client_for(root).put(API, {"active": ["prod"]}, format="json")
    assert r.status_code == 400 and "en cours" in str(r.json())
    assert active_environment_kinds() == ("dev", "test", "prod")


def test_only_platform_administrators_may_change_it(world):
    for user in (world["designer"], world["viewer"]):
        c = client_for(user)
        assert c.get(API).status_code == 403 and c.put(API, {"active": ["prod"]}, format="json").status_code == 403
