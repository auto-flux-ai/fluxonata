"""Tableaux de bord partagés par espace (ADR 0045) : droits, validation, rafraîchissement par le worker, sources, état d'erreur neutre."""

import json
import threading
from datetime import timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from django.utils import timezone

from audit.models import AuditEvent
from dashboards import refresh, sources
from dashboards.models import Dashboard, Widget, WidgetSnapshot
from runs.models import WorkflowRun
from tenancy.models import Role
from tests.conftest import client_for, make_user
from tests.wf_helpers import ACTIONS, launch, make_action, node, publish
from vault.models import Connection, Secret

BASE = "/api/v1/workspaces/team-a/dashboards/"
SALES = [{"mois": "Jan", "ventes": 3, "interne": {"x": 1}}, {"mois": "Fév", "ventes": 5}, "pas une ligne"]


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path.startswith("/boom"):
            code, out = 500, {"error": "secret internal detail"}
        elif self.path.startswith("/sales"):
            code, out = 200, {"data": {"rows": SALES}}
        elif self.path.startswith("/count"):
            code, out = 200, {"stats": {"open": 7}}
        else:
            code, out = 404, {}
        data = json.dumps(out).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *a):
        pass


@pytest.fixture
def server(settings):
    srv = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    settings.ORCH_EGRESS_ALLOWLIST = "127.0.0.1"
    yield f"http://127.0.0.1:{srv.server_port}"
    srv.shutdown()


@pytest.fixture
def ws(world, server):
    ws = world["ws_a"]
    s = Secret(workspace=ws, name="tok")
    s.set_value("sekret-token-123")
    s.save()
    Connection.objects.create(
        workspace=ws, name="svc", label="Svc", kind="http_bearer", config={"base_url": server}, secret=s
    )
    return ws


def kpi(**kw):
    return {
        "key": "echecs",
        "kind": "kpi",
        "title": "Échecs",
        "source": {"type": "metric", "name": "runs_failed", "days": 7},
        "display": {"unit": "", "thresholds": [{"when": "gte", "value": 1, "tone": "bad"}]},
        **kw,
    }


def sales(**kw):
    return {
        "key": "ventes",
        "kind": "chart",
        "title": "Ventes",
        "source": {"type": "http", "connection": "svc", "path": "/sales", "value_path": "data.rows"},
        "display": {"kind": "bar", "x": "mois", "y": ["ventes"]},
        "refresh_seconds": 60,
        **kw,
    }


def body(*widgets, **kw):
    return {"name": "Exploitation", "description": "", "is_home": False, "widgets": list(widgets), **kw}


def make(client, name="Exploitation"):
    r = client.post(BASE, {"name": name}, format="json")
    assert r.status_code == 201, r.data
    return r.data["slug"]


def put(client, slug, definition):
    return client.put(f"{BASE}{slug}/", definition, format="json")


def details(r) -> dict:
    """The problems of a refused request, as the API handler shapes them (`error.details`)."""
    return r.data["error"]["details"]


def figure(data):
    """A figure's snapshot without its history of readings (tested apart)."""
    return {k: v for k, v in data.items() if k != "history"}


def drain_refresh():
    n = 0
    while refresh.process_one("w1"):
        n += 1
    return n


# -- droits ---------------------------------------------------------------------------------------------------------------------


def test_everyone_who_may_view_reads_the_dashboards_and_only_a_publisher_changes_them(ws, world):
    designer, viewer = client_for(world["designer"]), client_for(world["viewer"])
    slug = make(designer)
    assert put(designer, slug, body(kpi())).status_code == 200
    assert [d["slug"] for d in viewer.get(BASE).data["results"]] == [slug]
    got = viewer.get(f"{BASE}{slug}/").data
    assert got["can_edit"] is False and got["widgets"][0]["snapshot"]["status"] == "pending"
    assert designer.get(f"{BASE}{slug}/").data["can_edit"] is True
    assert viewer.post(BASE, {"name": "x"}, format="json").status_code == 403
    assert put(viewer, slug, body(kpi())).status_code == 403
    assert viewer.delete(f"{BASE}{slug}/").status_code == 403
    assert viewer.post(f"{BASE}preview/", {"kind": "kpi", "source": kpi()["source"]}, format="json").status_code == 403


