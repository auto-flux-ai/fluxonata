"""Le nœud « Coffre » : plusieurs coffres HashiCorp, recherche par nom, lecture sans jamais mettre une valeur dans la sortie,
références (handles) remplacées seulement dans la requête sortante, droits de l'espace, certificats."""

import json
import threading
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID
from django.contrib.auth import get_user_model

from tests.conftest import client_for
from tests.fake_vault import ROLE_ID, SECRET_ID, FakeVault
from tests.wf_helpers import ACTIONS, drain, launch, make_action, node, publish, schema
from vault import external, lookup
from vault.models import Connection, Secret, VaultConfig, VaultGrant
from workflows.validation import validate

CLEAR_VALUE = "pa55-w0rd-very-secret"
OWN = "secret/fluxonata/team-a"


def make_pem() -> tuple[str, str]:
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "app.exemple.fr")])
    now = datetime.now(UTC)
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(7)
        .not_valid_before(now - timedelta(days=1))
        .not_valid_after(now + timedelta(days=30))
        .add_extension(x509.SubjectAlternativeName([x509.DNSName("app.exemple.fr")]), critical=False)
        .sign(key, hashes.SHA256())
    )
    pem = cert.public_bytes(serialization.Encoding.PEM).decode()
    priv = key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    ).decode()
    return pem, priv


CERT, PRIVATE = make_pem()


@pytest.fixture
def fv(settings):
    settings.ORCH_EGRESS_ALLOWLIST = "127.0.0.1"
    v = FakeVault()
    v.kv[f"{OWN}/app/db"] = [{"username": "app", "password": CLEAR_VALUE}]
    v.kv[f"{OWN}/app/tls"] = [{"cert": CERT, "key": PRIVATE}]
    v.kv[f"{OWN}/web/token"] = [{"value": "tok-web-123456"}]
    v.kv["secret/autre/equipe/secret"] = [{"password": "ailleurs-12345"}]
    yield v
    v.close()
    external.forget()


@pytest.fixture
def admin(db):
    return get_user_model().objects.create_user("root", password="x", is_superuser=True)


def configure(admin, fv, path="/api/v1/platform/vault/", **over):
    body = {"address": fv.address, "role_id": ROLE_ID, "secret_id": SECRET_ID, "enabled": True, **over}
    r = client_for(admin).put(path, body, format="json")
    assert r.status_code == 200, r.content
    return r.json()


@pytest.fixture
def on(fv, admin, world):
    configure(admin, fv)
    return fv


class Echo(BaseHTTPRequestHandler):
    seen: list = []

    def do_GET(self):
        Echo.seen.append(
            {"path": self.path, "key": self.headers.get("X-Key"), "auth": self.headers.get("Authorization")}
        )
        data = json.dumps({"echo": self.headers.get("X-Key"), "path": self.path}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *a):
        pass


@pytest.fixture
def api(settings):
    Echo.seen = []
    srv = HTTPServer(("127.0.0.1", 0), Echo)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_port}"
    srv.shutdown()


@pytest.fixture
def ws(world, on, api):
    ws = world["ws_a"]
    for slug in ACTIONS:
        make_action(ws, slug)
    s = Secret(workspace=ws, name="tok")
    s.set_value("bearer-xyz-123")
    s.save()
    Connection.objects.create(
        workspace=ws, name="svc", label="Service", kind="http_bearer", config={"base_url": api}, secret=s
    )
    return ws


def run_steps(ws, world, nodes, slug="w", edges=None):
    user = world["designer"]
    v = publish(ws, slug, nodes, edges or [], inputs=schema(), user=user)
    return drain(launch(ws, v, user))


def vnode(nid="v", **kw):
    return node(nid, "vault", name="Coffre", vault="principal", mode="reel", **kw)


# ---------------------------------------------------------------------------------------------- plusieurs coffres
def test_several_vaults_coexist_with_their_own_settings_and_the_principal_one_is_kept(admin, fv, db):
    configure(admin, fv)
    other = FakeVault()
    try:
        c = client_for(admin)
        r = c.post("/api/v1/platform/vaults/", {"name": "secours"}, format="json")
        assert r.status_code == 201 and r.json()["name"] == "secours" and r.json()["principal"] is False
        configure(admin, other, path="/api/v1/platform/vaults/secours/")
        rows = c.get("/api/v1/platform/vaults/").json()["results"]
        assert [x["name"] for x in rows] == ["principal", "secours"] and rows[1]["enabled"] is True
        assert SECRET_ID not in json.dumps(rows) and rows[1]["secret_id_set"] is True
        assert c.post("/api/v1/platform/vaults/", {"name": "secours"}, format="json").status_code == 400  # nom pris
        assert c.post("/api/v1/platform/vaults/", {"name": "principal"}, format="json").status_code == 400
        assert c.delete("/api/v1/platform/vaults/principal/").status_code == 400
        assert external.config().name == "principal" and external.config("secours").address == other.address
        assert c.delete("/api/v1/platform/vaults/secours/").status_code == 204
        assert c.get("/api/v1/platform/vaults/inconnu/").status_code == 404
    finally:
        other.close()


