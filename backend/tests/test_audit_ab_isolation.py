"""Audit de sécurité du 2026-12-04 : parcours de bout en bout entre deux espaces fictifs A (team-a) et B (team-b).

Un compte « Catalogue » (le rôle du portail) limité à A lance un workflow de A ; l'exécution réelle (worker local, sous-processus)
aboutit et ses résultats lui sont accessibles. Les ressources de B (workflow, exécution, connexion, marqueurs fictifs) restent
inaccessibles par les points d'entrée normaux : portail, API générique, MCP, sous-workflows, secrets. Chaque refus est doublé de son
cas autorisé, pour qu'un refus généralisé ne passe pas pour une preuve.
"""

import json

import pytest

from runs.models import WorkflowRun
from tenancy.models import Role
from tests.conftest import client_for, make_user
from tests.wf_helpers import drain, launch, make_action, node, publish, schema
from vault.models import Connection, Secret
from workflows.models import Workflow, WorkflowVersion
from workflows.validation import validate

A, B = "/api/v1/workspaces/team-a", "/api/v1/workspaces/team-b"
MARK_A, MARK_B = "MARQUEUR-FICTIF-A-7731", "MARQUEUR-FICTIF-B-9942"
SECRET_A, SECRET_B = "secret-fictif-A-" + "a" * 8, "secret-fictif-B-" + "b" * 20
INPUTS = {"type": "object", "properties": {"sujet": {"type": "string"}}, "required": []}
SECRET_SRC = "import os\ndef run(i):\n    return {'len': len(os.environ['API_TOKEN'])}\n"


def text(data):
    return json.dumps(data, default=str)


def offer(ws, slug, marker, user, **extra):
    publish(
        ws,
        slug,
        [node("e", action="echo", inputs={"value": marker})],
        [],
        inputs=INPUTS,
        outputs={"message": "{{ steps.e.output.value }}"},
        user=user,
    )
    Workflow.objects.filter(workspace=ws, slug=slug).update(in_catalog=True, **extra)


def connection(ws, secret):
    s = Secret(workspace=ws, name="svc-secret")
    s.set_value(secret)
    s.save()
    Connection.objects.create(workspace=ws, name="svc", label="svc", secret=s)


@pytest.fixture
def ab(world, settings):
    settings.ORCH_MCP_WAIT_SECONDS = 0.1
    a, b = world["ws_a"], world["ws_b"]
    for ws in (a, b):
        make_action(ws, "echo")
    admin_a, admin_b = make_user("ada", a, Role.ADMIN), make_user("bea", b, Role.ADMIN)
    offer(a, "wf-a", MARK_A, world["designer"], mcp_exposed=True)
    offer(b, "wf-b", MARK_B, world["outsider"], mcp_exposed=True)
    offer(a, "partage", MARK_A, world["designer"])  # même slug dans les deux espaces, contenus différents
    offer(b, "partage", MARK_B, world["outsider"])
    portal_a, portal_b = make_user("cathy", a, Role.CATALOG), make_user("boris", b, Role.CATALOG)
    for admin, base, who, flows in (
        (admin_a, A, "cathy", ["wf-a", "partage"]),
        (admin_b, B, "boris", ["wf-b", "partage"]),
    ):
        made = client_for(admin).post(
            f"{base}/groups/", {"name": "Portail", "members": [who], "workflows": flows}, format="json"
        )
        assert made.status_code == 201, made.data
    return {**world, "cathy": client_for(portal_a), "boris": client_for(portal_b), "admin_a": client_for(admin_a)}


def launch_from_portal(client, base, slug):
    r = client.post(f"{base}/catalog/{slug}/runs/", {"environment": "test", "inputs": {"sujet": "x"}}, format="json")
    assert r.status_code == 202, r.content
    return r.data["id"]