def test_a_catalogue_member_sees_only_the_published_dashboards_opened_to_the_catalogue(ws, world):
    designer = client_for(world["designer"])
    cathy = client_for(make_user("cathy", ws, Role.CATALOG))
    closed, opened, draft = make(designer, "Ferme"), make(designer, "Ouvert"), make(designer, "Brouillon")
    assert put(designer, closed, body(kpi())).status_code == 200
    assert put(designer, opened, body(kpi(), for_catalog=True)).status_code == 200
    assert put(designer, draft, body(kpi(), for_catalog=True, published=False)).status_code == 200
    assert [d["slug"] for d in cathy.get(BASE).data["results"]] == [opened]
    listed = designer.get(BASE).data["results"]
    assert {d["slug"]: [t["kind"] for t in d["tiles"]] for d in listed}[opened] == [
        "kpi"
    ]  # the miniature of the layout
    assert all({"x", "y", "w", "h"} <= set(t) for d in listed for t in d["tiles"])
    got = cathy.get(f"{BASE}{opened}/").data
    assert got["can_edit"] is False and got["for_catalog"] is True
    assert cathy.get(f"{BASE}{closed}/").status_code == 404  # no leak of the others' existence
    assert cathy.get(f"{BASE}{draft}/").status_code == 404
    assert cathy.get(f"{BASE}home/").status_code == 403  # the home page stays for those who may view
    assert cathy.post(BASE, {"name": "x"}, format="json").status_code == 403
    assert put(cathy, opened, body(kpi())).status_code == 403
    assert cathy.delete(f"{BASE}{opened}/").status_code == 403
    assert not designer.get(f"{BASE}{closed}/").data["for_catalog"]


def test_a_save_without_the_option_keeps_it_and_it_must_be_a_boolean(ws, world):
    designer = client_for(world["designer"])
    slug = make(designer)
    assert put(designer, slug, body(kpi(), for_catalog=True)).data["for_catalog"] is True
    assert put(designer, slug, body(kpi())).data["for_catalog"] is True  # absent: unchanged
    assert put(designer, slug, body(kpi(), for_catalog=False)).data["for_catalog"] is False
    assert "for_catalog" in details(put(designer, slug, body(kpi(), for_catalog="oui")))


def test_another_workspace_sees_nothing(ws, world):
    slug = make(client_for(world["designer"]))
    other = client_for(world["outsider"])
    assert other.get(BASE).status_code == 404
    assert other.get(f"{BASE}{slug}/").status_code == 404


def test_the_audit_trail_records_who_created_changed_and_deleted(ws, world):
    c = client_for(world["designer"])
    slug = make(c)
    put(c, slug, body(kpi()))
    c.delete(f"{BASE}{slug}/")
    actions = list(
        AuditEvent.objects.filter(action__startswith="dashboard.").order_by("id").values_list("action", flat=True)
    )
    assert actions == ["dashboard.created", "dashboard.updated", "dashboard.deleted"]


