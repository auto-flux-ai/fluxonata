"""Courses « vérifier puis créer » : la base tranche, la perdante reçoit le même refus clair que si elle était arrivée après (jamais un 500).

La vérification préalable des vues est aveuglée une fois pour reproduire deux demandes qui l'ont passée en même temps."""

import pytest
from django.db import IntegrityError, transaction
from django.db.models.query import QuerySet
from rest_framework.exceptions import ValidationError

from ai.models import AiEvalRun, AiProvider
from tenancy import governance
from tenancy.models import Environment, Promotion, Role
from tests.conftest import client_for, make_user
from tests.wf_helpers import make_action, node, publish
from workflows.models import GitJob, GitRepo

BASE = "/api/v1/workspaces/team-a"


def blind_first_check(monkeypatch, model):
    """Le premier `exists()` sur ce modèle répond « personne » alors qu'une demande concurrente vient de s'inscrire ; les suivants sont vrais."""
    real = QuerySet.exists
    calls = []

    def exists(self):
        if self.model is not model:
            return real(self)
        calls.append(1)
        return False if len(calls) == 1 else real(self)

    monkeypatch.setattr(QuerySet, "exists", exists)


# ------------------------------------------------------------------------------------------------ évaluations IA
@pytest.fixture
def admin(world):
    ws = world["ws_a"]
    AiProvider.objects.create(workspace=ws, name="faux", kind="fake", model="fake-1")
    return client_for(make_user("ada-admin", ws, Role.ADMIN)), ws


def test_a_concurrent_second_evaluation_is_refused_cleanly(admin, monkeypatch):
    c, ws = admin
    blind_first_check(monkeypatch, AiEvalRun)
    AiEvalRun.objects.create(workspace=ws, provider="faux", suite="search", status="running")
    r = c.post(f"{BASE}/ai/evals/", {"provider": "faux", "suite": "search"}, format="json")
    assert r.status_code == 400 and "déjà en cours" in str(r.json())
    assert AiEvalRun.objects.filter(workspace=ws).count() == 1


def test_the_database_itself_refuses_two_active_evaluations_but_allows_finished_ones(admin):
    _, ws = admin
    AiEvalRun.objects.create(workspace=ws, provider="faux", suite="search", status="done")
    AiEvalRun.objects.create(workspace=ws, provider="faux", suite="search", status="failed")
    AiEvalRun.objects.create(workspace=ws, provider="faux", suite="search", status="queued")
    with pytest.raises(IntegrityError), transaction.atomic():
        AiEvalRun.objects.create(workspace=ws, provider="faux", suite="search", status="running")


def test_another_workspace_can_evaluate_at_the_same_time(admin, world):
    _, ws = admin
    AiEvalRun.objects.create(workspace=ws, provider="faux", suite="search", status="running")
    AiEvalRun.objects.create(workspace=world["ws_b"], provider="faux", suite="search", status="running")


# ----------------------------------------------------------------------------------------------- opérations Git
@pytest.fixture
def git_ws(world):
    ws = world["ws_a"]
    GitRepo.objects.create(workspace=ws, provider="github", repo="o/r", connection="forge")
    return client_for(make_user("ada-admin", ws, Role.ADMIN)), ws


def test_a_concurrent_second_git_operation_is_refused_cleanly(git_ws, monkeypatch):
    c, ws = git_ws
    blind_first_check(monkeypatch, GitJob)
    GitJob.objects.create(workspace=ws, kind="push", status="queued")
    r = c.post(f"{BASE}/git/jobs/", {"kind": "check"}, format="json")
    assert r.status_code == 400 and "déjà en cours" in str(r.json())
    assert GitJob.objects.filter(workspace=ws).count() == 1


def test_the_database_itself_refuses_two_active_git_jobs_but_allows_finished_ones(git_ws):
    _, ws = git_ws
    GitJob.objects.create(workspace=ws, kind="push", status="done")
    GitJob.objects.create(workspace=ws, kind="push", status="failed")
    GitJob.objects.create(workspace=ws, kind="push", status="running")
    with pytest.raises(IntegrityError), transaction.atomic():
        GitJob.objects.create(workspace=ws, kind="check", status="queued")