def test_the_portal_account_of_a_runs_a_workflow_of_a_and_reads_its_own_results(ab):
    run_id = launch_from_portal(ab["cathy"], A, "wf-a")
    drain(run_id)
    assert WorkflowRun.objects.get(pk=run_id).status == "succeeded"
    detail = ab["cathy"].get(f"{A}/catalog-runs/{run_id}/")
    assert detail.status_code == 200 and detail.data["status"] == "succeeded"
    assert MARK_A in text(detail.data) and MARK_B not in text(detail.data)
    listing = ab["cathy"].get(f"{A}/catalog-runs/")
    assert [r["id"] for r in listing.data["results"]] == [run_id]
    # cas autorisé du catalogue : seul le workflow de A, même quand les deux espaces partagent un slug
    seen = ab["cathy"].get(f"{A}/catalog/")
    assert sorted(r["slug"] for r in seen.data["results"]) == ["partage", "wf-a"]
    assert MARK_B not in text(seen.data) and MARK_B not in text(ab["cathy"].get(f"{A}/catalog/partage/").data)


def test_nothing_of_b_is_reachable_from_the_portal_account_of_a(ab):
    b_run = launch_from_portal(ab["boris"], B, "wf-b")
    drain(b_run)
    # cas autorisé : le portail de B lit son exécution (marqueur de B présent)
    own = ab["boris"].get(f"{B}/catalog-runs/{b_run}/")
    assert own.status_code == 200 and MARK_B in text(own.data)
    # refus : l'espace de B, son workflow, son exécution (par l'espace de B puis par celui de A), tous sans marqueur de B
    for url in (
        f"{B}/catalog/",
        f"{B}/catalog/wf-b/",
        f"{B}/catalog-runs/",
        f"{B}/catalog-runs/{b_run}/",
        f"{A}/catalog/wf-b/",
        f"{A}/catalog-runs/{b_run}/",
        f"{A}/workflow-runs/{b_run}/",
        f"{B}/workflow-runs/{b_run}/",
    ):
        r = ab["cathy"].get(url)
        assert r.status_code in (403, 404), (url, r.status_code)
        assert MARK_B not in r.content.decode() and "wf-b" not in r.content.decode(), url
    assert (
        ab["cathy"].post(f"{B}/catalog/wf-b/runs/", {"environment": "test", "inputs": {}}, format="json").status_code
        == 404
    )
    assert (
        ab["cathy"].post(f"{A}/catalog/wf-b/runs/", {"environment": "test", "inputs": {}}, format="json").status_code
        == 404
    )


def test_the_runner_receives_the_secret_of_a_never_the_one_of_b_with_the_same_connection_name(ab):
    for ws, secret in ((ab["ws_a"], SECRET_A), (ab["ws_b"], SECRET_B)):
        connection(ws, secret)
    from catalog.models import Action, ActionVersion

    action = Action.objects.create(workspace=ab["ws_a"], slug="mesure-secret", name="mesure-secret")
    ActionVersion.objects.create(
        action=action,
        version="1.0.0",
        source=SECRET_SRC,
        input_schema=schema(),
        output_schema=schema(len={"type": "integer"}),
        limits={"timeout_seconds": 20, "memory_mb": 64},
        secrets_required=[{"slot": "api", "env": "API_TOKEN"}],
    )
    version = publish(
        ab["ws_a"],
        "avec-secret",
        [node("s", action="mesure-secret", connections={"api": "svc"})],
        [],
        outputs={"len": "{{ steps.s.output.len }}"},
        user=ab["designer"],
    )
    run = launch(ab["ws_a"], version, ab["designer"])
    drain(run)
    run.refresh_from_db()
    assert run.status == "succeeded"
    assert run.outputs["len"] == len(SECRET_A) != len(SECRET_B)  # le runner a reçu le secret de A (cas autorisé)
    blob = text(client_for(ab["designer"]).get(f"{A}/workflow-runs/{run.pk}/").data)
    assert SECRET_A not in blob and SECRET_B not in blob and MARK_B not in blob


def test_a_subworkflow_resolves_inside_its_own_workspace_only(ab):
    # cas autorisé : un enfant de A est appelé et tourne dans A
    child = publish(ab["ws_a"], "enfant", [node("e", action="echo", inputs={"value": MARK_A})], [], user=ab["designer"])
    assert child is not None
    parent = publish(ab["ws_a"], "parent", [node("sub", "subworkflow", workflow="enfant")], [], user=ab["designer"])
    run = launch(ab["ws_a"], parent, ab["designer"])
    drain(run)
    assert run.steps.get(node_id="sub").status == "succeeded"
    assert {
        r.workspace_id for r in WorkflowRun.objects.filter(definition__isnull=False).exclude(workspace=ab["ws_b"])
    } == {ab["ws_a"].id}
    # refus : « wf-b » n'existe que dans B ; la validation le refuse (le cas du graphe contourné est le test suivant)
    graph = {"inputs": schema(), "nodes": [node("sub", "subworkflow", workflow="wf-b")], "edges": [], "outputs": {}}
    assert any(i["level"] == "error" for i in validate(graph, ab["ws_a"], "pirate"))