# -- validation -----------------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("widget", "field"),
    [
        (kpi(key="Pas Valide"), "key"),
        (kpi(kind="radar"), "kind"),
        (kpi(title=""), "title"),
        (kpi(source={"type": "metric", "name": "inconnu"}), "source.name"),
        (kpi(source={"type": "metric", "name": "runs_per_day"}), "source.name"),  # lignes, pas une valeur
        (kpi(source={"type": "http", "connection": "svc", "path": "pas-un-chemin"}), "source.path"),
        (kpi(source={"type": "http", "connection": "svc", "path": "/a/{champ}"}), "source.path"),  # aucun paramètre
        (kpi(source={"type": "sql", "connection": "base", "statement": "SELECT 1; SELECT 2"}), "source.statement"),
        (kpi(source={"type": "workflow"}), "source.workflow"),
        (kpi(display={"decimals": 9}), "display.decimals"),
        (kpi(display={"thresholds": [{"when": "gte", "value": 1, "tone": "rouge"}]}), "display.thresholds.0"),
        (kpi(refresh_seconds=5), "refresh_seconds"),
        (kpi(environment="staging"), "environment"),
        (kpi(layout={"span": 5}), "layout"),
        (kpi(layout={"x": 10, "y": 0, "w": 4, "h": 2}), "layout"),  # sort de la grille
        (kpi(layout={"x": 1, "w": 4, "h": 2}), "layout"),  # x sans y
        (kpi(layout={"x": 0, "y": 0, "w": 4, "h": 99}), "layout"),
        (sales(display={"kind": "3d"}), "display.kind"),
        (kpi(display={"trend": "oui"}), "display.trend"),
        (kpi(display={"good": "sideways"}), "display.good"),
        ({**kpi(), "kind": "gauge", "display": {"style": "triangle"}}, "display.style"),
        ({**kpi(), "kind": "gauge", "display": {"max": 0}}, "display.max"),
        ({**sales(), "kind": "list", "display": {}}, "display.title"),
        ({**sales(), "kind": "list", "display": {"title": "mois", "max_rows": 99}}, "display.max_rows"),
        (
            {**sales(), "kind": "list", "display": {"title": "mois", "badge_tones": {"x": "rose"}}},
            "display.badge_tones",
        ),
        ({**sales(), "kind": "status", "display": {}}, "display.label"),
        ({**sales(), "kind": "status", "display": {"label": "mois"}}, "display.status"),
        (
            {**sales(), "kind": "status", "display": {"label": "mois", "status": "ventes", "max_rows": 99}},
            "display.max_rows",
        ),
        (
            {**sales(), "kind": "status", "display": {"label": "mois", "status": "ventes", "tones": {"x": "rose"}}},
            "display.tones",
        ),
        ({**kpi(), "kind": "text", "source": {"type": "static"}, "display": {"text": " "}}, "display.text"),
        (
            {**kpi(), "kind": "clock", "source": {"type": "static"}, "display": {"timezone": "Mars/Olympus"}},
            "display.timezone",
        ),
        ({**kpi(), "kind": "text", "display": {"text": "x"}}, "source"),  # un texte n'a pas de source à lire
        (kpi(source={"type": "static"}), "source"),  # ... et un indicateur en a besoin
        ({**kpi(), "kind": "gauge", "source": {"type": "metric", "name": "runs_per_day"}}, "source.name"),
        (sales(display={"kind": "bar", "rows": [{"a": 1}]}), "display.rows"),
        (sales(display={"kind": "pie", "y": ["a", "b"]}), "display.y"),
        ({**sales(), "kind": "table", "display": {"columns": list("abcdefghi")}}, "display.columns"),
        ({**kpi(), "secret": "x"}, ""),
    ],
)
def test_a_malformed_widget_is_refused_with_the_field_named(ws, world, widget, field):
    c = client_for(world["designer"])
    r = put(c, make(c), body(widget))
    assert r.status_code == 400
    problems = details(r).get("widgets", {}).get("0", {})
    assert (field in problems) if field else ("widgets" in details(r))


def test_sources_must_name_things_that_exist_in_the_workspace(ws, world):
    c = client_for(world["designer"])
    slug = make(c)
    r = put(c, slug, body(sales(source={"type": "http", "connection": "nope", "path": "/sales"})))
    assert "source.connection" in details(r)["widgets"]["0"]
    r = put(c, slug, body(kpi(source={"type": "sql", "connection": "svc", "statement": "SELECT 1"})))
    assert "source.connection" in details(r)["widgets"]["0"]  # une connexion HTTP n'est pas une base
    r = put(c, slug, body(kpi(source={"type": "workflow", "workflow": "absent"})))
    assert "source.workflow" in details(r)["widgets"]["0"]
    r = put(c, slug, body(kpi(environment="dev")))
    assert "environment" in details(r)["widgets"]["0"]


def test_limits_on_widgets_and_dashboards(ws, world):
    c = client_for(world["designer"])
    slug = make(c)
    many = [kpi(key=f"w{i}") for i in range(25)]
    assert "widgets" in details(put(c, slug, body(*many)))
    assert "key" in details(put(c, slug, body(kpi(), kpi())))["widgets"]["1"]  # clé déjà prise
    assert c.post(BASE, {"name": ""}, format="json").status_code == 400


def test_only_one_dashboard_is_the_home_of_the_workspace(ws, world):
    c = client_for(world["designer"])
    a, b = make(c, "A"), make(c, "B")
    assert c.get(f"{BASE}home/").data == {"dashboard": None}
    assert put(c, a, body(is_home=True)).status_code == 200
    assert put(c, b, {**body(), "name": "B", "is_home": True}).status_code == 200
    assert Dashboard.objects.filter(workspace=ws, is_home=True).count() == 1
    assert c.get(f"{BASE}home/").data["dashboard"]["slug"] == b
    assert client_for(world["viewer"]).get(f"{BASE}home/").data["dashboard"]["slug"] == b


def test_slugs_are_unique_per_workspace(ws, world):
    c = client_for(world["designer"])
    assert make(c, "Même nom") != make(c, "Même nom")


