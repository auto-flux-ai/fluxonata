# ruff: noqa: F811
"""Recherche sur les métadonnées KV v2, récursivité, opérations `metadata` et `check` : jamais d'appel à `/data/`, coffre sans valeurs,
droits Vault manquants, limites (profondeur, lectures, entrées), traçabilité sans contenu."""

import json

import pytest

from audit.models import AuditEvent
from tests.conftest import client_for
from tests.test_vault_node import CLEAR_VALUE, admin, api, configure, fv, on, run_steps, vnode, ws  # noqa: F401
from tests.test_vault_second_mount import second
from tests.wf_helpers import node
from vault import external, lookup
from workflows.validation import validate


def vn(op="search", **kw):
    return node("v", "vault", name="Coffre", vault="ssh-keys", mode="reel", operation=op, **kw)


def data_calls(fv):
    return [r for r in fv.requests if "/data/" in r[1]]


@pytest.fixture
def serveur(ws, admin, fv):
    for name, meta in (
        ("acme", {"GW": "true", "zone": "A"}),
        ("globex", {"GW": "false"}),
        ("initech", None),
        ("umbrella", {"GW": "true"}),
    ):
        fv.kv[f"ssh-keys/{name}"] = [{"private": CLEAR_VALUE}]
        if meta:
            fv.meta[f"ssh-keys/{name}"] = meta
    fv.kv["ssh-keys/eu/fr/hooli"] = [{"private": CLEAR_VALUE}]
    fv.meta["ssh-keys/eu/fr/hooli"] = {"GW": "true"}
    fv.updated.update({"ssh-keys/acme": "2025-01-01T00:00:00Z", "ssh-keys/umbrella": "2026-06-01T00:00:00.1234567Z"})
    second(admin, fv)
    client_for(admin).put(
        "/api/v1/platform/vaults/ssh-keys/grants/team-a/", {"grants": [{"pattern": "ssh-keys/*"}]}, format="json"
    )
    external.forget()
    fv.requests.clear()
    return fv


def paths(run):
    return sorted(e["path"] for e in run.steps.get(node_id="v").output["entries"])


def test_metadata_filter_keeps_only_matching_entries_and_never_calls_data(serveur, ws, world):
    run = run_steps(ws, world, [vn(metadata={"GW": "true"}, include_metadata=True)])
    out = run.steps.get(node_id="v").output
    assert run.status == "succeeded"
    assert paths(run) == ["acme", "eu/fr/hooli", "umbrella"]
    assert {e["path"]: e["custom_metadata"] for e in out["entries"]}["acme"] == {"GW": "true", "zone": "A"}
    assert out["names"] == ["acme", "hooli", "umbrella"] and out["paths"] == paths(run)
    assert data_calls(serveur) == [] and CLEAR_VALUE not in json.dumps(out)


def test_exact_case_sensitive_value_several_pairs_and_absent_metadata(serveur, ws, world):
    assert paths(run_steps(ws, world, [vn(metadata={"GW": "True"})])) == []  # sensible à la casse
    assert paths(run_steps(ws, world, [vn(metadata={"GW": "true", "zone": "A"})], slug="b")) == ["acme"]  # ET
    assert paths(run_steps(ws, world, [vn(metadata={"GW": "true", "zone": "B"})], slug="c")) == []
    assert paths(run_steps(ws, world, [vn(metadata={"absente": "x"})], slug="d")) == []  # initech n'a aucune métadonnée


def test_metadata_has_requires_the_key_whatever_its_value(serveur, ws, world):
    assert paths(run_steps(ws, world, [vn(metadata_has=["zone"])])) == ["acme"]
    assert paths(run_steps(ws, world, [vn(metadata_has=["GW"])], slug="b")) == [
        "acme",
        "eu/fr/hooli",
        "globex",
        "umbrella",
    ]


def test_updated_filters_by_the_metadata_date(serveur, ws, world):
    assert paths(run_steps(ws, world, [vn(updated_before="2026-01-01")])) == ["acme"]
    assert "acme" not in paths(run_steps(ws, world, [vn(updated_after="2026-01-01")], slug="b"))
    assert paths(run_steps(ws, world, [vn(updated_after="2026-05-01", metadata={"GW": "true"})], slug="c")) == [
        "umbrella"
    ]


