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


def search_in(raw, q, fields):
    return APIClient().get(
        f"{BASE}/store/p1/workflows/hello/cache/",
        {"environment": "test", "q": q, "fields": fields},
        HTTP_AUTHORIZATION=f"Bearer {raw}",
    )


NETWORKS = {
    "reseaux": [
        {"id": "dvportgroup-1", "name": "SEG_ZAMENHOF", "type": "DISTRIBUTED_PORTGROUP"},
        {"id": "dvportgroup-2", "name": "SEG_ALLARD", "type": "DISTRIBUTED_PORTGROUP"},
        {"id": "network-3", "name": "VM Network", "type": "STANDARD_PORTGROUP"},
    ],
    "resume": {"reseaux": 3},
}


def test_fields_restrict_the_search_to_the_named_field(store):
    _, _, raw = active_key(store)
    publish_cache(store, value=NETWORKS)
    assert len(search(raw, "portgroup").json()["value"]["reseaux"]) == 3  # sans fields : tout l'élément est cherché
    body = search_in(raw, "portgroup", "name").json()
    assert body["value"]["reseaux"] == []  # « portgroup » n'est dans aucun nom
    assert body["filter"] == {"q": "portgroup", "total": 3, "kept": 0, "fields": ["name"]}
    body = search_in(raw, "zamen", "name").json()
    assert [i["id"] for i in body["value"]["reseaux"]] == ["dvportgroup-1"]
    assert body["value"]["resume"] == {"reseaux": 3}  # ce qui n'est pas une liste est rendu tel quel


def test_several_fields_are_searched_together_and_an_unknown_field_matches_nothing(store):
    _, _, raw = active_key(store)
    publish_cache(store, value=NETWORKS)
    kept = search_in(raw, "network", "name, id,  ,id").json()
    assert kept["filter"]["fields"] == ["name", "id"]  # espaces, vides et doublons écartés
    assert [i["id"] for i in kept["value"]["reseaux"]] == ["network-3"]
    assert search_in(raw, "zamen", "nom_inconnu").json()["value"]["reseaux"] == []
    assert "fields" not in search(raw, "zamen").json()["filter"]  # sans fields : pas de clé fields


def test_fields_are_bounded_and_ignored_without_q(store):
    _, _, raw = active_key(store)
    publish_cache(store, value=NETWORKS)
    many = ",".join(f"f{i}" for i in range(20))
    assert len(search_in(raw, "x", many).json()["filter"]["fields"]) == 5
    whole = (
        APIClient()
        .get(
            f"{BASE}/store/p1/workflows/hello/cache/",
            {"environment": "test", "fields": "name"},
            HTTP_AUTHORIZATION=f"Bearer {raw}",
        )
        .json()
    )
    assert len(whole["value"]["reseaux"]) == 3 and "filter" not in whole


def search_lists(raw, q, lists, fields=""):
    return APIClient().get(
        f"{BASE}/store/p1/workflows/hello/cache/",
        {"environment": "test", "q": q, "in": lists, "fields": fields},
        HTTP_AUTHORIZATION=f"Bearer {raw}",
    )


INVENTORY = {
    "hotes": [{"name": "op-esxi-01"}, {"name": "op-esxi-02"}],
    "reseaux": [{"name": "SEG_ESXI_MGMT"}, {"name": "SEG_ALLARD"}, {"name": "VM Network"}],
    "resume": {"hotes": 2},
}


def test_in_filters_only_the_named_list_and_leaves_the_others_untouched(store):
    _, _, raw = active_key(store)
    publish_cache(store, value=INVENTORY)
    everywhere = search(raw, "esxi").json()
    assert (
        len(everywhere["value"]["hotes"]) == 2 and len(everywhere["value"]["reseaux"]) == 1
    )  # sans in : toutes les listes
    body = search_lists(raw, "esxi", "reseaux").json()
    assert [i["name"] for i in body["value"]["reseaux"]] == ["SEG_ESXI_MGMT"]
    assert len(body["value"]["hotes"]) == 2  # une autre liste est rendue telle quelle
    assert body["value"]["resume"] == {"hotes": 2}
    assert body["filter"] == {"q": "esxi", "total": 3, "kept": 1, "in": ["reseaux"]}  # seuls les réseaux comptent


def test_in_combines_with_fields_and_an_unknown_list_filters_nothing(store):
    _, _, raw = active_key(store)
    publish_cache(store, value=INVENTORY)
    body = search_lists(raw, "allard", "reseaux", fields="name").json()
    assert [i["name"] for i in body["value"]["reseaux"]] == ["SEG_ALLARD"]
    assert body["filter"] == {"q": "allard", "total": 3, "kept": 1, "fields": ["name"], "in": ["reseaux"]}
    none = search_lists(raw, "allard", "inconnue").json()
    assert len(none["value"]["reseaux"]) == 3 and none["filter"]["total"] == 0  # rien n'est filtré, rien n'est compté


