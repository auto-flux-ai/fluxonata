"""Publication vers un autre serveur, étape 1 (ADR 0042) : ce dont un workflow a besoin, et le paquet qui le transporte."""

import pytest

from bundles import archive, deploy
from runs.artifacts import fetch
from tests.wf_helpers import node, publish
from vault.models import Connection


@pytest.fixture(autouse=True)
def _store(settings, tmp_path):
    settings.ORCH_ARTIFACTS_DIR = str(tmp_path / "artifacts")


@pytest.fixture
def tree(ws, world):
    """parent → enfant (sous-workflow) → petit-enfant (boucle) ; actions, connexion et compétence citées."""
    u = world["designer"]
    Connection.objects.create(
        workspace=ws,
        name="svc-prod",
        label="Service",
        kind="http_bearer",
        config={"base_url": "https://api.example.org"},
    )
    publish(ws, "petit-enfant", [node("p", action="add", inputs={"a": 1, "b": 2})], [], user=u)
    publish(
        ws,
        "enfant",
        [node("c", "subworkflow", workflow="petit-enfant", inputs={}), node("e", action="echo", inputs={"value": "x"})],
        [],
        user=u,
    )
    return publish(
        ws,
        "parent",
        [
            node("s", "subworkflow", workflow="enfant", inputs={}),
            node("h", "http", connection="svc-prod", path="/x", mode="test"),
            node("a", action="echo", inputs={"value": "y"}),
        ],
        [],
        user=u,
    )


def slugs(items):
    return sorted(i["slug"] for i in items)


def test_the_closure_follows_sub_workflows_and_lists_what_must_exist_elsewhere(ws, tree):
    deps = deploy.closure(ws, "parent")
    assert slugs(deps["workflows"]) == ["enfant", "parent", "petit-enfant"]
    assert slugs(deps["actions"]) == ["add", "echo"]  # chaque action une seule fois, même citée deux fois
    assert deps["needs"]["connections"] == ["svc-prod"]
    assert deps["root"] == {"slug": "parent", "version": "1.0.0", "name": deps["root"]["name"]}
    assert all(i["version"] == "1.0.0" for i in deps["workflows"] + deps["actions"])


def test_a_latest_reference_is_pinned_to_the_current_version_and_says_so(ws, world):
    publish(ws, "enfant", [node("e", action="echo", inputs={"value": "x"})], [], user=world["designer"])
    publish(
        ws,
        "parent",
        [node("s", "subworkflow", workflow="enfant", version="latest", inputs={})],
        [],
        user=world["designer"],
    )
    deps = deploy.closure(ws, "parent")
    assert slugs(deps["workflows"]) == ["enfant", "parent"]
    assert any("suit la dernière version" in w for w in deps["warnings"])


def test_a_cycle_does_not_loop_and_a_missing_dependency_is_named(ws, world):
    u = world["designer"]
    publish(ws, "a", [node("e", action="echo", inputs={"value": "x"})], [], user=u)
    publish(ws, "b", [node("s", "subworkflow", workflow="a", inputs={})], [], user=u)
    assert slugs(deploy.closure(ws, "b")["workflows"]) == ["a", "b"]
    with pytest.raises(deploy.DependencyError, match="n'a aucune version publiée"):
        deploy.closure(ws, "inconnu")


def test_the_cache_producer_of_a_cache_step_travels_too(ws, world):
    u = world["designer"]
    publish(ws, "producteur", [node("e", action="echo", inputs={"value": "x"})], [], user=u)
    publish(ws, "lecteur", [node("r", "cache", operation="read", workflow="producteur")], [], user=u)
    assert slugs(deploy.closure(ws, "lecteur")["workflows"]) == ["lecteur", "producteur"]


def test_the_package_is_signed_holds_everything_and_each_send_is_a_new_version(ws, world, tree):
    u = world["designer"]
    pv, deps = deploy.build_package(ws, u, "parent")
    assert pv.package.slug == "deploy-parent" and pv.version == "1.0.1" and pv.origin == "export"
    manifest, files = archive.read(fetch(pv.archive_key))
    assert "signature" in manifest
    assert {c["slug"] for c in manifest["contents"]["workflows"]} == {"parent", "enfant", "petit-enfant"}
    assert {c["slug"] for c in manifest["contents"]["actions"]} == {"echo", "add"}
    assert not any(b"svc-prod" in content and name.startswith("secret") for name, content in files.items())
    again, _ = deploy.build_package(ws, u, "parent")
    assert again.version == "1.0.2"
