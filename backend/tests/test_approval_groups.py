"""Groupes d'approbation : chaque étape d'approbation désigne un groupe de l'espace ; seuls ses membres, qui ont aussi un rôle
permettant d'approuver, décident (contrôlé côté serveur)."""

import pytest
from rest_framework.exceptions import PermissionDenied

from runs import engine
from runs.models import Approval
from tenancy.models import Role, UserGroup
from tests.conftest import client_for, make_user
from tests.test_mcp_design_write import call
from tests.wf_helpers import drain, launch, node, publish
from workflows.validation import validate_graph

BASE = "/api/v1/workspaces/team-a"


def group_with(ws, name, *people):
    g = UserGroup.objects.create(workspace=ws, name=name)
    g.members.add(*people)
    return g


def graph(**fields):
    return {
        "inputs": {"type": "object", "properties": {}},
        "nodes": [node("ap", "approval", title="Valider", **fields)],
        "edges": [],
    }


def codes(ws, **fields):
    return {i["code"] for i in validate_graph(graph(**fields), ws) if i["level"] == "error"}


def pending(ws, world, group="finance"):
    user = world["designer"]
    v = publish(ws, "w", [node("ap", "approval", title="Valider", group=group)], [], user=user)
    drain(launch(ws, v, user), until=lambda r: Approval.objects.exists())
    return Approval.objects.get()


def test_an_approval_step_needs_an_existing_group_with_somebody_who_can_approve(ws):
    claire = make_user("claire", ws, Role.APPROVER)
    bob = make_user("bob", ws, Role.VIEWER)
    group_with(ws, "finance", claire)
    group_with(ws, "lecteurs", bob)
    group_with(ws, "vide")
    assert codes(ws) == {"missing_approval_group"}
    assert codes(ws, group="  ") == {"missing_approval_group"}
    assert codes(ws, group="inconnu") == {"unknown_approval_group"}
    assert codes(ws, group="vide") == {"empty_approval_group"}
    assert codes(ws, group="lecteurs") == {"empty_approval_group"}  # membre du groupe mais sans rôle d'approbation
    assert codes(ws, group="finance") == set()


def test_the_request_remembers_its_group_and_only_its_members_decide(ws, world):
    claire = make_user("claire", ws, Role.APPROVER)
    paul = make_user("paul", ws, Role.APPROVER)  # approbateur de l'espace, mais pas du groupe
    group_with(ws, "finance", claire)
    ap = pending(ws, world)
    assert ap.group_name == "finance" and ap.group is not None
    with pytest.raises(PermissionDenied, match="réservée au groupe « finance »"):
        engine.decide_approval(ap.pk, paul, True)
    assert Approval.objects.get().status == "pending"
    assert engine.decide_approval(ap.pk, claire, True).status == "approved"


def test_the_group_never_widens_the_rights_the_role_gives(ws, world):
    bob = make_user("bob", ws, Role.VIEWER)
    claire = make_user("claire", ws, Role.APPROVER)
    group_with(ws, "finance", claire)
    ap = pending(ws, world)
    UserGroup.objects.get(name="finance").members.add(
        bob
    )  # ajouté au groupe APRÈS : son rôle ne permet toujours pas d'approuver
    with pytest.raises(PermissionDenied, match="droit d'approuver"):
        engine.decide_approval(ap.pk, bob, True)


def test_the_api_says_who_may_decide_and_why_not(ws, world):
    claire = make_user("claire", ws, Role.APPROVER)
    paul = make_user("paul", ws, Role.APPROVER)
    group_with(ws, "finance", claire)
    ap = pending(ws, world)
    row = client_for(paul).get(f"{BASE}/approvals/").json()["results"][0]
    assert row["group_name"] == "finance" and row["can_decide"] is False and row["blocked_by"] == "group"
    assert (
        client_for(paul).post(f"{BASE}/approvals/{ap.pk}/decide/", {"approve": True}, format="json").status_code == 403
    )
    mine = client_for(claire).get(f"{BASE}/approvals/").json()["results"][0]
    assert mine["can_decide"] is True and mine["blocked_by"] is None
    assert (
        client_for(claire).post(f"{BASE}/approvals/{ap.pk}/decide/", {"approve": True}, format="json").status_code
        == 200
    )


def test_a_request_from_before_the_groups_keeps_the_original_rule(ws, world):
    claire = make_user("claire", ws, Role.APPROVER)
    group_with(ws, "finance", make_user("paul", ws, Role.APPROVER))
    ap = pending(ws, world)
    Approval.objects.filter(pk=ap.pk).update(group=None, group_name="")  # une demande créée avant les groupes
    assert engine.decide_approval(ap.pk, claire, True).status == "approved"


def test_a_group_that_vanished_opens_the_request_to_nobody_and_cannot_be_deleted_while_requests_wait(ws, world):
    claire = make_user("claire", ws, Role.APPROVER)
    admin = make_user("ada", ws, Role.ADMIN)
    g = group_with(ws, "finance", claire)
    ap = pending(ws, world)
    r = client_for(admin).delete(f"{BASE}/groups/{g.pk}/")
    assert r.status_code == 400 and UserGroup.objects.filter(pk=g.pk).exists()  # une demande l'attend
    UserGroup.objects.filter(pk=g.pk).delete()  # (suppression directe : le garde-fou de l'API ne la voit pas)
    with pytest.raises(PermissionDenied, match="réservée au groupe"):
        engine.decide_approval(ap.pk, claire, True)


def test_a_group_can_be_deleted_once_its_requests_are_decided(ws, world):
    claire = make_user("claire", ws, Role.APPROVER)
    admin = make_user("ada", ws, Role.ADMIN)
    g = group_with(ws, "finance", claire)
    engine.decide_approval(pending(ws, world).pk, claire, True)
    assert client_for(admin).delete(f"{BASE}/groups/{g.pk}/").status_code == 204


def test_the_editor_lists_the_groups_with_counts_and_no_names(ws, world):
    claire = make_user("claire", ws, Role.APPROVER)
    bob = make_user("bob", ws, Role.VIEWER)
    group_with(ws, "finance", claire, bob)
    res = client_for(world["designer"]).get(f"{BASE}/approval-groups/")
    assert res.status_code == 200
    assert res.json()["results"] == [{"name": "finance", "description": "", "approvers": 1}]
    assert "claire" not in res.content.decode()
    assert client_for(bob).get(f"{BASE}/approval-groups/").status_code == 403  # lecteur : pas d'édition


def test_the_assistant_lists_groups_without_names_and_cannot_create_one(ws, world):
    claire = make_user("claire", ws, Role.APPROVER)
    group_with(ws, "finance", claire)
    res, out = call(client_for(world["designer"]), "list_approval_groups", {})
    assert out["results"] == [{"name": "finance", "approvers": 1}] and "claire" not in str(res)
