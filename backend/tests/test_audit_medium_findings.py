"""Audit de sécurité du 2026-12-04 : constats de sévérité moyenne (un bloc de tests par constat)."""

import json

import pytest

from tenancy.models import Role
from tests.conftest import client_for, make_user
from tests.wf_helpers import make_action, node, publish
from workflows.models import Workflow

A = "/api/v1/workspaces/team-a"


@pytest.fixture(autouse=True)
def _store(settings, tmp_path):
    settings.ORCH_ARTIFACTS_DIR = str(tmp_path / "artifacts")


# ------------------------------------------------------------------ Z2-F7 : paquets et dossiers privés
def test_a_package_with_a_workflow_of_a_private_folder_is_hidden_from_people_without_a_grant(world):
    ws = world["ws_a"]
    make_action(ws, "echo")
    publish(ws, "paie", [node("a", action="echo", inputs={"value": "x"})], [], user=world["designer"])
    Workflow.objects.filter(workspace=ws, slug="paie").update(folder="RH")
    admin = make_user("ada-admin", ws, Role.ADMIN)
    erin = make_user("erin", ws, Role.DESIGNER)  # concepteur sans autorisation sur « RH »
    made = client_for(admin).post(
        f"{A}/packages/export/",
        {"name": "Paie", "slug": "paie-pkg", "version": "1.0.0", "workflows": [{"slug": "paie", "version": "1.0.0"}]},
        format="json",
    )
    assert made.status_code == 201, made.content
    dl = f"{A}/packages/paie-pkg/versions/1.0.0/download/"
    assert client_for(admin).get(dl).status_code == 200  # cas autorisé
    assert "paie-pkg" in str(client_for(admin).get(f"{A}/packages/").json())
    r = client_for(admin).put(
        f"{A}/folder-access/", {"folder": "RH", "grants": [{"username": "dana", "level": "edit"}]}, format="json"
    )
    assert r.status_code == 200, r.content
    assert client_for(admin).get(dl).status_code == 200  # l'administrateur n'est pas restreint
    assert client_for(erin).get(dl).status_code == 404
    listed = client_for(erin).get(f"{A}/packages/").json()
    assert "paie-pkg" not in str(listed)


# ------------------------------------------------------------------ Z3-01 : rejeu d'un webhook avec un autre en-tête de livraison
def test_a_captured_signed_webhook_is_not_replayed_with_another_delivery_header(world):
    import json

    from runs.models import WorkflowRun
    from tests.test_triggers import create_hook, post, signed

    make_action(world["ws_a"], "echo")
    publish(world["ws_a"], "wf1", [node("a", action="echo", inputs={"value": "x"})], [], user=world["designer"])
    hook = create_hook(world)
    raw, headers = signed(hook["secret"], {"v": "a"}, delivery="d1")
    assert post(hook, raw, headers).status_code == 202
    replay = {**headers, "HTTP_X_FLUXONATA_DELIVERY": "d2"}  # mêmes octets signés, autre en-tête non signé
    again = post(hook, raw, replay)
    assert again.status_code == 200 and json.loads(again.content)["status"] == "duplicate"
    assert WorkflowRun.objects.count() == 1
    raw2, headers2 = signed(
        hook["secret"], {"v": "b"}, delivery="d3"
    )  # une autre requête réellement signée reste acceptée
    assert post(hook, raw2, headers2).status_code == 202


# ------------------------------------------------------------------ Z3-04 : liste dynamique vérifiée côté serveur
from tests.test_form_lookups import ask, form, server  # noqa: E402,F401
from triggers import lookups  # noqa: E402


def submit(form, value):  # noqa: F811
    from rest_framework.test import APIClient

    return APIClient().post(f"/api/v1/forms/{form.token}/", {"values": {"qui": value}}, format="json")


def test_a_value_the_service_never_offered_is_refused_and_an_offered_one_accepted(form):  # noqa: F811
    assert submit(form, "99").status_code == 400  # aucune liste chargée : rien de proposé, rien d'accepté
    ask(form, {"q": "al"})
    assert lookups.process_one("w1") is True  # le service propose 7 (Alice) et 8 (Bob)
    refused = submit(form, "99")
    assert refused.status_code == 400 and "Choix non proposé" in refused.content.decode()
    assert submit(form, "7").status_code == 201


# ------------------------------------------------------------------ Z3-06 : TLS vérifié pour LDAP et MySQL
class FakeConnection:
    secret = object()

    def __init__(self, **config):
        self.config = config

    def login(self, *_):
        return ("robot", "pw")


def fake_target():
    from core.netsec import Target

    return Target(scheme="https", host="db.exemple.test", port=636, path="/", ip="203.0.113.5", ips=("203.0.113.5",))


