# ruff: noqa: F811
"""Un second coffre sur le MÊME serveur Vault (un autre point de montage KV v2, lu en lecture seule) : copie de la connexion sans
ressaisir le secret_id, zone propre vide, droits par motif, noms de clés seulement (`allow_values: false`), droit Vault manquant."""

import json

import pytest

from runs import vault_node
from tests.conftest import client_for
from tests.fake_vault import SECRET_ID
from tests.test_vault_node import (  # noqa: F401  (fixtures et aides du nœud « Coffre »)
    CLEAR_VALUE,
    admin,
    api,
    configure,
    fv,
    on,
    run_steps,
    vnode,
    ws,
)
from tests.wf_helpers import node
from vault import external, lookup
from vault.models import VaultConfig
from workflows.validation import validate


def second(admin, fv, **over):
    """Déclare `ssh-keys` en copiant la connexion du principal ; le secret_id n'est jamais ressaisi."""
    c = client_for(admin)
    r = c.post(
        "/api/v1/platform/vaults/",
        {
            "name": "ssh-keys",
            "copy_from": "principal",
            "kv_mount": "ssh-keys",
            "read_only": True,
            "allow_values": False,
        },
        format="json",
    )
    assert r.status_code == 201, r.content
    body = {
        "address": fv.address,
        "role_id": external.config().role_id,
        "kv_mount": "ssh-keys",
        "base_prefix": "",
        "read_only": True,
        "allow_values": False,
        "enabled": True,
        **over,
    }
    r = c.put("/api/v1/platform/vaults/ssh-keys/", body, format="json")
    assert r.status_code == 200, r.content
    return r.json()


@pytest.fixture
def two(ws, admin, fv):
    fv.kv["ssh-keys/deploy"] = [{"private": CLEAR_VALUE, "public": "ssh-ed25519 AAAA"}]
    fv.kv["ssh-keys/equipe/ci"] = [{"private": CLEAR_VALUE}]
    row = second(admin, fv)
    client_for(admin).put(
        "/api/v1/platform/vaults/ssh-keys/grants/team-a/", {"grants": [{"pattern": "ssh-keys/*"}]}, format="json"
    )
    external.forget()
    return row


def test_copying_a_connection_reuses_the_encrypted_secret_id_and_never_shows_it(admin, fv, world):
    configure(admin, fv)
    row = second(admin, fv)
    a, b = external.config(), external.config("ssh-keys")
    assert b.secret_id() == a.secret_id() == SECRET_ID and b.secret_id_ciphertext
    assert (b.address, b.role_id, b.auth_mount) == (a.address, a.role_id, a.auth_mount)
    assert row["secret_id_set"] is True and SECRET_ID not in json.dumps(row)
    assert (b.kv_mount, b.base_prefix, b.read_only, b.allow_values) == ("ssh-keys", "", True, False)
    assert (
        client_for(admin)
        .post("/api/v1/platform/vaults/", {"name": "x", "copy_from": "absent"}, format="json")
        .status_code
        == 400
    )


def test_list_vaults_gives_both_with_their_mount_and_flags(two, world):
    ws_a = world["ws_a"]
    rows = {
        c.name: (
            c.kv_mount,
            external.own_prefix(c, ws_a),
            sorted(external.grants_of(ws_a, c).values_list("pattern", flat=True)),
        )
        for c in VaultConfig.objects.filter(enabled=True)
    }
    assert rows["principal"] == ("secret", "fluxonata/team-a/", [])
    assert rows["ssh-keys"] == ("ssh-keys", "", ["ssh-keys/*"])


def test_an_empty_own_area_gives_no_right_by_itself(two, world, ws):
    cfg = external.config("ssh-keys")
    other = world["ws_b"]
    assert external.allowed(cfg, world["ws_a"], "ssh-keys", "deploy")  # accordé
    assert not external.allowed(cfg, other, "ssh-keys", "deploy")  # pas de zone propre : l'espace sans grant n'a rien
    assert not external.allowed(cfg, world["ws_a"], "secret", "fluxonata/team-a/x")  # hors périmètre


