"""API store : lecture (GET) du dernier résultat qu'un workflow publie dans le cache nommé, par une clé de souscription."""

from datetime import timedelta

from django.utils import timezone
from rest_framework.test import APIClient

from apistore.models import UsageEvent
from runs.models import CacheEntry
from tenancy.models import Environment
from tests.apistore_helpers import BASE, active_key

KEY = "inventaire/datastores"


def read(raw, env="test", workflow="hello", product="p1", ws="store"):
    q = f"?environment={env}" if env else ""
    return APIClient().get(
        f"{BASE}/{ws}/{product}/workflows/{workflow}/cache/{q}", HTTP_AUTHORIZATION=f"Bearer {raw}" if raw else ""
    )


def publish_cache(s, value=None, env="test", sensitive=False, age=timedelta(minutes=5), ttl=None, key=KEY):
    wf = s["ws"].workflows.get(slug="hello")
    wf.cache_key = key
    wf.save()
    now = timezone.now()
    return CacheEntry.objects.create(
        workspace=s["ws"],
        environment=Environment.objects.get(workspace=s["ws"], kind=env),
        key=key,
        value=value if value is not None else {"rows": [{"name": "ds1"}]},
        version=3,
        sensitive=sensitive,
        updated_at=now - age,
        expires_at=now + ttl if ttl else None,
    )


def test_a_key_reads_the_last_published_result_without_launching_anything(store):
    _, _, raw = active_key(store)
    publish_cache(store)
    r = read(raw)
    assert r.status_code == 200
    body = r.json()
    assert body["value"] == {"rows": [{"name": "ds1"}]} and body["version"] == 3 and body["key"] == KEY
    assert 295 <= body["age_seconds"] <= 310 and body["expires_at"] is None
    assert r["Cache-Control"] == "private, no-store"
    from runs.models import WorkflowRun

    assert not WorkflowRun.objects.exists()  # lecture seule


def test_missing_expired_or_unpublished_cache_answers_404(store):
    _, _, raw = active_key(store)
    assert read(raw).json()["code"] == "no_cache"  # le workflow ne publie pas de cache
    publish_cache(store, ttl=timedelta(seconds=-1))  # déjà périmé
    r = read(raw)
    assert r.status_code == 404 and r.json()["code"] == "no_cache"
    CacheEntry.objects.all().delete()
    assert read(raw).status_code == 404  # jamais encore écrit


def test_a_sensitive_entry_is_never_served(store):
    _, _, raw = active_key(store)
    publish_cache(store, sensitive=True, value={"secret": "x"})
    r = read(raw)
    assert r.status_code == 403 and r.json()["code"] == "sensitive" and "secret" not in r.content.decode()


def test_the_guards_of_a_launch_apply_to_a_read(store):
    sub, _, raw = active_key(store)  # plan « libre » : environnement test seulement
    publish_cache(store, env="prod")
    assert read(raw, env="prod").status_code == 403  # environnement hors plan
    assert read(raw, env="").status_code == 400 and read(raw, env="staging").status_code == 400
    assert read(raw, workflow="inconnu").status_code == 404  # hors produit
    assert read(raw, product="autre").status_code == 404 and read(raw, ws="ailleurs").status_code == 404
    assert read(None).status_code == 401 and read("fxs_faux").status_code == 401
    sub.status = "suspended"
    sub.save()
    assert read(raw).status_code == 403  # souscription inactive


def test_the_environments_do_not_share_their_cache(store):
    _, _, raw = active_key(store, environments=["test", "prod"])
    publish_cache(store, env="prod", value={"v": "prod"})
    assert read(raw, env="test").status_code == 404
    assert read(raw, env="prod").json()["value"] == {"v": "prod"}


def test_reads_have_their_own_quota_and_are_logged_without_the_value(store):
    sub, _, raw = active_key(store, per_minute=2)
    publish_cache(store, value={"marqueur": "valeur-visible-seulement-au-lecteur"})
    assert [read(raw).status_code for _ in range(3)] == [200, 200, 429]
    assert UsageEvent.objects.filter(subscription=sub, outcome="cache_read").count() == 2
    assert not UsageEvent.objects.filter(
        subscription=sub, outcome="accepted"
    ).exists()  # le quota des lancements est intact
    from audit.models import AuditEvent

    blob = " ".join(str(e.data) for e in AuditEvent.objects.all()) + " ".join(
        str(vars(u)) for u in UsageEvent.objects.all()
    )
    assert "valeur-visible" not in blob


def search(raw, q):
    return APIClient().get(
        f"{BASE}/store/p1/workflows/hello/cache/", {"environment": "test", "q": q}, HTTP_AUTHORIZATION=f"Bearer {raw}"
    )


def test_q_keeps_only_the_matching_items_and_says_how_many(store):
    _, _, raw = active_key(store)
    publish_cache(
        store, value={"rows": [{"name": "ds-prod-01"}, {"name": "DS-Test-02"}, {"name": "backup"}], "generated": "x"}
    )
    whole = read(raw).json()
    assert len(whole["value"]["rows"]) == 3 and "filter" not in whole
    body = search(raw, "DS-").json()
    assert [i["name"] for i in body["value"]["rows"]] == ["ds-prod-01", "DS-Test-02"]  # sans tenir compte de la casse
    assert body["value"]["generated"] == "x"  # ce qui n'est pas une liste est rendu tel quel
    assert body["filter"] == {"q": "DS-", "total": 3, "kept": 2}


def test_q_filters_a_list_value_and_a_blank_q_filters_nothing(store):
    _, _, raw = active_key(store)
    publish_cache(store, value=["alpha", "beta", "gamma"])
    assert search(raw, "ta").json()["value"] == ["beta"]
    assert search(raw, "zzz").json()["value"] == []  # aucune correspondance : liste vide, pas d'erreur
    blank = search(raw, "  ").json()
    assert blank["value"] == ["alpha", "beta", "gamma"] and "filter" not in blank


def test_a_search_is_one_read_and_a_long_q_is_cut_not_refused(store):
    sub, _, raw = active_key(store)
    publish_cache(store, value=["x" * 300, "y"])
    r = search(raw, "x" * 500)
    assert r.status_code == 200 and len(r.json()["filter"]["q"]) == 100
    assert UsageEvent.objects.filter(subscription=sub, outcome="cache_read").count() == 1