def test_each_vault_has_its_own_token_and_cache(admin, fv, db):
    configure(admin, fv)
    other = FakeVault()
    other.kv["secret/x/y"] = [{"v": "autre-valeur-1"}]
    fv.kv["secret/x/y"] = [{"v": "valeur-principale-1"}]
    try:
        client_for(admin).post("/api/v1/platform/vaults/", {"name": "b"}, format="json")
        configure(admin, other, path="/api/v1/platform/vaults/b/")
        assert external.kv_read(external.config(), "secret", "x/y")["v"] == "valeur-principale-1"
        assert external.kv_read(external.config("b"), "secret", "x/y")["v"] == "autre-valeur-1"
    finally:
        other.close()


def test_a_grant_belongs_to_one_vault(admin, fv, world):
    configure(admin, fv)
    other = FakeVault()
    try:
        c = client_for(admin)
        c.post("/api/v1/platform/vaults/", {"name": "b"}, format="json")
        configure(admin, other, path="/api/v1/platform/vaults/b/")
        r = c.put("/api/v1/platform/vaults/b/grants/team-a/", {"grants": [{"pattern": "kv/equipe/*"}]}, format="json")
        assert r.status_code == 200
        a, b = external.config(), external.config("b")
        ws = world["ws_a"]
        assert external.allowed(b, ws, "kv", "equipe/x") and not external.allowed(a, ws, "kv", "equipe/x")
        assert VaultGrant.objects.get(workspace=ws).vault_id == b.pk
    finally:
        other.close()


# ------------------------------------------------------------------------------------------------------ recherche
def test_search_lists_names_in_the_workspace_area_without_any_value(ws, world):
    run = run_steps(ws, world, [vnode(operation="search", prefix="fluxonata/team-a", contains="")])
    out = run.steps.get(node_id="v").output
    assert run.status == "succeeded" and out["count"] == 3 and out["simulated"] is False
    assert {e["path"] for e in out["entries"]} == {
        "fluxonata/team-a/app/db",
        "fluxonata/team-a/app/tls",
        "fluxonata/team-a/web/token",
    }
    assert CLEAR_VALUE not in json.dumps(out)


def test_search_filters_on_the_name(ws, world):
    run = run_steps(ws, world, [vnode(operation="search", prefix="fluxonata/team-a", contains="TLS")])
    assert [e["name"] for e in run.steps.get(node_id="v").output["entries"]] == ["tls"]


def test_search_outside_the_area_is_refused_until_the_platform_grants_it(ws, world, admin):
    nodes = [vnode(operation="search", prefix="autre/equipe")]
    run = run_steps(ws, world, nodes)
    assert run.status == "failed" and run.error["code"] == "VAULT_PATH_REFUSED"
    client_for(admin).put(
        "/api/v1/platform/vault/grants/team-a/", {"grants": [{"pattern": "secret/autre/*"}]}, format="json"
    )
    run = run_steps(ws, world, nodes, slug="w2")
    assert run.status == "succeeded" and run.steps.get(node_id="v").output["count"] == 1


# -------------------------------------------------------------------------------------------------------- lecture
def test_read_never_puts_a_value_in_the_output_but_gives_handles(ws, world):
    run = run_steps(ws, world, [vnode(operation="read", path="fluxonata/team-a/app/db")])
    step = run.steps.get(node_id="v")
    out = step.output
    assert run.status == "succeeded" and out["keys"] == ["password", "username"]
    assert out["items"]["password"]["kind"] == "secret" and out["items"]["password"]["length"] == len(CLEAR_VALUE)
    assert out["refs"]["password"] == "vault-ref:principal:secret:fluxonata/team-a/app/db:password:0"
    blob = json.dumps([out, step.http_job])
    assert CLEAR_VALUE not in blob and '"app"' not in json.dumps(out["items"])


def test_read_describes_a_certificate_and_keeps_the_private_key_out(ws, world):
    run = run_steps(ws, world, [vnode(operation="read", path="fluxonata/team-a/app/tls")])
    out = run.steps.get(node_id="v").output
    cert, key = out["items"]["cert"], out["items"]["key"]
    assert cert["kind"] == "certificate" and cert["pem"] == CERT
    info = cert["certificates"][0]
    assert "app.exemple.fr" in info["subject"] and info["san"] == ["app.exemple.fr"] and 28 <= info["days_left"] <= 30
    assert len(info["sha256"]) == 64
    assert key["kind"] == "private_key" and "pem" not in key and "PRIVATE KEY" not in json.dumps(out)
    assert out["refs"]["key"].endswith(":key:0")