def test_search_on_the_second_vault_lists_mount_path_name(two, ws, world):
    run = run_steps(ws, world, [vnode_for("search")])
    out = run.steps.get(node_id="v").output
    assert run.status == "succeeded"
    assert sorted((e["mount"], e["path"], e["name"]) for e in out["entries"]) == [
        ("ssh-keys", "deploy", "deploy"),
        ("ssh-keys", "equipe/ci", "ci"),
    ]


def vnode_for(op, **kw):
    return node("v", "vault", name="Coffre", vault="ssh-keys", mode="reel", operation=op, **kw)


def test_read_gives_names_only_no_item_no_reference_no_value(two, ws, world):
    run = run_steps(ws, world, [vnode_for("read", path="deploy")])
    step = run.steps.get(node_id="v")
    out = step.output
    assert run.status == "succeeded" and out["keys"] == ["private", "public"]
    assert out["items"] == {} and out["refs"] == {}
    assert CLEAR_VALUE not in json.dumps([out, step.http_job])


def test_a_hand_built_reference_to_a_names_only_vault_is_refused(two, world):
    handle = "vault-ref:ssh-keys:ssh-keys:deploy:private:0"
    with pytest.raises(external.ExternalVaultError) as e:
        lookup.reveal_in({"h": handle}, world["ws_a"])
    assert e.value.code == "VAULT_VALUES_REFUSED"


def test_path_outside_the_grant_is_refused(two, ws, world, admin):
    client_for(admin).put(
        "/api/v1/platform/vaults/ssh-keys/grants/team-a/", {"grants": [{"pattern": "ssh-keys/equipe/*"}]}, format="json"
    )
    run = run_steps(ws, world, [vnode_for("read", path="deploy")])
    assert run.status == "failed" and run.error["code"] == "VAULT_PATH_REFUSED"


def test_a_missing_vault_policy_is_an_explicit_forbidden(two, ws, world, fv):
    fv.forbidden.add("ssh-keys/data/")  # la politique de l'AppRole n'ouvre que metadata/*
    external.forget()
    run = run_steps(ws, world, [vnode_for("read", path="deploy")])
    assert run.status == "failed" and run.error["code"] == "VAULT_FORBIDDEN"
    run = run_steps(ws, world, [vnode_for("search")], slug="w2")  # la liste (metadata) passe encore
    assert run.status == "succeeded"


def test_a_read_only_vault_refuses_every_write(two, world):
    cfg = external.config("ssh-keys")
    for call in (
        lambda: external.kv_write(cfg, "ssh-keys", "x", {"a": "b"}),
        lambda: external.kv_destroy(cfg, "ssh-keys", "x"),
    ):
        with pytest.raises(external.ExternalVaultError) as e:
            call()
        assert e.value.code == "VAULT_READ_ONLY"
    with pytest.raises(external.ExternalVaultError) as e:
        external.require_allowed(cfg, world["ws_a"], "ssh-keys", "deploy", write=True)
    assert e.value.code == "VAULT_READ_ONLY"


def test_unknown_vault_stays_unknown_and_the_simulation_follows_the_vault(two, ws, world):
    unknown = node("v", "vault", name="C", vault="inconnu", mode="reel", operation="search")
    graph = {
        "inputs": {"type": "object", "required": [], "properties": {}},
        "nodes": [unknown],
        "edges": [],
        "outputs": {},
    }
    assert [x["code"] for x in validate(graph, ws, "w") if x["level"] == "error"] == [
        "unknown_vault"
    ]  # refusé dès la publication
    spec = vault_node.prepare(vnode_for("read", path="deploy", keys=["private"]), lambda v, c: v, {}, None, None)
    out = vault_node.simulated_output(spec)
    assert out["simulated"] is True and out["mount"] == "ssh-keys" and out["refs"] == {} and out["items"] == {}


def test_principal_is_unchanged(ws, world):
    run = run_steps(ws, world, [vnode(operation="read", path="fluxonata/team-a/app/db")])
    out = run.steps.get(node_id="v").output
    assert run.status == "succeeded" and out["refs"]["password"].startswith("vault-ref:principal:secret:")
    assert VaultConfig.objects.get(pk=1).allow_values is True
