"""Nœud « Cache » : désigner le workflow dont on utilise le cache (sa clé de publication) au lieu de recopier la clé."""

from runs.models import CacheEntry
from tests.test_cache_rebuild import KEY, error, out, producer
from tests.wf_helpers import drain, launch, node, publish
from workflows.validation import validate


def by_workflow(ws, user, operation="read", slug="lecteur", workflow="producteur", **extra):
    return publish(ws, slug, [node("r", "cache", operation=operation, workflow=workflow, **extra)], [], user=user)


def test_reading_by_workflow_uses_its_publication_key(ws, world):
    user = world["designer"]
    prod = producer(ws, user)
    drain(launch(ws, prod, user))
    run = drain(launch(ws, by_workflow(ws, user), user))
    assert run.status == "succeeded" and out(run)["found"] is True and out(run)["key"] == KEY
    assert out(run)["value"] == {"serveurs": ["a", "b"]}


def test_the_chosen_workflow_wins_over_a_typed_key(ws, world):
    user = world["designer"]
    drain(launch(ws, producer(ws, user), user))
    run = drain(launch(ws, by_workflow(ws, user, key="autre-cle"), user))
    assert out(run)["key"] == KEY and out(run)["found"] is True


def test_the_workflow_can_come_from_an_expression(ws, world):
    user = world["designer"]
    drain(launch(ws, producer(ws, user), user))
    v = publish(
        ws,
        "dyn",
        [node("r", "cache", operation="read", workflow="{{ inputs.w }}")],
        [],
        inputs={"type": "object", "properties": {"w": {"type": "string"}}, "required": ["w"]},
        user=user,
    )
    run = drain(launch(ws, v, user, inputs={"w": "producteur"}))
    assert out(run)["found"] is True


def test_rebuild_starts_the_chosen_workflow(ws, world):
    user = world["designer"]
    producer(ws, user)
    run = drain(launch(ws, by_workflow(ws, user, on_missing="rebuild"), user))
    assert run.status == "succeeded" and out(run)["rebuilt"] is True


def test_missing_or_non_publishing_workflow_fails_clearly(ws, world):
    user = world["designer"]
    # une expression n'est vérifiée qu'au lancement (un nom écrit en dur inconnu est refusé dès la publication : voir test_validation)
    v = publish(
        ws,
        "calcule",
        [node("r", "cache", operation="read", workflow="{{ inputs.w }}")],
        [],
        inputs={"type": "object", "properties": {"w": {"type": "string"}}, "required": ["w"]},
        user=user,
    )
    run = drain(launch(ws, v, user, inputs={"w": "inconnu"}))
    assert run.status == "failed" and error(run) == "CACHE_WORKFLOW"
    producer(ws, user, slug="muet", key="")
    run = drain(launch(ws, by_workflow(ws, user, slug="l2", workflow="muet"), user))
    assert run.status == "failed" and error(run) == "CACHE_NO_PRODUCER"


def test_delete_by_workflow_removes_its_entry(ws, world):
    user = world["designer"]
    drain(launch(ws, producer(ws, user), user))
    assert CacheEntry.objects.filter(key=KEY).exists()
    run = drain(launch(ws, by_workflow(ws, user, operation="delete"), user))
    assert out(run)["deleted"] is True and not CacheEntry.objects.filter(key=KEY).exists()


def test_validation(ws, world):
    producer(ws, world["designer"])

    def issues(**cfg):
        g = {"inputs": {}, "nodes": [node("r", "cache", **cfg)], "edges": [], "outputs": {}}
        return [(i["code"], i["level"]) for i in validate(g, ws, "x")]

    assert not [i for i in issues(operation="read", workflow="producteur") if i[1] == "error"]  # plus de clé requise
    assert ("unknown_workflow", "error") in issues(operation="read", workflow="inconnu")
    assert not [i for i in issues(operation="write", workflow="producteur", value="v") if i[1] == "error"]
    assert ("unknown_workflow", "error") in issues(operation="write", workflow="inconnu", value="v")
    assert ("bad_cache", "error") in issues(operation="read")  # ni clé ni workflow


def test_writing_by_workflow_replaces_its_entry(ws, world):
    user = world["designer"]
    drain(launch(ws, producer(ws, user), user))
    v = by_workflow(ws, user, operation="write", slug="ecrivain", value={"serveurs": ["z"]}, ttl_seconds=600)
    run = drain(launch(ws, v, user))
    assert run.status == "succeeded" and out(run)["key"] == KEY and out(run)["version"] == 2
    read = drain(launch(ws, by_workflow(ws, user), user))
    assert out(read)["value"] == {"serveurs": ["z"]}
    entry = CacheEntry.objects.get(key=KEY)
    assert entry.written_by_workflow == "ecrivain" and entry.expires_at is not None


def test_writing_to_a_workflow_that_does_not_publish_fails_clearly(ws, world):
    user = world["designer"]
    producer(ws, user, slug="muet", key="")
    v = by_workflow(ws, user, operation="write", slug="ecrivain", workflow="muet", value="v")
    run = drain(launch(ws, v, user))
    assert run.status == "failed" and error(run) == "CACHE_NO_PRODUCER" and not CacheEntry.objects.exists()


def test_writing_inherits_the_ttl_and_sensitivity_of_the_workflow_unless_broken(ws, world):
    user = world["designer"]
    producer(ws, user, cache_ttl_seconds=3600, cache_sensitive=True)

    def write(slug, **extra):
        v = by_workflow(ws, user, operation="write", slug=slug, value="v", **extra)
        drain(launch(ws, v, user))
        return CacheEntry.objects.get(key=KEY)

    inherited = write("e1")
    assert inherited.sensitive is True and inherited.expires_at is not None
    own_ttl = write("e2", ttl_seconds=60)
    assert 0 < (own_ttl.expires_at - own_ttl.updated_at).total_seconds() <= 60 and own_ttl.sensitive is True
    broken = write("e3", inherit_settings=False)
    assert broken.sensitive is False and broken.expires_at is None


def test_inheritance_needs_a_workflow_and_a_boolean(ws, world):
    producer(ws, world["designer"])
    g = {
        "inputs": {},
        "nodes": [node("r", "cache", operation="write", key="k", value="v", inherit_settings="non")],
        "edges": [],
        "outputs": {},
    }
    assert any(i["code"] == "bad_cache" for i in validate(g, ws, "x") if i["level"] == "error")