# -- rafraîchissement -----------------------------------------------------------------------------------------------------------


def saved(ws, world, *widgets):
    c = client_for(world["designer"])
    slug = make(c)
    r = put(c, slug, body(*widgets))
    assert r.status_code == 200, r.data
    return c, slug


def test_the_web_process_serves_the_snapshot_and_the_worker_fills_it(ws, world):
    c, slug = saved(ws, world, kpi(), sales())
    assert Widget.objects.count() == 2 and WidgetSnapshot.objects.filter(status="pending").count() == 2
    assert drain_refresh() == 2
    got = c.get(f"{BASE}{slug}/").data["widgets"]
    ventes = next(w for w in got if w["key"] == "ventes")["snapshot"]
    assert ventes["status"] == "ok" and ventes["error"] == "" and ventes["fetched_at"]
    assert ventes["data"] == {
        "rows": [{"mois": "Jan", "ventes": 3}, {"mois": "Fév", "ventes": 5}]
    }  # lignes plates seulement
    echecs = next(w for w in got if w["key"] == "echecs")["snapshot"]
    assert figure(echecs["data"]) == {"value": 0, "tone": None}


def test_a_widget_is_read_once_per_interval_whatever_the_viewers(ws, world):
    _, slug = saved(ws, world, sales())
    assert drain_refresh() == 1
    for _ in range(3):  # trois lecteurs : aucune lecture de plus
        client_for(world["viewer"]).get(f"{BASE}{slug}/")
    assert drain_refresh() == 0
    snap = WidgetSnapshot.objects.get()
    assert snap.next_at > timezone.now() + timedelta(seconds=50)


def test_a_failing_source_shows_a_neutral_message_keeps_the_last_data_and_backs_off(ws, world):
    c, slug = saved(ws, world, sales())
    drain_refresh()
    Widget.objects.update(source={"type": "http", "connection": "svc", "path": "/boom"})
    snap = WidgetSnapshot.objects.get()
    snap.next_at = timezone.now()
    snap.save()
    drain_refresh()
    got = c.get(f"{BASE}{slug}/").data["widgets"][0]["snapshot"]
    assert got["status"] == "error" and got["stale"] is True
    assert "secret" not in json.dumps(got, default=str) and got["error"] == sources.message("source")
    assert got["data"] == {
        "rows": [{"mois": "Jan", "ventes": 3}, {"mois": "Fév", "ventes": 5}]
    }  # dernière valeur gardée
    snap.refresh_from_db()
    assert snap.failures == 1 and snap.next_at >= timezone.now() + timedelta(seconds=50)
    assert list(
        AuditEvent.objects.filter(action="dashboard.widget_failing").values_list("data__widget", flat=True)
    ) == ["ventes"]
    snap.next_at = timezone.now()
    snap.save()
    drain_refresh()
    assert (
        AuditEvent.objects.filter(action="dashboard.widget_failing").count() == 1
    )  # un changement d'état, pas chaque lecture


def test_recovery_is_audited_and_resets_the_failures(ws, world):
    _, slug = saved(ws, world, sales())
    Widget.objects.update(source={"type": "http", "connection": "svc", "path": "/boom"})
    drain_refresh()
    Widget.objects.update(source={"type": "http", "connection": "svc", "path": "/sales", "value_path": "data.rows"})
    WidgetSnapshot.objects.update(next_at=timezone.now())
    drain_refresh()
    snap = WidgetSnapshot.objects.get()
    assert snap.status == "ok" and snap.failures == 0 and snap.error == ""


def test_a_reply_of_the_wrong_shape_is_refused_whole(ws, world):
    _, slug = saved(ws, world, sales(source={"type": "http", "connection": "svc", "path": "/count"}))
    drain_refresh()
    snap = WidgetSnapshot.objects.get()
    assert snap.status == "error" and snap.error == sources.message("shape") and snap.data is None


def test_a_kpi_reads_a_number_in_a_reply_and_gets_the_tone_of_its_thresholds(ws, world):
    w = kpi(
        key="ouverts",
        source={"type": "http", "connection": "svc", "path": "/count", "value_path": "stats.open"},
        display={
            "thresholds": [{"when": "gte", "value": 10, "tone": "bad"}, {"when": "gte", "value": 5, "tone": "warn"}]
        },
    )
    _, slug = saved(ws, world, w)
    drain_refresh()
    assert figure(WidgetSnapshot.objects.get().data) == {"value": 7, "tone": "warn"}