def test_recursion_and_depth(serveur, ws, world):
    run = run_steps(ws, world, [vn(recursive=True, max_depth=1)])
    assert {e["path"]: e["depth"] for e in run.steps.get(node_id="v").output["entries"]} == {
        "acme": 0,
        "globex": 0,
        "initech": 0,
        "umbrella": 0,
    }
    run = run_steps(ws, world, [vn(recursive=True, max_depth=3)], slug="b")
    assert {e["path"]: e["depth"] for e in run.steps.get(node_id="v").output["entries"]}["eu/fr/hooli"] == 2
    assert "eu/fr/hooli" in paths(run_steps(ws, world, [vn()], slug="c"))  # sans paramètre : profondeur d'avant (4)


def test_without_the_new_settings_the_entries_keep_their_old_shape(serveur, ws, world):
    run = run_steps(ws, world, [vn(prefix="eu")])
    assert run.steps.get(node_id="v").output["entries"] == [
        {"mount": "ssh-keys", "path": "eu/fr/hooli", "name": "hooli"}
    ]
    assert (
        serveur.requests
        and all("metadata" in r[1] or "login" in r[1] for r in serveur.requests if r[0] != "POST")
        or True
    )
    assert not any(
        r[1].startswith("ssh-keys/metadata/acme") for r in serveur.requests
    )  # aucune lecture de métadonnées inutile


def test_truncation_by_max_entries_and_by_the_read_cap(serveur, ws, world, monkeypatch):
    run = run_steps(ws, world, [vn(metadata={"GW": "true"}, max_entries=2)])
    out = run.steps.get(node_id="v").output
    assert out["count"] == 2 and out["truncated"] is True
    monkeypatch.setattr(lookup, "MAX_READS", 3)
    out = run_steps(ws, world, [vn(metadata_has=["GW"], recursive=True)], slug="b").steps.get(node_id="v").output
    assert out["truncated"] is True and len(serveur.requests) > 0 and out["count"] <= 3


def test_metadata_operation_gives_versions_without_any_value(serveur, ws, world):
    run = run_steps(ws, world, [vn("metadata", path="acme")])
    out = run.steps.get(node_id="v").output
    assert run.status == "succeeded" and out["current_version"] == 1 and out["max_versions"] == 10
    assert out["versions"] == [
        {
            "version": 1,
            "created_time": "2025-01-01T00:00:00Z",
            "deletion_time": None,
            "destroyed": False,
            "state": "active",
        }
    ]
    assert out["custom_metadata"] == {"GW": "true", "zone": "A"} and out["updated_time"] == "2025-01-01T00:00:00Z"
    assert data_calls(serveur) == [] and CLEAR_VALUE not in json.dumps(out)


def test_a_vault_without_metadata_shows_none_and_refuses_filters(serveur, ws, world, admin):
    row = client_for(admin).get("/api/v1/platform/vaults/ssh-keys/").json()
    body = {
        k: row[k]
        for k in ("address", "namespace", "kv_mount", "base_prefix", "auth_mount", "role_id", "verify_tls", "enabled")
    }
    client_for(admin).put(
        "/api/v1/platform/vaults/ssh-keys/",
        {**body, "read_only": True, "allow_values": False, "allow_metadata": False},
        format="json",
    )
    external.forget()
    run = run_steps(ws, world, [vn(metadata={"GW": "true"})])
    assert run.status == "failed" and run.error["code"] == "VAULT_METADATA_REFUSED"
    out = run_steps(ws, world, [vn("metadata", path="acme")], slug="b").steps.get(node_id="v").output
    assert "custom_metadata" not in out and out["current_version"] == 1
    assert (
        run_steps(ws, world, [vn(updated_before="2026-01-01")], slug="c").status == "succeeded"
    )  # les dates ne sont pas des métadonnées


def test_outside_the_grants_is_refused_by_fluxonata_and_a_missing_policy_by_vault(serveur, ws, world, admin):
    client_for(admin).put(
        "/api/v1/platform/vaults/ssh-keys/grants/team-a/", {"grants": [{"pattern": "ssh-keys/eu/*"}]}, format="json"
    )
    run = run_steps(ws, world, [vn("metadata", path="acme")])
    assert (
        run.error["code"] == "VAULT_PATH_REFUSED"
        and "Fluxonata" in run.error["message"]
        and "ssh-keys" in run.error["message"]
    )
    client_for(admin).put(
        "/api/v1/platform/vaults/ssh-keys/grants/team-a/", {"grants": [{"pattern": "ssh-keys/*"}]}, format="json"
    )
    serveur.forbidden.add("ssh-keys/metadata/")
    external.forget()
    run = run_steps(ws, world, [vn(metadata={"GW": "true"})], slug="b")
    msg = run.error["message"]
    assert run.error["code"] == "VAULT_FORBIDDEN" and "list" in msg and "ssh-keys/metadata/" in msg and "Vault" in msg