def test_read_can_ask_for_some_keys_and_a_version(ws, world, fv):
    fv.kv[f"{OWN}/app/db"].append({"username": "app", "password": "nouveau-mdp-12345"})
    run = run_steps(ws, world, [vnode(operation="read", path="fluxonata/team-a/app/db", keys=["password"], version=1)])
    out = run.steps.get(node_id="v").output
    assert list(out["items"]) == ["password"] and out["refs"]["password"].endswith(":password:1")
    run = run_steps(ws, world, [vnode(operation="read", path="fluxonata/team-a/app/db", keys=["absente"])], slug="w2")
    assert run.status == "failed" and run.error["code"] == "VAULT_KEY_MISSING"


def test_a_missing_entry_and_a_refusing_policy_give_stable_codes(ws, world, fv):
    run = run_steps(ws, world, [vnode(operation="read", path="fluxonata/team-a/inconnu")])
    assert run.error["code"] == "VAULT_NOT_FOUND"
    fv.forbidden.add("secret/fluxonata/team-a/app")
    run = run_steps(ws, world, [vnode(operation="read", path="fluxonata/team-a/app/db")], slug="w2")
    assert run.error["code"] == "VAULT_FORBIDDEN"


def test_test_mode_contacts_no_vault(ws, world, fv):
    before = len(fv.requests)
    n = node("v", "vault", vault="principal", operation="read", path="a/b", keys=["password"], mode="test")
    run = run_steps(ws, world, [n])
    out = run.steps.get(node_id="v").output
    assert run.status == "succeeded" and out["simulated"] is True and len(fv.requests) == before


# --------------------------------------------------------------------------------- référence → requête sortante
def read_then_call(ws, world, **http):
    nodes = [
        vnode(operation="read", path="fluxonata/team-a/app/db", keys=["password"]),
        node("h", "http", name="Appel", connection="svc", mode="reel", method="GET", path="/api", **http),
    ]
    return run_steps(ws, world, nodes, edges=[{"from": "v", "to": "h"}])


def test_a_handle_becomes_the_value_only_in_the_outgoing_request_and_is_masked_afterwards(ws, world):
    run = read_then_call(ws, world, headers={"X-Key": "{{ steps.v.output.refs.password }}"})
    h = run.steps.get(node_id="h")
    assert run.status == "succeeded", run.error
    assert Echo.seen[0]["key"] == CLEAR_VALUE  # le service a reçu la vraie valeur
    assert CLEAR_VALUE not in json.dumps([h.output, h.http_job, run.steps.get(node_id="v").output])
    assert h.output["body"]["echo"] == "***"  # et la réponse qui la répète est masquée
    assert "vault-ref:" in json.dumps(h.http_job["spec"]["headers"])  # la base ne garde que la référence


def test_a_handle_in_the_query_is_revealed_and_url_encoded(ws, world, fv):
    fv.kv[f"{OWN}/app/db"] = [{"username": "app", "password": "a b&c=d/12345"}]
    run = read_then_call(ws, world, query={"k": "{{ steps.v.output.refs.password }}"})
    assert run.status == "succeeded", run.error
    assert "k=a+b%26c%3Dd%2F12345" in Echo.seen[0]["path"]


def test_a_handle_is_checked_again_for_the_workspace_that_uses_it(world, on, api):
    ws_b = world["ws_b"]
    for slug in ACTIONS:
        make_action(ws_b, slug)
    s = Secret(workspace=ws_b, name="tok")
    s.set_value("bearer-xyz-123")
    s.save()
    Connection.objects.create(
        workspace=ws_b, name="svc", label="S", kind="http_bearer", config={"base_url": api}, secret=s
    )
    handle = lookup.handle("principal", "secret", "fluxonata/team-a/app/db", "password", None)
    n = node(
        "h", "http", name="Appel", connection="svc", mode="reel", method="GET", path="/api", headers={"X-Key": handle}
    )
    user = world["outsider"]
    v = publish(ws_b, "w", [n], [], inputs=schema(), user=user)
    run = drain(launch(ws_b, v, user))
    assert run.status == "failed" and run.error["code"] == "VAULT_PATH_REFUSED" and Echo.seen == []