def test_a_git_error_that_is_not_a_collision_is_not_hidden(git_ws, monkeypatch):
    c, _ = git_ws

    def boom(*a, **k):
        raise IntegrityError("not null violation")

    monkeypatch.setattr(GitJob.objects, "create", boom)
    with pytest.raises(IntegrityError):
        c.post(f"{BASE}/git/jobs/", {"kind": "check"}, format="json")


# ------------------------------------------------------------------------------------------------- promotions
@pytest.fixture
def version(world):
    ws = world["ws_a"]
    make_action(ws, "echo")
    v = publish(ws, "gov", [node("a", action="echo", inputs={"value": "x"})], [], user=world["designer"])
    return ws, v, Environment.objects.get(workspace=ws, kind="prod")


def test_a_concurrent_second_promotion_request_is_refused_cleanly(version, world, monkeypatch):
    ws, v, prod = version
    blind_first_check(monkeypatch, Promotion)
    Promotion.objects.create(workspace=ws, workflow_version=v, environment=prod, status="requested")
    with pytest.raises(ValidationError, match="déjà en attente"):
        governance.request_promotion(v, prod, world["designer"])
    assert Promotion.objects.filter(workflow_version=v, environment=prod).count() == 1


def test_a_rejected_promotion_can_be_requested_again_but_never_two_live_ones(version, world):
    ws, v, prod = version
    Promotion.objects.create(workspace=ws, workflow_version=v, environment=prod, status="rejected")
    again = governance.request_promotion(v, prod, world["designer"])
    assert again.status == "requested"
    with pytest.raises(IntegrityError), transaction.atomic():
        Promotion.objects.create(workspace=ws, workflow_version=v, environment=prod, status="approved")


# ------------------------------------------------------------------------------------- migrations sur des doublons
@pytest.mark.django_db(transaction=True)
def test_the_migrations_keep_one_live_row_and_close_the_duplicates_already_stored(world):
    from django.db import connection
    from django.db.migrations.executor import MigrationExecutor

    ws = world["ws_a"]
    make_action(ws, "echo")
    v = publish(ws, "dup", [node("a", action="echo", inputs={"value": "x"})], [], user=world["designer"])
    prod = Environment.objects.get(workspace=ws, kind="prod")
    before = [("ai", "0009_proposed_status"), ("workflows", "0020_mcp_tool_usage"), ("tenancy", "0022_platform_option")]
    after = [
        ("ai", "0010_one_active_eval_run"),
        ("workflows", "0021_one_active_git_job"),
        ("tenancy", "0023_one_live_promotion"),
    ]
    executor = MigrationExecutor(connection)
    executor.migrate(
        before
    )  # les contraintes n'existent plus : les doublons sont possibles, comme dans une base ancienne
    try:
        runs = [
            AiEvalRun.objects.create(workspace=ws, provider="f", suite="search", status="running") for _ in range(2)
        ]
        jobs = [GitJob.objects.create(workspace=ws, kind="push", status="queued") for _ in range(2)]
        req = Promotion.objects.create(workspace=ws, workflow_version=v, environment=prod, status="requested")
        app = Promotion.objects.create(workspace=ws, workflow_version=v, environment=prod, status="approved")
        MigrationExecutor(connection).migrate(after)
        assert [AiEvalRun.objects.get(pk=r.pk).status for r in runs] == ["running", "failed"]
        assert [GitJob.objects.get(pk=j.pk).status for j in jobs] == ["queued", "failed"]
        assert Promotion.objects.get(pk=app.pk).status == "approved"  # l'approuvée est celle qui compte
        rejected = Promotion.objects.get(pk=req.pk)
        assert rejected.status == "rejected" and "Doublon" in rejected.comment
    finally:
        MigrationExecutor(connection).migrate(MigrationExecutor(connection).loader.graph.leaf_nodes())
