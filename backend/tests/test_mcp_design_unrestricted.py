"""« Débridage total » : sans lui, les outils de publication n'existent pas pour l'assistant ; avec lui, l'assistant publie et active comme le ferait la
personne propriétaire du jeton (rôle, validations, audit), jamais en production et sans toucher aux décisions humaines."""

import json

import pytest

from audit.models import AuditEvent
from catalog.models import Action
from runs.models import WorkflowRun
from tenancy.models import Environment, Role
from tests.conftest import make_user
from tests.test_mcp_design_runs import auto_url, human, token_client
from tests.test_mcp_design_write import ACTION_ARGS, FORM_DEF, SKILL_ARGS, call, error_text, rpc
from tests.wf_helpers import node, schema
from workflows.mcp_design_unrestricted import NAMES
from workflows.models import Workflow, WorkflowVersion
from workflows.validation import validate_graph


@pytest.fixture
def ws(world):
    ws = world["ws_a"]
    Environment.objects.get_or_create(workspace=ws, kind="dev", defaults={"name": "dev"})
    return ws


@pytest.fixture
def c(world, ws):
    user = world["designer"]
    yield token_client(user, ws)
    del user._token


@pytest.fixture
def admin(world, ws):
    return make_user("adele", ws, Role.ADMIN)


TOOLS = {
    "publish_workflow",
    "publish_form",
    "publish_control",
    "activate_action",
    "new_action_version",
    "activate_skill",
    "list_vaults",
}


def open_up(ws, admin_user, unrestricted=True):
    r = human(admin_user).put(auto_url(ws), {"enabled": True, "unrestricted": unrestricted}, format="json")
    assert r.status_code == 200, r.content
    return r.json()


def names(c):
    return {t["name"] for t in rpc(c, "tools/list").json()["result"]["tools"]}


def test_without_the_unbridling_the_publishing_tools_do_not_exist(ws, world, c, admin):
    assert TOOLS == set(NAMES) and not (TOOLS & names(c))
    res, _ = call(c, "publish_workflow", {"slug": "salue"})
    assert "inconnu" in error_text(res)
    assert AuditEvent.objects.filter(action="mcp.design.refused", data__tool="publish_workflow").exists()
    open_up(ws, admin, unrestricted=False)  # la validation automatique seule ne les ouvre pas
    assert not (TOOLS & names(c))


def test_the_setting_needs_the_automatic_validation_and_is_cut_with_it(ws, world, admin):
    on = open_up(ws, admin)
    assert on["enabled"] is True and on["unrestricted"] is True
    assert human(world["designer"]).get(auto_url(ws)).json()["unrestricted"] is True
    off = human(admin).put(auto_url(ws), {"enabled": False, "unrestricted": True}, format="json").json()
    assert off["enabled"] is False and off["unrestricted"] is False
    ev = AuditEvent.objects.filter(action="run_request.auto_setting").order_by("-id").first()
    assert ev.data["unrestricted"] is False


def test_the_tools_appear_when_enabled_and_vanish_when_it_is_cut(ws, world, c, admin):
    open_up(ws, admin)
    assert TOOLS <= names(c)
    human(admin).put(auto_url(ws), {"enabled": True, "unrestricted": False}, format="json")
    assert not (TOOLS & names(c))
    res, _ = call(c, "publish_form", {"slug": "x"})
    assert "inconnu" in error_text(res)


def test_the_assistant_designs_publishes_and_runs_a_workflow_on_its_own(ws, world, c, admin):
    open_up(ws, admin)
    call(c, "create_form", {"slug": "demande", "name": "Demande", "definition": FORM_DEF})
    _, out = call(c, "publish_form", {"slug": "demande", "changelog": "première"})
    assert out["status"] == "publié" and out["version"]
    call(c, "propose_action", ACTION_ARGS)
    assert Action.objects.get(slug="compter-voyelles").status == "proposed"
    _, out = call(c, "activate_action", {"slug": "compter-voyelles"})
    assert out["status"] == "active" and Action.objects.get(slug="compter-voyelles").status == "active"
    graph = {
        "inputs": schema(["texte"], texte={"type": "string"}),
        "nodes": [node("n", action="compter-voyelles", inputs={"texte": "{{ inputs.texte }}"})],
        "edges": [],
        "outputs": {},
    }
    call(c, "create_workflow", {"slug": "voyelles", "name": "Voyelles", "graph": graph})
    res, out = call(c, "publish_workflow", {"slug": "voyelles", "bump": "minor", "changelog": "v1"})
    assert out and out["status"] == "publié", res
    wv = WorkflowVersion.objects.get(workflow__slug="voyelles")
    assert wv.created_by == world["designer"]  # au nom de la personne propriétaire du jeton
    _, run = call(
        c, "request_run", {"slug": "voyelles", "environment": "test", "inputs": {"texte": "Ada"}, "reason": "essai"}
    )
    assert run["automatic"] is True and WorkflowRun.objects.filter(pk=run["run_id"]).exists()
    assert AuditEvent.objects.filter(
        action="mcp.design.write", data__tool="publish_workflow", data__unrestricted=True
    ).exists()