def test_in_has_no_effect_when_the_value_is_itself_a_list(store):
    _, _, raw = active_key(store)
    publish_cache(store, value=["alpha", "beta"])
    assert search_lists(raw, "alp", "reseaux").json()["value"] == ["alpha"]


DEEP = {
    "inventaire": {
        "reseaux": [
            {
                "name": "net-a",
                "config": {"vlan": "121", "zone": "DMZ"},
                "interfaces": [{"nom": "eth0"}, {"nom": "mgmt0"}],
            },
            {"name": "net-b", "config": {"vlan": "450"}, "interfaces": [{"nom": "eth1"}]},
            {"name": "net-c", "interfaces": []},
        ],
        "hotes": [{"name": "esx-1", "config": {"vlan": "121"}}],
    },
    "reseaux": [{"name": "autre", "config": {"vlan": "121"}}],
}


def names(body, *path):
    node = body["value"]
    for key in path:
        node = node[key]
    return [i["name"] for i in node]


def test_a_dotted_field_searches_a_sub_object_and_an_array_of_objects(store):
    _, _, raw = active_key(store)
    publish_cache(store, value=DEEP)
    body = search_lists(raw, "121", "inventaire.reseaux", fields="config.vlan").json()  # sous-objet
    assert names(body, "inventaire", "reseaux") == ["net-a"]
    assert body["filter"] == {
        "q": "121",
        "total": 3,
        "kept": 1,
        "fields": ["config.vlan"],
        "in": ["inventaire.reseaux"],
    }
    body = search_lists(
        raw, "MGMT", "inventaire.reseaux", fields="interfaces.nom"
    ).json()  # tableau : un élément suffit
    assert names(body, "inventaire", "reseaux") == ["net-a"]
    both = search_lists(raw, "e", "inventaire.reseaux", fields="interfaces.nom, config.zone").json()
    assert names(both, "inventaire", "reseaux") == ["net-a", "net-b"]  # eth0 / eth1 ; net-c : tableau vide, pas de zone


def test_a_dotted_list_path_filters_only_that_nested_list(store):
    _, _, raw = active_key(store)
    publish_cache(store, value=DEEP)
    body = search_lists(raw, "net-b", "inventaire.reseaux").json()
    assert names(body, "inventaire", "reseaux") == ["net-b"]
    assert len(body["value"]["inventaire"]["hotes"]) == 1  # l'autre liste du même objet : intacte
    assert names(body, "reseaux") == ["autre"]  # la liste du premier niveau : intacte
    assert body["filter"]["total"] == 3
    several = search_lists(raw, "121", "inventaire.hotes,reseaux", fields="config.vlan").json()
    assert names(several, "inventaire", "hotes") == ["esx-1"] and names(several, "reseaux") == ["autre"]
    assert len(several["value"]["inventaire"]["reseaux"]) == 3 and several["filter"]["total"] == 2


def test_malformed_or_too_deep_paths_are_dropped_and_missing_paths_match_nothing(store):
    _, _, raw = active_key(store)
    publish_cache(store, value=DEEP)
    body = search_lists(raw, "net", "inventaire.reseaux", fields="a..b, a.b.c.d.e, name").json()
    assert body["filter"]["fields"] == ["name"]  # « a..b » et un chemin de 5 niveaux sont écartés
    assert (
        names(search_lists(raw, "x", "inventaire.reseaux", fields="config.absent").json(), "inventaire", "reseaux")
        == []
    )
    assert (
        search_lists(raw, "net", "inventaire.hotes.name").json()["filter"]["total"] == 0
    )  # pas une liste : rien n'est filtré


def test_the_guide_example_reads_what_the_route_really_answers(store):
    """`examples.form_source_search` du guide MCP lit la réponse réelle de la route : un libellé et un identifiant par réseau gardé."""
    from triggers import lookups
    from workflows.mcp_design_guide import FORM_SEARCH_EXAMPLE

    _, _, raw = active_key(store)
    value = {
        "inventaire": {
            "reseaux": [
                {"id": "dvportgroup-1", "name": "SEG_ZAMENHOF", "config": {"vlan": "121"}},
                {"id": "dvportgroup-2", "name": "SEG_ALLARD", "config": {"vlan": "450"}},
            ]
        }
    }
    publish_cache(store, value=value)
    source = FORM_SEARCH_EXAMPLE["sections"][0]["fields"][0]["source"]
    reply = search_lists(raw, "121", "inventaire.reseaux", fields="name,config.vlan").json()
    assert lookups.to_options(reply, source) == [{"value": "dvportgroup-1", "label": "SEG_ZAMENHOF"}]
