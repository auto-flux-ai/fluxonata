"""Gestionnaire d'erreurs global : une violation d'unicité (course entre un contrôle « existe déjà » et l'insertion) devient un 409, pas un 500.

Mesure d'origine : au test de charge du 2026-12-13, 8 créations simultanées sur 40 du même identifiant répondaient 500 ; l'audit a trouvé
21 vues avec le même schéma, aucune ne rattrapant l'IntegrityError.
"""

import pytest
from django.db import IntegrityError, connection, transaction
from rest_framework.test import APIClient

from catalog.models import Inventory
from tests.conftest import client_for
from workflows.models import Workflow


def _race_blind(monkeypatch, model):
    """Le contrôle « existe déjà » de la vue ignore la création concurrente (une seule fois) ; la contrainte de base tranche."""
    from django.db.models.query import QuerySet

    real, blind = QuerySet.exists, {"left": 1}

    def exists(self):
        if self.model is model and blind["left"]:
            blind["left"] -= 1
            return False
        return real(self)

    monkeypatch.setattr(QuerySet, "exists", exists)


def test_a_unique_collision_in_a_view_without_its_own_handling_answers_409(world, monkeypatch):
    """Inventaire : la vue ne rattrape pas l'IntegrityError ; sans le gestionnaire global ce serait un 500."""
    ws = world["ws_a"]
    Inventory.objects.create(workspace=ws, slug="inv-course", name="premier", created_by=world["designer"])
    _race_blind(monkeypatch, Inventory)
    c = client_for(world["designer"])
    r = c.post(
        "/api/v1/workspaces/team-a/inventories/", {"slug": "inv-course", "name": "second", "hosts": []}, format="json"
    )
    assert r.status_code == 409, r.content
    body = r.json()["error"]
    assert body["code"] == "unique_conflict" and "existe déjà" in body["message"]
    assert "uniq_inventory_slug" not in r.content.decode()  # le nom de la contrainte n'est pas divulgué
    assert Inventory.objects.filter(workspace=ws, slug="inv-course").count() == 1


def test_the_handler_only_translates_unique_violations(db):
    """Non-déclenchement : une autre erreur d'intégrité (clé étrangère) n'est pas masquée en 409."""
    from fluxonata.errors import exception_handler

    with pytest.raises(IntegrityError) as info, transaction.atomic():
        with connection.cursor() as cur:
            cur.execute("INSERT INTO workflows_workflow (workspace_id, slug, name) VALUES (-1, 'x', 'x')")
    assert exception_handler(info.value, {}) is None or exception_handler(info.value, {}).status_code != 409


def test_a_unique_violation_outside_a_request_context_still_answers_409(world):
    """Limite : le gestionnaire n'exige pas de requête dans le contexte (tâches, appels internes)."""
    from fluxonata.errors import exception_handler

    ws = world["ws_a"]
    Workflow.objects.create(workspace=ws, owner=world["designer"], slug="dup", name="a")
    with pytest.raises(IntegrityError) as info, transaction.atomic():
        Workflow.objects.create(workspace=ws, owner=world["designer"], slug="dup", name="b")
    assert exception_handler(info.value, {}).status_code == 409


def test_other_api_errors_keep_their_shape(world):
    """Non-régression : le format {"error": {code, message, details}} des autres erreurs est inchangé."""
    r = APIClient().get("/api/v1/workspaces/team-a/workflows/")
    assert r.status_code in (401, 403) and set(r.json()["error"]) == {"code", "message", "details"}