def test_an_active_action_gets_a_new_version_and_a_proposed_skill_is_activated(ws, world, c, admin):
    open_up(ws, admin)
    call(c, "propose_action", ACTION_ARGS)
    call(c, "activate_action", {"slug": "compter-voyelles"})
    v2 = {**ACTION_ARGS["version"], "version": "1.1.0", "changelog": "v2"}
    res, out = call(c, "new_action_version", {"slug": "compter-voyelles", "version": v2})
    assert out and out["version"] == "1.1.0", res
    call(c, "propose_skill", SKILL_ARGS)
    _, out = call(c, "activate_skill", {"slug": "resumer"})
    assert out["status"] == "active"


def test_steps_written_by_the_assistant_and_marked_for_review_are_cleared_at_publication(ws, world, c, admin):
    open_up(ws, admin)
    script = {
        "id": "s",
        "type": "script",
        "name": "S",
        "language": "python",
        "script": "x = 1\n",
        "bindings": {},
        "outputs": [{"name": "x", "type": "integer"}],
    }
    graph = {"inputs": schema(), "nodes": [script], "edges": [], "outputs": {}}
    call(c, "create_workflow", {"slug": "w", "name": "W", "graph": graph})
    wf = Workflow.objects.get(slug="w")
    wf.draft_graph = {**wf.draft_graph, "nodes": [{**n, "ai_review": True} for n in wf.draft_graph["nodes"]]}
    wf.save()
    blocked = [i["code"] for i in validate_graph(wf.draft_graph, ws, "w") if i["level"] == "error"]
    assert blocked == ["ai_review_required"]  # sans débridage, une personne devrait relire ce script
    res, out = call(c, "publish_workflow", {"slug": "w"})
    assert out, res
    assert out["status"] == "publié" and out["steps_marked_reviewed"] == ["s"]
    ev = AuditEvent.objects.get(action="workflow.ai_review_cleared")
    assert ev.data["automatic"] is True and ev.data["unrestricted"] is True


def test_the_rights_are_those_of_the_token_owner_role(ws, world, admin):
    open_up(ws, admin)
    viewer = world["viewer"]
    res, _ = call(token_client(viewer, ws), "publish_form", {"slug": "demande"})
    assert res["isError"] is True and not WorkflowVersion.objects.filter(workflow__slug="x").exists()
    designer_client = token_client(world["designer"], ws)
    call(designer_client, "create_form", {"slug": "f", "name": "F", "definition": FORM_DEF})
    # un lecteur ne publie pas le formulaire d'un autre, même débridé
    res, _ = call(token_client(viewer, ws), "publish_form", {"slug": "f"})
    assert res["isError"] is True and "version" not in json.dumps(res)


def test_an_invalid_workflow_is_refused_like_in_the_application(ws, world, c, admin):
    open_up(ws, admin)
    bad = {"inputs": schema(), "nodes": [node("n", action="inexistante", inputs={})], "edges": [], "outputs": {}}
    call(c, "create_workflow", {"slug": "mauvais", "name": "M", "graph": bad})
    res, _ = call(c, "publish_workflow", {"slug": "mauvais"})
    assert res["isError"] is True and not WorkflowVersion.objects.filter(workflow__slug="mauvais").exists()