def test_changing_the_source_clears_the_old_reading_but_moving_a_widget_does_not(ws, world):
    c, slug = saved(ws, world, sales())
    drain_refresh()
    assert put(c, slug, body(sales(layout={"span": 12, "height": 2}))).status_code == 200
    assert WidgetSnapshot.objects.get().data is not None
    put(
        c, slug, body(sales(source={"type": "http", "connection": "svc", "path": "/count", "value_path": "stats.open"}))
    )
    snap = WidgetSnapshot.objects.get()
    assert snap.data is None and snap.status == "pending" and snap.next_at <= timezone.now()


def test_a_dashboard_nobody_opens_is_not_refreshed_until_someone_does(ws, world):
    c, slug = saved(ws, world, sales())
    Dashboard.objects.update(last_viewed_at=timezone.now() - refresh.IDLE_AFTER - timedelta(hours=1))
    assert drain_refresh() == 0
    c.get(f"{BASE}{slug}/")  # on l'ouvre : la lecture reprend
    assert drain_refresh() == 1


def test_two_workers_never_claim_the_same_widget(ws, world):
    saved(ws, world, sales(), kpi())
    a, b = refresh.claim_next("w1"), refresh.claim_next("w2")
    assert a and b and a.pk != b.pk
    assert refresh.claim_next("w3") is None


def test_the_claim_of_a_dead_worker_is_taken_back(ws, world):
    saved(ws, world, kpi())
    row = refresh.claim_next("w1")
    assert refresh.claim_next("w2") is None  # lu par w1, pas deux fois
    WidgetSnapshot.objects.filter(pk=row.pk).update(
        heartbeat_at=timezone.now() - refresh.STALE_CLAIM - timedelta(minutes=1)
    )
    assert refresh.claim_next("w2").pk == row.pk


def test_a_viewer_may_ask_for_a_new_reading_but_not_twice_in_half_a_minute(ws, world):
    _, slug = saved(ws, world, sales())
    drain_refresh()
    viewer = client_for(world["viewer"])
    assert viewer.post(f"{BASE}{slug}/widgets/ventes/refresh/").status_code == 429  # vient d'être lu
    WidgetSnapshot.objects.update(fetched_at=timezone.now() - timedelta(minutes=2))
    assert viewer.post(f"{BASE}{slug}/widgets/ventes/refresh/").status_code == 202
    assert drain_refresh() == 1
    assert viewer.post(f"{BASE}{slug}/widgets/inconnu/refresh/").status_code == 404


# -- sources ---------------------------------------------------------------------------------------------------------------------


def test_the_internal_indicators_count_the_runs_of_the_environment(ws, world):
    for slug in ACTIONS:
        make_action(ws, slug)
    v = publish(ws, "bilan", [node("e", action="echo", inputs={"value": "x"})], [], user=world["designer"])
    run = launch(ws, v, world["designer"])
    WorkflowRun.objects.filter(pk=run.pk).update(status="failed")
    w = kpi(environment="test", source={"type": "metric", "name": "runs_failed", "days": 7})
    per_day = sales(
        key="parjour",
        environment="test",
        source={"type": "metric", "name": "runs_per_day"},
        display={"kind": "line", "x": "day", "y": ["failed"]},
    )
    _, slug = saved(ws, world, w, per_day)
    drain_refresh()
    got = {x.widget.key: x.data for x in WidgetSnapshot.objects.select_related("widget")}
    assert figure(got["echecs"]) == {"value": 1, "tone": "bad"}
    assert got["parjour"]["rows"][0]["failed"] == 1


def test_a_widget_can_show_the_last_successful_result_of_a_workflow(ws, world):
    for slug in ACTIONS:
        make_action(ws, slug)
    v = publish(ws, "bilan", [node("e", action="echo", inputs={"value": "x"})], [], user=world["designer"])
    old, new = launch(ws, v, world["designer"]), launch(ws, v, world["designer"])
    now = timezone.now()
    WorkflowRun.objects.filter(pk=old.pk).update(
        status="succeeded", outputs={"total": 1}, finished_at=now - timedelta(hours=2)
    )
    WorkflowRun.objects.filter(pk=new.pk).update(status="succeeded", outputs={"total": 42}, finished_at=now)
    w = kpi(environment="test", source={"type": "workflow", "workflow": "bilan", "value_path": "total"}, display={})
    saved(ws, world, w)
    drain_refresh()
    assert figure(WidgetSnapshot.objects.get().data) == {"value": 42, "tone": None}
    WorkflowRun.objects.all().update(status="failed")  # plus aucun résultat réussi
    WidgetSnapshot.objects.update(next_at=timezone.now())
    drain_refresh()
    assert WidgetSnapshot.objects.get().error == sources.message("workflow")