@pytest.mark.xfail(
    strict=True,
    reason="CONSTAT AUDIT 2026-12-04 (faible, disponibilité) : un sous-workflow introuvable lève AttributeError dans engine._start_child "
    "(version None) au lieu d'échouer l'étape ; le run reste « en cours » et est réessayé à chaque tick. Retirer ce marqueur une fois corrigé.",
)
def test_a_subworkflow_that_cannot_be_resolved_fails_the_step_instead_of_crashing_the_engine(ab):
    graph = {"inputs": schema(), "nodes": [node("sub", "subworkflow", workflow="wf-b")], "edges": [], "outputs": {}}
    bypass = WorkflowVersion.objects.create(
        workflow=Workflow.objects.create(workspace=ab["ws_a"], slug="pirate", name="pirate"),
        version="1.0.0",
        graph={**graph, "nodes": [{**graph["nodes"][0], "version": "1.0.0"}]},
        input_schema=graph["inputs"],
        created_by=ab["designer"],
    )
    run = launch(ab["ws_a"], bypass, ab["designer"])
    drain(run)
    step = run.steps.get(node_id="sub")
    assert step.status == "failed" and MARK_B not in text([step.error, step.output])


def rpc(client, base, method, params=None):
    body = {"jsonrpc": "2.0", "id": 1, "method": method, **({"params": params} if params is not None else {})}
    return client.post(f"{base}/mcp/", body, format="json")


def test_the_mcp_surface_lists_and_calls_only_the_workflows_of_the_callers_workspace(ab):
    designer = client_for(ab["designer"])
    tools = rpc(designer, A, "tools/list").data["result"]["tools"]
    assert [t["name"] for t in tools] == ["wf-a"]  # cas autorisé
    ok = rpc(designer, A, "tools/call", {"name": "wf-a", "arguments": {}}).data["result"]
    assert ok["isError"] is False
    # refus : appeler l'outil de B depuis A, ou lire le serveur MCP de B avec un compte de A
    foreign = rpc(designer, A, "tools/call", {"name": "wf-b", "arguments": {}})
    assert MARK_B not in foreign.content.decode() and "wf-b" not in text(tools)
    assert foreign.data.get("error") or foreign.data["result"].get("isError") is True
    via_b = rpc(designer, B, "tools/list")
    assert via_b.status_code in (403, 404) and MARK_B not in via_b.content.decode()


def pending_approval(ab):
    """Un run de A en attente d'approbation, lancé par le concepteur ; le groupe d'approbation contient l'approbatrice."""
    from runs.models import Approval
    from tests.wf_helpers import approval_group

    zoe = make_user("zoe", ab["ws_a"], Role.APPROVER)
    approval_group(ab["ws_a"]).members.add(zoe)
    version = publish(ab["ws_a"], "a-approuver", [node("ap", "approval", title="ok")], [], user=ab["designer"])
    run = launch(ab["ws_a"], version, ab["designer"])
    drain(run, until=lambda r: Approval.objects.filter(workspace=ab["ws_a"]).exists())
    return zoe, Approval.objects.get(workspace=ab["ws_a"])


def test_a_view_scoped_personal_token_cannot_approve(ab):
    """Constat Z2-F1 (corrigé) : approuver est un acte de personne ; ni la portée du jeton ni le rôle de son titulaire n'y suffisent."""
    from rest_framework.test import APIClient

    zoe, approval = pending_approval(ab)
    made = client_for(zoe).post(f"{A}/me/mcp-tokens/", {"name": "assistant", "hours": 1}, format="json")
    assert made.status_code == 201, made.content
    token_client = APIClient()
    token_client.credentials(HTTP_AUTHORIZATION=f"Bearer {made.json()['token']}")
    refused = token_client.post(f"{A}/approvals/{approval.pk}/decide/", {"approve": True}, format="json")
    approval.refresh_from_db()
    assert refused.status_code == 403 and approval.status == "pending"