def test_the_production_and_the_human_decisions_stay_out_of_reach(ws, world, c, admin):
    open_up(ws, admin)
    listed = names(c)
    assert not [n for n in listed if any(w in n for w in ("promote", "approve", "delete", "secret", "connection_"))]
    res, _ = call(c, "request_run", {"slug": "x", "environment": "prod", "reason": "non"})
    assert res["isError"] is True and WorkflowRun.objects.count() == 0
    assert make_user("zoe", ws, Role.ADMIN)  # un administrateur reste le seul à régler l'option (session humaine)
    assert (
        token_client(admin, ws, scopes=("view", "edit", "administer"))
        .put(auto_url(ws), {"enabled": True, "unrestricted": True}, format="json")
        .status_code
        == 403
    )


def test_the_assistant_can_read_its_level_of_autonomy_and_it_follows_the_setting_live(ws, world, c, admin):
    assert "get_autonomy" in names(c)  # toujours disponible, lecture seule
    _, out = call(c, "get_autonomy")
    assert out["espace"] == {"slug": ws.slug, "nom": ws.name} and out["jeton_au_nom_de"] == world["designer"].username
    assert out["niveau"] == "controle" and out["validation_automatique"] is False and out["debridage_total"] is False
    assert out["outils_de_debridage"] == [] and any("DEMANDER" in x for x in out["vous_pouvez"])
    assert "publier et activer (une personne le fait)" in out["reste_interdit"]

    open_up(ws, admin, unrestricted=False)
    _, out = call(c, "get_autonomy")  # sans nouvelle connexion : l'état est relu à chaque appel
    assert out["niveau"] == "validation_automatique" and out["active_par"] == admin.username and out["active_le"]
    assert out["environnements_ou_vous_lancez"] == ["dev", "test"] and out["outils_de_debridage"] == []

    open_up(ws, admin, unrestricted=True)
    _, out = call(c, "get_autonomy")
    assert out["niveau"] == "debridage_total" and out["debridage_total"] is True
    assert (
        set(out["outils_de_debridage"]) == TOOLS
        and "publier et activer (une personne le fait)" not in out["reste_interdit"]
    )
    assert any("production" in x for x in out["reste_interdit"])

    human(admin).put(auto_url(ws), {"enabled": False}, format="json")
    _, out = call(c, "get_autonomy")
    assert out["niveau"] == "controle"


def test_get_autonomy_gives_no_secret_and_is_read_only(ws, world, c):
    from workflows.mcp_design import TOOLS as READ

    assert READ["get_autonomy"][0]["annotations"]["readOnlyHint"] is True
    assert "token" not in json.dumps(call(c, "get_autonomy")[1]).lower()


def test_a_publication_with_a_stale_revision_is_refused_and_nothing_is_published(ws, world, c, admin):
    open_up(ws, admin)
    graph = {"inputs": schema(), "nodes": [node("n", "wait", seconds=1)], "edges": [], "outputs": {}}
    call(c, "create_workflow", {"slug": "revision", "name": "R", "graph": graph})
    wf = Workflow.objects.get(slug="revision")
    lue = wf.draft_revision
    Workflow.objects.filter(pk=wf.pk).update(draft_revision=lue + 1)  # quelqu'un d'autre a enregistré entre-temps
    res, _ = call(c, "publish_workflow", {"slug": "revision", "revision": lue})
    assert res["isError"] is True and "modifié" in error_text(res)
    assert not WorkflowVersion.objects.filter(workflow__slug="revision").exists()
    _, out = call(c, "publish_workflow", {"slug": "revision", "revision": lue + 1})
    assert out["status"] == "publié"  # la révision relue passe
    _, out = call(c, "publish_workflow", {"slug": "revision"})  # sans révision : comportement d'avant
    assert out["status"] == "publié"


def test_the_api_publication_refuses_a_stale_revision(ws, world):
    designer = world["designer"]
    graph = {"inputs": schema(), "nodes": [node("n", "wait", seconds=1)], "edges": [], "outputs": {}}
    wf = Workflow.objects.create(
        workspace=ws, slug="api-rev", name="A", draft_graph=graph, draft_revision=5, owner=designer
    )
    url = f"/api/v1/workspaces/{ws.slug}/workflows/{wf.slug}/publish/"
    cl = human(designer)
    stale = cl.post(url, {"revision": 4}, format="json")
    assert stale.status_code == 409 and stale.json()["error"]["details"]["current_revision"] == 5
    assert not WorkflowVersion.objects.filter(workflow=wf).exists()
    assert cl.post(url, {"revision": 5}, format="json").status_code == 201