@pytest.fixture
def db_ws(ws, settings):
    db = dict(settings.DATABASES["default"])
    host = db.get("HOST") or "127.0.0.1"
    settings.ORCH_EGRESS_ALLOWLIST = f"{host},127.0.0.1,localhost"
    s = Secret(workspace=ws, name="dbpw")
    s.set_value(db.get("PASSWORD") or "x")
    s.save()
    Connection.objects.create(
        workspace=ws,
        name="base",
        label="Base",
        kind="postgres",
        secret=s,
        config={
            "host": host,
            "port": str(db.get("PORT") or 5432),
            "database": db["NAME"],
            "username": db["USER"],
            "sslmode": "prefer",
        },
    )
    return ws


def test_a_widget_can_read_a_database_in_read_only_without_an_audit_line_per_reading(db_ws, world):
    count = kpi(key="nb", source={"type": "sql", "connection": "base", "statement": "SELECT 41 + 1 AS n"}, display={})
    table = {
        "key": "lignes",
        "kind": "table",
        "title": "T",
        "source": {
            "type": "sql",
            "connection": "base",
            "statement": "SELECT 'a' AS nom, 2.50 AS prix UNION ALL SELECT 'b', 3",
        },
        "display": {},
    }
    graph = sales(
        key="g",
        source={"type": "sql", "connection": "base", "statement": "SELECT 'a' AS nom, 2.50 AS prix"},
        display={"kind": "bar", "x": "nom", "y": ["prix"]},
    )
    saved(db_ws, world, count, table, graph)
    drain_refresh()
    got = {x.widget.key: x.data for x in WidgetSnapshot.objects.select_related("widget")}
    assert figure(got["nb"]) == {"value": 42, "tone": None}
    assert got["lignes"] == {"columns": ["nom", "prix"], "rows": [{"nom": "a", "prix": 2.5}, {"nom": "b", "prix": 3}]}
    assert got["g"]["rows"] == [{"nom": "a", "prix": 2.5}]  # le texte numérique d'une base devient un nombre
    assert not AuditEvent.objects.filter(action="sql.query").exists()


def test_a_query_that_writes_is_refused_by_the_database(db_ws, world):
    w = kpi(key="ecrit", source={"type": "sql", "connection": "base", "statement": "DELETE FROM auth_user"}, display={})
    saved(db_ws, world, w)
    drain_refresh()
    snap = WidgetSnapshot.objects.get()
    assert snap.status == "error" and "auth_user" not in snap.error


# -- aperçu et formes ------------------------------------------------------------------------------------------------------------


def test_the_preview_shapes_a_pasted_sample_without_any_call(ws, world):
    c = client_for(world["designer"])
    src = {"type": "http", "connection": "svc", "path": "/sales", "value_path": "data.rows"}
    r = c.post(
        f"{BASE}preview/",
        {"kind": "chart", "source": src, "display": {"kind": "bar"}, "sample": {"data": {"rows": SALES}}},
        format="json",
    )
    assert r.data == {"data": {"rows": [{"mois": "Jan", "ventes": 3}, {"mois": "Fév", "ventes": 5}]}}
    r = c.post(
        f"{BASE}preview/",
        {"kind": "chart", "source": src, "display": {"kind": "bar"}, "sample": {"autre": 1}},
        format="json",
    )
    assert r.data["problem"] == sources.message("shape")
    r = c.post(
        f"{BASE}preview/",
        {"kind": "chart", "source": {"type": "http"}, "display": {"kind": "bar"}, "sample": {}},
        format="json",
    )
    assert r.data["problems"]