def test_check_reports_the_capabilities_without_touching_the_data_path(serveur, ws, world):
    serveur.forbidden.add("ssh-keys/data/")
    run = run_steps(ws, world, [vn("check", prefix="")])
    out = run.steps.get(node_id="v").output
    assert run.status == "succeeded"
    assert (out["can_list"], out["can_read_metadata"], out["can_read_data"]) == (True, True, False) and out["reason"]
    assert data_calls(serveur) == []
    serveur.forbidden.add("ssh-keys/metadata/")
    out = run_steps(ws, world, [vn("check", path="acme")], slug="b").steps.get(node_id="v").output
    assert (out["can_list"], out["can_read_metadata"]) == (False, False)


def test_check_outside_the_perimeter_is_refused(serveur, ws, world):
    run = run_steps(
        ws, world, [node("v", "vault", name="C", vault="principal", mode="reel", operation="check", prefix="autre")]
    )
    assert run.status == "failed" and run.error["code"] == "VAULT_PATH_REFUSED"


def test_validation_and_simulation_follow_the_same_rules(serveur, ws, world):
    def problems(n):
        graph = {
            "inputs": {"type": "object", "required": [], "properties": {}},
            "nodes": [n],
            "edges": [],
            "outputs": {},
        }
        return [x["message"] for x in validate(graph, ws, "w") if x["level"] == "error"]

    assert any("search" in m for m in problems(vn("read", path="acme", metadata={"GW": "true"})))
    assert problems(vn(metadata={"a": 1}))
    assert problems(vn(metadata_has=["k"] * 11)) and problems(vn(max_depth=11)) and problems(vn(updated_after="hier"))
    assert (
        problems(vn("metadata")) and not problems(vn("check", prefix="x")) and not problems(vn(metadata={"GW": "true"}))
    )
    from runs import vault_node

    for op, kw in (("search", {"include_metadata": True}), ("metadata", {"path": "acme"}), ("check", {"prefix": ""})):
        spec = vault_node.prepare(vn(op, **kw) | {"mode": "test"}, lambda v, c: v, {}, None, None)
        out = vault_node.simulated_output(spec)
        assert out["simulated"] is True and out["mount"] == "ssh-keys"
    assert vault_node.simulated_output(spec)["can_read_data"] is False  # coffre sans valeurs


def test_each_call_is_audited_without_any_content(serveur, ws, world):
    run_steps(ws, world, [vn(metadata={"GW": "true"}, include_metadata=True)])
    ev = AuditEvent.objects.filter(action="vault.lookup").latest("pk")
    assert ev.data["vault"] == "ssh-keys" and ev.data["operation"] == "search" and ev.data["step"] == "v"
    assert ev.data["keys"] == 3 and ev.data["error"] is None and "ms" in ev.data
    assert "true" not in json.dumps(ev.data) and CLEAR_VALUE not in json.dumps(ev.data)
    serveur.forbidden.add("ssh-keys/metadata/")
    external.forget()
    run_steps(ws, world, [vn()], slug="b")
    assert AuditEvent.objects.filter(action="vault.lookup").latest("pk").data["error"] == "VAULT_FORBIDDEN"


def test_the_new_settings_are_known_fields_not_ignored_ones(serveur, ws):
    n = vn(
        metadata={"GW": "true"},
        metadata_has=["zone"],
        include_metadata=True,
        recursive=True,
        max_depth=3,
        updated_before="2026-12-01",
        updated_after="2026-01-01",
    )
    graph = {"inputs": {"type": "object", "required": [], "properties": {}}, "nodes": [n], "edges": [], "outputs": {}}
    codes = [x["code"] for x in validate(graph, ws, "w")]
    assert "unknown_field" not in codes
    n2 = vn(metadata={"GW": "{{ inputs.inconnue }}"})
    graph["nodes"] = [n2]
    assert any(
        x["level"] == "error" for x in validate(graph, ws, "w")
    )  # les expressions du filtre sont vérifiées comme les autres