def test_get_autonomy_lists_the_tools_really_offered_with_a_fingerprint_to_spot_a_stale_list(ws, world, c, admin):
    _, before = call(c, "get_autonomy", {})
    exposed = before["outils_exposes"]
    assert exposed["nombre"] == len(names(c)) and set(exposed["noms"]) == names(c) and not TOOLS & set(exposed["noms"])
    open_up(ws, admin)
    _, now = call(c, "get_autonomy", {})
    assert TOOLS <= set(now["outils_exposes"]["noms"]) and now["outils_exposes"]["empreinte"] != exposed["empreinte"]
    assert now["outils_exposes"]["nombre"] == exposed["nombre"] + len(TOOLS) and "Reconnect" in exposed["a_verifier"]


def test_the_hourly_write_budget_does_not_apply_in_full_unbridling(ws, world, c, admin, settings):
    settings.ORCH_MCP_DESIGN_WRITES_PER_HOUR = 2
    for i in range(3):  # quota normal : la troisième écriture est refusée
        res, _ = call(c, "create_workflow", {"slug": f"q{i}", "name": f"Q{i}"})
        assert res["isError"] is (i == 2)
    open_up(ws, admin)
    for i in range(3, 8):  # débridage total : aucune limite
        res, _ = call(c, "create_workflow", {"slug": f"q{i}", "name": f"Q{i}"})
        assert res["isError"] is False, i
    open_up(ws, admin, unrestricted=False)  # le débridage coupé, le quota s'applique de nouveau
    res, _ = call(c, "create_workflow", {"slug": "q9", "name": "Q9"})
    assert res["isError"] is True and "Limite" in error_text(res)


# ---------------------------------------------------------------------------------------- l'étape « Coffre » (Vault)
def test_with_the_unbridling_the_assistant_places_a_vault_step_and_reads_how_it_works(ws, world, c, admin):
    from tests.test_vault_node import configure
    from vault import lookup

    off = call(c, "get_authoring_guide", {"topic": "coffre"})[1]["guide"]
    assert "Sans le débridage total" in off  # la rubrique dit ce qui est permis, avec ou sans débridage
    res, _ = call(c, "list_vaults")
    assert "inconnu" in error_text(res)
    vault_step = node(
        "v", "vault", name="Coffre", vault="principal", operation="read", path="a/b", keys=["password"], mode="test"
    )
    graph = {"inputs": schema(), "nodes": [vault_step], "edges": [], "outputs": {}}
    assert "ne crée ni ne modifie" in error_text(
        call(c, "create_workflow", {"slug": "w0", "name": "W0", "graph": graph})[0]
    )

    open_up(ws, admin)
    assert "coffre" in {t["topic"] for t in call(c, "get_authoring_guide")[1]["topics"]}
    text = call(c, "get_authoring_guide", {"topic": "coffre"})[1]["guide"]
    assert "vault-ref" in text and "refs." in text and "AUCUNE VALEUR SECRÈTE" in text and "list_vaults" in text
    out = call(c, "list_vaults")[1]
    assert out["count"] == 0 and out["vaults"] == []  # aucun coffre déclaré : la liste est vide, sans erreur
    res, out = call(c, "create_workflow", {"slug": "w1", "name": "W1", "graph": graph})
    assert res["isError"] is False, res
    handle = lookup.handle("principal", "secret", "a/b", "password", None)
    http = node("h", "http", name="H", connection="svc", mode="test", method="GET", path="/", headers={"X-Key": handle})
    assert (
        call(c, "create_workflow", {"slug": "w2", "name": "W2", "graph": {**graph, "nodes": [http]}})[0]["isError"]
        is False
    )
    assert configure  # le fixture de coffre est celui du nœud (voir test_vault_node)


def test_list_vaults_gives_names_and_zones_never_an_address(ws, world, c, admin, settings):
    from django.contrib.auth import get_user_model

    from tests.fake_vault import FakeVault
    from tests.test_vault_node import configure

    settings.ORCH_EGRESS_ALLOWLIST = "127.0.0.1"
    fake = FakeVault()
    try:
        root = get_user_model().objects.create_user("root", password="x", is_superuser=True)
        configure(root, fake)
        open_up(ws, admin)
        out = call(c, "list_vaults")[1]
        assert (
            out["count"] == 1
            and out["vaults"][0]["name"] == "principal"
            and out["vaults"][0]["own_prefix"] == "fluxonata/team-a/"
        )
        assert fake.address not in json.dumps(out)
    finally:
        fake.close()