def test_shapes_of_the_widgets():
    assert sources.shape("kpi", {}, {"type": "http"}, 12.5) == {"value": 12.5, "tone": None}
    assert sources.shape("kpi", {}, {"type": "http"}, "12,5") == {"value": 12.5, "tone": None}
    assert sources.shape("kpi", {}, {"type": "http"}, "texte")["value"] == "texte"
    assert sources.shape("kpi", {}, {"type": "sql"}, {"rows": [{"n": "3"}]})["value"] == 3
    assert sources.shape("kpi", {}, {"type": "metric"}, None) == {"value": None, "tone": None}  # pas encore de donnée
    for bad in ({"a": 1}, [1], None):
        with pytest.raises(sources.SourceError):
            sources.shape("kpi", {}, {"type": "http"}, bad)
    big = [{"n": i, **{f"c{j}": j for j in range(25)}} for i in range(500)]
    rows = sources.shape("chart", {}, {"type": "http"}, big)["rows"]
    assert len(rows) == 200 and len(rows[0]) == 20  # bornes des graphiques
    table = sources.shape("table", {"columns": ["n"], "max_rows": 3}, {"type": "http"}, big)
    assert table == {"columns": ["n"], "rows": [{"n": 0}, {"n": 1}, {"n": 2}]}
    with pytest.raises(sources.SourceError):
        sources.check_size({"rows": [{"t": "x" * 200}] * 600})


def test_thresholds_apply_in_the_order_given():
    th = [
        {"when": "gte", "value": 10, "tone": "bad"},
        {"when": "gte", "value": 5, "tone": "warn"},
        {"when": "lt", "value": 5, "tone": "ok"},
    ]
    assert [sources.tone_of(v, th) for v in (12, 5, 4, "texte", None)] == ["bad", "warn", "ok", None, None]


# -- brouillons ------------------------------------------------------------------------------------------------------------------


def test_a_draft_is_seen_by_editors_only_and_a_save_never_publishes_it(ws, world):
    c, viewer = client_for(world["designer"]), client_for(world["viewer"])
    slug = make(c)
    assert put(c, slug, body(kpi(), published=False)).data["published"] is False
    assert viewer.get(BASE).data["results"] == [] and viewer.get(f"{BASE}{slug}/").status_code == 404
    assert [d["published"] for d in c.get(BASE).data["results"]] == [False]
    assert put(c, slug, body(kpi())).data["published"] is False  # sans le champ : l'état ne change pas
    assert put(c, slug, body(kpi(), published=True)).data["published"] is True
    assert [d["slug"] for d in viewer.get(BASE).data["results"]] == [slug]
    actions = list(
        AuditEvent.objects.filter(action__in=["dashboard.published", "dashboard.unpublished"])
        .order_by("id")
        .values_list("action", flat=True)
    )
    assert actions == ["dashboard.unpublished", "dashboard.published"]


def test_a_draft_cannot_be_the_home_page(ws, world):
    c = client_for(world["designer"])
    r = put(c, make(c), body(is_home=True, published=False))
    assert r.status_code == 400 and "is_home" in details(r)


def test_widgets_are_placed_freely_on_a_12_column_grid_and_legacy_or_missing_positions_are_flowed(ws, world):
    a = kpi(key="a", layout={"x": 0, "y": 0, "w": 4, "h": 2})
    b = kpi(key="b", layout={"x": 8, "y": 3, "w": 4, "h": 2})  # position libre, avec un vide
    c_ = kpi(key="c", layout={"span": 6, "height": 1})  # ancienne forme : placée au premier endroit libre
    d_ = kpi(key="d")  # sans placement : 6 x 4 au premier endroit libre
    c, slug = saved(ws, world, a, b, c_, d_)
    got = {w["key"]: w["layout"] for w in c.get(f"{BASE}{slug}/").data["widgets"]}
    assert got["a"] == {"x": 0, "y": 0, "w": 4, "h": 2} and got["b"] == {"x": 8, "y": 3, "w": 4, "h": 2}
    assert got["c"] == {"x": 4, "y": 0, "w": 6, "h": 3}
    assert got["d"]["w"] == 6 and got["d"]["h"] == 4 and got["d"]["y"] >= 2


def test_overlapping_widgets_are_refused_and_a_move_keeps_the_reading(ws, world):
    c, slug = saved(ws, world, sales(layout={"x": 0, "y": 0, "w": 6, "h": 4}))
    drain_refresh()
    twin = kpi(key="deux", layout={"x": 5, "y": 1, "w": 4, "h": 2})
    r = put(c, slug, body(sales(layout={"x": 0, "y": 0, "w": 6, "h": 4}), twin))
    assert r.status_code == 400 and "layout" in details(r)["widgets"]["1"]
    assert put(c, slug, body(sales(layout={"x": 6, "y": 2, "w": 6, "h": 4}))).status_code == 200
    assert WidgetSnapshot.objects.get().data is not None  # déplacer ne relit rien