@pytest.mark.parametrize(("skip", "verified"), [("", True), ("0", True), ("1", False)])
def test_ldap_checks_the_certificate_and_the_name_unless_skip_tls_verify_is_set(monkeypatch, skip, verified):
    import ssl
    from types import SimpleNamespace

    import ldap3

    from runs import ldap_node

    seen = {}

    def fake_server(*args, **kwargs):
        seen.update(kwargs)
        raise OSError("stop")  # on s'arrête à la construction du serveur

    conn = FakeConnection(host="ldap.exemple.test", port="636", tls="ldaps", skip_tls_verify=skip)
    monkeypatch.setattr(ldap_node, "find_connection", lambda *a: conn)
    monkeypatch.setattr(ldap_node.netsec, "validate_url", lambda url: fake_target())
    monkeypatch.setattr(ldap3, "Server", fake_server)
    spec = {"connection": "c", "filter": "(a=b)", "scope": "sub", "attributes": [], "max_rows": 1, "timeout": 5}
    sr = SimpleNamespace(http_job={"spec": spec}, run=SimpleNamespace(workspace_id=1, environment_id=1))
    ldap_node.execute(sr)
    tls = seen["tls"]
    assert (tls.validate == ssl.CERT_REQUIRED) is verified
    assert tls.validate != ssl.CERT_NONE if verified else tls.validate == ssl.CERT_NONE
    assert tls.valid_names == ["ldap.exemple.test"]


@pytest.mark.parametrize(("skip", "verified"), [("", True), ("1", False)])
def test_mysql_checks_the_certificate_and_the_name_unless_skip_tls_verify_is_set(monkeypatch, skip, verified):
    import ssl
    from types import SimpleNamespace

    import pymysql

    from runs import sql_node

    seen = {}

    def connect(**kwargs):
        seen.update(kwargs)
        raise pymysql.err.OperationalError(2003, "stop")

    monkeypatch.setattr(pymysql, "connect", connect)
    conn = FakeConnection(host="db.exemple.test", database="d", skip_tls_verify=skip)
    sql_node._execute_mysql(SimpleNamespace(), {"timeout": 5}, conn, fake_target())
    ctx = seen["ssl"]
    assert (ctx.verify_mode == ssl.CERT_REQUIRED and ctx.check_hostname) is verified
    assert (
        seen["host"] == "db.exemple.test" and seen["defer_connect"] is True
    )  # le nom sert à la vérification, la socket est épinglée


# ------------------------------------------------------------------ Z2-F14 : MCP de conception et environnement du jeton
def test_the_design_mcp_read_tools_only_show_the_environments_of_a_limited_token(world):
    from rest_framework.test import APIClient

    from runs.models import WorkflowRun
    from tenancy.models import ApiToken, Environment
    from tests.wf_helpers import drain, launch

    ws, designer = world["ws_a"], world["designer"]
    make_action(ws, "echo")
    version = publish(ws, "lecture", [node("a", action="echo", inputs={"value": "x"})], [], user=designer)
    drain(launch(ws, version, designer, env="test"))
    other = launch(ws, version, designer, env="test")  # rangée ensuite en production : hors de l'environnement du jeton
    WorkflowRun.objects.filter(pk=other.pk).update(environment=Environment.objects.get(workspace=ws, kind="prod"))
    made = client_for(designer).post(f"{A}/me/mcp-tokens/", {"name": "assistant", "hours": 1}, format="json")
    ApiToken.objects.filter(user=designer).update(environments=["test"])
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {made.json()['token']}")
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "list_runs", "arguments": {}}}
    out = client.post(f"{A}/mcp/design/", body, format="json").content.decode()
    text = json.loads(json.loads(out)["result"]["content"][0]["text"])
    assert text["total"] == 1 and "prod" not in json.dumps(text)  # seules les exécutions de « test » sont visibles


# ------------------------------------------------------------------ Z4-F01 : réseau « targets » réservé à Ansible
def test_the_operator_network_policy_is_refused_for_any_runtime_but_ansible(world):
    designer = client_for(world["designer"])
    body = {
        "name": "reseau",
        "slug": "reseau",
        "description": "Action d'essai : ne fait rien, sert à vérifier la politique réseau.",
        "version": {
            "runtime": "python",
            "source": "def run(i):\n    return {}\n",
            "input_schema": {"type": "object", "description": "Cette action n'a aucun paramètre.", "properties": {}},
            "output_schema": {"type": "object", "description": "Cette action n'a aucune sortie.", "properties": {}},
            "network_policy": "targets",
        },
    }
    refused = designer.post(f"{A}/library/actions/", body, format="json")
    assert refused.status_code == 400 and "network_policy" in refused.content.decode()
    ok = designer.post(
        f"{A}/library/actions/", {**body, "version": {**body["version"], "network_policy": "none"}}, format="json"
    )
    assert ok.status_code == 201, ok.content  # cas autorisé : sans réseau