def test_the_approver_signed_in_can_approve(ab):
    """Cas autorisé qui accompagne le test précédent : la personne connectée approuve."""
    zoe, approval = pending_approval(ab)
    allowed = client_for(zoe).post(f"{A}/approvals/{approval.pk}/decide/", {"approve": True}, format="json")
    approval.refresh_from_db()
    assert allowed.status_code == 200 and approval.status == "approved"


@pytest.mark.xfail(
    strict=True,
    reason="CONSTAT AUDIT 2026-12-04 Z2-F2 (moyen) : start_run rejoue une Idempotency-Key par espace seulement, sans vérifier le workflow "
    "ni les droits sur le run existant. Retirer ce marqueur une fois corrigé.",
)
def test_an_idempotency_key_never_replays_the_run_of_another_workflow(ab):
    secret_run = client_for(ab["designer"]).post(
        f"{A}/workflows/wf-a/runs/",
        {"environment": "test", "inputs": {"sujet": "confidentiel"}},
        format="json",
        headers={"Idempotency-Key": "cle-partagee"},
    )
    assert secret_run.status_code in (200, 201, 202), secret_run.content
    other = ab["cathy"].post(
        f"{A}/catalog/partage/runs/",
        {"environment": "test", "inputs": {}},
        format="json",
        headers={"Idempotency-Key": "cle-partagee"},
    )
    leaked = other.status_code < 300 and (
        other.data.get("workflow", {}).get("slug") == "wf-a" or "confidentiel" in text(other.data)
    )
    assert not leaked


def bearer(raw):
    from rest_framework.test import APIClient

    c = APIClient()
    c.credentials(HTTP_AUTHORIZATION=f"Bearer {raw}")
    return c


def test_a_token_can_never_lift_the_review_mark_of_an_ansible_step_but_the_person_can(ab):
    """Constat Z2-F6 (corrigé) : `PUT draft` avec un jeton garde la marque « à relire » (ADR 0025) ; seule une personne la lève."""
    step = {
        "id": "pb",
        "type": "ansible",
        "name": "Playbook",
        "playbook": "- hosts: all\n  tasks: []\n",
        "roles": [],
        "required_tags": ["lab"],
        "connections": {},
        "inputs": {},
    }
    wf = Workflow.objects.create(workspace=ab["ws_a"], slug="pb-draft", name="pb-draft")
    wf.draft_graph = {"inputs": schema(), "nodes": [{**step, "ai_review": True}], "edges": [], "outputs": {}}
    wf.save()
    raw = (
        client_for(ab["designer"])
        .post(f"{A}/me/mcp-tokens/", {"name": "assistant", "hours": 1, "write": True}, format="json")
        .json()["token"]
    )
    url = f"{A}/workflows/pb-draft/draft/"

    def put(client, flag):
        wf.refresh_from_db()
        graph = {"inputs": schema(), "nodes": [{**step, "ai_review": flag}], "edges": [], "outputs": {}}
        r = client.put(url, {"graph": graph, "revision": wf.draft_revision}, format="json")
        wf.refresh_from_db()
        return r

    assert put(bearer(raw), False).status_code == 200 and wf.draft_graph["nodes"][0]["ai_review"] is True
    assert (
        put(client_for(ab["designer"]), False).status_code == 200 and wf.draft_graph["nodes"][0]["ai_review"] is False
    )
    # un jeton ne pose pas non plus la marque sur ce qu'une personne a relu, et marque ce qu'il modifie
    changed = {**step, "playbook": "- hosts: all\n  tasks:\n    - ansible.builtin.ping:\n", "ai_review": False}
    wf.refresh_from_db()
    r = bearer(raw).put(
        url,
        {"graph": {"inputs": schema(), "nodes": [changed], "edges": [], "outputs": {}}, "revision": wf.draft_revision},
        format="json",
    )
    wf.refresh_from_db()
    assert r.status_code == 200 and wf.draft_graph["nodes"][0]["ai_review"] is True