def test_a_gauge_keeps_its_last_readings_for_the_sparkline_and_the_trend(ws, world):
    gauge = {
        **kpi(key="taux"),
        "kind": "gauge",
        "title": "Taux",
        "refresh_seconds": 60,
        "display": {"style": "bar", "max": 20},
    }
    gauge["source"] = {"type": "http", "connection": "svc", "path": "/count", "value_path": "stats.open"}
    c, slug = saved(ws, world, gauge)
    c.get(f"{BASE}{slug}/")  # ouvert : donc lu
    drain_refresh()
    WidgetSnapshot.objects.update(next_at=timezone.now())
    drain_refresh()
    data = WidgetSnapshot.objects.get().data
    assert data["value"] == 7 and data["history"] == [7, 7]
    WidgetSnapshot.objects.update(data={"value": 1, "history": list(range(30))}, next_at=timezone.now())
    drain_refresh()
    assert len(WidgetSnapshot.objects.get().data["history"]) == 24  # bornée


def test_a_list_keeps_only_the_columns_it_shows_and_the_rows_it_may(ws, world):
    lst = {**sales(key="top"), "kind": "list", "display": {"title": "mois", "value": "ventes", "max_rows": 1}}
    c, slug = saved(ws, world, lst)
    c.get(f"{BASE}{slug}/")
    drain_refresh()
    rows = WidgetSnapshot.objects.get().data["rows"]
    assert len(rows) == 1 and set(rows[0]) == {"mois", "ventes"}


def test_a_status_mosaic_keeps_the_name_the_state_and_the_detail_of_each_tile(ws, world):
    tiles = {
        **sales(key="etat"),
        "kind": "status",
        "display": {"label": "mois", "status": "ventes", "detail": "interne", "max_rows": 2},
    }
    c, slug = saved(ws, world, tiles)
    c.get(f"{BASE}{slug}/")
    drain_refresh()
    rows = WidgetSnapshot.objects.get().data["rows"]
    assert [set(r) for r in rows] == [{"mois", "ventes", "interne"}] * 2  # at most max_rows tiles, three columns each


def test_a_column_can_be_a_path_through_an_object_of_the_row():
    from dashboards import sources

    body = [
        {"cve": {"id": "CVE-1", "score": {"v": 9.8}}, "autre": 1},
        {"cve": {"id": "CVE-2"}, "autre": 2},
        {"cve.id": "litteral", "cve": {"id": "ignore"}},
    ]
    display = {"columns": ["cve.id", "cve.score.v", "autre"]}
    got = sources.shape("table", display, {"type": "http", "value_path": ""}, body)["rows"]
    assert got == [
        {"cve.id": "CVE-1", "cve.score.v": 9.8, "autre": 1},
        {"cve.id": "CVE-2", "cve.score.v": None, "autre": 2},
        {"cve.id": "litteral", "cve.score.v": None, "autre": None},  # a key holding the dotted name wins
    ]
    state = sources.shape(
        "status", {"label": "cve.id", "status": "cve.state"}, {"type": "http"}, [{"cve": {"id": "a", "state": "OK"}}]
    )
    assert state["rows"] == [{"cve.id": "a", "cve.state": "OK"}]
    assert sources.path_columns({"title": "plain", "columns": ["a.b"], "y": ["c.d"]}) == ["a.b", "c.d"]


def test_a_text_and_a_clock_read_nothing_and_are_never_claimed(ws, world):
    note = {
        **kpi(key="note"),
        "kind": "text",
        "title": "Consigne",
        "source": {"type": "static"},
        "display": {"text": "Astreinte : 06 00 00 00 00", "tone": "warn"},
    }
    clock = {
        **kpi(key="heure"),
        "kind": "clock",
        "title": "Paris",
        "source": {"type": "static"},
        "display": {"timezone": "Europe/Paris", "format": "time"},
    }
    c, slug = saved(ws, world, note, clock)
    assert drain_refresh() == 0
    got = c.get(f"{BASE}{slug}/").data["widgets"]
    assert {w["key"]: w["snapshot"]["status"] for w in got} == {"note": "ok", "heure": "ok"}
    r = c.post(
        f"{BASE}preview/", {"kind": "text", "source": {"type": "static"}, "display": {"text": "Bonjour"}}, format="json"
    )
    assert r.data == {"data": {}}