def test_a_disabled_or_unknown_vault_fails_with_a_clear_code(ws, world, admin):
    VaultConfig.objects.filter(pk=1).update(enabled=False)
    run = run_steps(ws, world, [vnode(operation="search", prefix="fluxonata/team-a")])
    assert run.error["code"] == "VAULT_DISABLED"
    ghost = {
        "inputs": schema(),
        "nodes": [node("v", "vault", vault="fantome", operation="search", mode="reel")],
        "edges": [],
    }
    assert "unknown_vault" in {
        i["code"] for i in validate({**ghost, "outputs": {}}, ws.__class__.objects.get(pk=ws.pk), "w")
    }


# ---------------------------------------------------------------------------------------------- validation
def issues(ws, **n):
    graph = {"inputs": schema(), "nodes": [node("v", "vault", **n)], "edges": [], "outputs": {}}
    return {i["code"] for i in validate(graph, ws, "w")}


def test_validation_checks_the_vault_name_the_operation_and_the_path(world, on):
    ws = world["ws_a"]
    assert "unknown_vault" in issues(ws, vault="fantome", operation="search", mode="reel")
    assert "missing_vault" in issues(ws, operation="search", mode="reel")
    assert "bad_vault" in issues(ws, vault="principal", operation="read", mode="reel")  # chemin absent
    assert "bad_vault" in issues(ws, vault="principal", operation="delete", mode="reel")
    ok = issues(ws, vault="principal", operation="read", path="a/b", mode="reel")
    assert not ({"unknown_vault", "missing_vault", "bad_vault", "unknown_field"} & ok)
    assert "vault_test_mode" in issues(ws, vault="principal", operation="search", mode="test")


def test_unit_kinds_and_handle_parsing():
    assert lookup.kind_of(CERT) == "certificate" and lookup.kind_of(PRIVATE) == "private_key"
    assert lookup.kind_of(CERT + PRIVATE) == "private_key" and lookup.kind_of("simple") == "secret"
    h = lookup.handle("a", "kv", "x/y", "pw", 3)
    assert lookup.find_handles({"a": [f"avant {h} après"]}) == [h]
    assert lookup.find_handles("vault-ref:incomplet") == []


def test_designers_list_the_vaults_they_can_name_without_any_address_or_secret(world, on, admin, fv):
    client_for(admin).put(
        "/api/v1/platform/vault/grants/team-a/", {"grants": [{"pattern": "secret/autre/*"}]}, format="json"
    )
    r = client_for(world["designer"]).get("/api/v1/workspaces/team-a/vaults/")
    assert r.status_code == 200
    row = r.json()["results"][0]
    assert row == {
        "name": "principal",
        "mount": "secret",
        "own_prefix": "fluxonata/team-a/",
        "grants": ["secret/autre/*"],
        "read_only": False,
        "allow_values": True,
        "allow_metadata": True,
        "operations": ["search", "read", "metadata", "check", "set_metadata"],
    }
    assert fv.address not in r.content.decode() and SECRET_ID not in r.content.decode()
    assert client_for(world["viewer"]).get("/api/v1/workspaces/team-a/vaults/").status_code == 403
    assert client_for(world["outsider"]).get("/api/v1/workspaces/team-a/vaults/").status_code in (403, 404)


# ------------------------------------------------------------------------------------- assistants (MCP de conception)
def test_an_assistant_can_neither_create_nor_change_a_vault_step_nor_write_a_reference(world, on):
    from tests.test_mcp_design_write import call, error_text

    c = client_for(world["designer"])
    vault_step = node("v", "vault", name="Coffre", vault="principal", operation="search", mode="test")
    graph = {"inputs": schema(), "nodes": [vault_step], "edges": [], "outputs": {}}
    assert "ne crée ni ne modifie" in error_text(
        call(c, "create_workflow", {"slug": "w", "name": "W", "graph": graph})[0]
    )
    handle = lookup.handle("principal", "secret", "fluxonata/team-a/app/db", "password", None)
    http = node("h", "http", name="H", connection="svc", mode="test", method="GET", path="/", headers={"X-Key": handle})
    graph = {"inputs": schema(), "nodes": [http], "edges": [], "outputs": {}}
    assert "vault-ref" in error_text(call(c, "create_workflow", {"slug": "w2", "name": "W2", "graph": graph})[0])
    # une étape déjà présente (écrite par une personne) reste telle quelle quand l'assistant renvoie le brouillon
    from workflows.models import Workflow

    wf = Workflow.objects.create(
        workspace=world["ws_a"],
        slug="w3",
        name="W3",
        draft_graph={**graph, "nodes": [vault_step]},
        owner=world["designer"],
    )
    res, out = call(c, "update_workflow", {"slug": "w3", "revision": wf.draft_revision, "graph": wf.draft_graph})
    assert res["isError"] is False, res
