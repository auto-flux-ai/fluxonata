"""Déclencheur « flux RSS / Atom » : lecture sûre, nouveaux éléments, filtre évolutif, plafond horaire, requête conditionnelle, essai sans rien lancer."""

import json
import threading
from datetime import UTC, datetime, timedelta
from email.utils import format_datetime
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from runs.models import WorkflowRun
from tests.conftest import client_for
from tests.wf_helpers import ACTIONS, make_action, node, publish, schema
from triggers import feeds, poller
from triggers.models import PollTrigger

BASE = "/api/v1/workspaces/team-a"
SERVE: dict = {}
NOW = datetime.now(UTC)


def rss(*entries, title="Statut réseau"):
    items = "".join(
        f"<item><title>{t}</title><link>https://exemple.test/{g}</link><guid>{g}</guid><description>{d}</description>"
        f"<pubDate>{format_datetime(NOW - timedelta(minutes=m))}</pubDate>"
        + "".join(f"<category>{c}</category>" for c in cats)
        + "</item>"
        for g, t, d, m, cats in entries
    )
    return f'<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel><title>{title}</title>{items}</channel></rss>'.encode()


def atom(*entries):
    body = "".join(
        f'<entry><id>{g}</id><title>{t}</title><link rel="alternate" href="https://exemple.test/{g}"/><summary>{d}</summary>'
        f"<updated>{(NOW - timedelta(minutes=m)).isoformat()}</updated><author><name>Anne</name></author>"
        + "".join(f'<category term="{c}"/>' for c in cats)
        + "</entry>"
        for g, t, d, m, cats in entries
    )
    return (
        f'<?xml version="1.0"?><feed xmlns="http://www.w3.org/2005/Atom"><title>Flux Atom</title>{body}</feed>'.encode()
    )


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        SERVE.setdefault("hits", []).append(dict(self.headers))
        if SERVE.get("etag") and self.headers.get("If-None-Match") == SERVE["etag"]:
            self.send_response(304)
            self.end_headers()
            return
        if SERVE.get("redirect") and self.path == "/start":
            self.send_response(302)
            self.send_header("Location", SERVE["redirect"])
            self.end_headers()
            return
        data = SERVE.get("body", b"")
        self.send_response(SERVE.get("status", 200))
        self.send_header("Content-Type", "application/xml")
        if SERVE.get("etag"):
            self.send_header("ETag", SERVE["etag"])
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
    SERVE.clear()
    yield f"http://127.0.0.1:{srv.server_port}"
    srv.shutdown()


@pytest.fixture
def ws(world, server):
    ws = world["ws_a"]
    for slug in ACTIONS:
        make_action(ws, slug)
    publish(
        ws,
        "analyse-flux",
        [node("e", action="echo", inputs={"value": "{{ inputs.item.title }}"})],
        [],
        inputs=schema(["item"], item={"type": "object"}),
        user=world["designer"],
    )
    return ws


def create(world, server, **extra):
    body = {
        "name": "Statut réseau",
        "workflow": "analyse-flux",
        "source": "feed",
        "request": {"url": f"{server}/feed"},
        "interval_seconds": 60,
        **extra,
    }
    r = client_for(world["designer"]).post(f"{BASE}/poll-triggers/", body, format="json")
    assert r.status_code == 201, r.content
    return PollTrigger.objects.get(pk=r.json()["id"])


def poll(t):
    t = PollTrigger.objects.get(pk=t.pk)
    poller.poll_once(t)
    return PollTrigger.objects.get(pk=t.pk)


ENTRIES = [
    ("g1", "Panne majeure à Paris", "Incident sur le coeur de réseau", 30, ["Réseau"]),
    ("g2", "Maintenance planifiée", "Rien à signaler", 20, ["Info"]),
    ("g3", "Panne mineure à Lyon", "Un lien est coupé", 10, ["Réseau"]),
]


# --- lecture -------------------------------------------------------------------------------------------------------------------
def test_rss_items_are_normalised_with_a_stable_id_text_only_summaries_and_dates_in_utc():
    out = feeds.parse(
        rss(
            (
                "g1",
                "Un &amp; deux",
                "&lt;p&gt;Du &lt;b&gt;texte&lt;/b&gt;&lt;script&gt;alert(1)&lt;/script&gt;&lt;/p&gt;",
                5,
                ["réseau"],
            )
        )
    )
    it = out["items"][0]
    assert (
        out["format"] == "rss" and out["title"] == "Statut réseau" and it["id"] == "g1" and it["title"] == "Un & deux"
    )
    assert (
        it["summary"] == "Du texte" and "<" not in it["summary"] and "alert" not in it["summary"]
    )  # du texte, jamais de balise ni de script
    assert it["categories"] == ["réseau"] and it["published"].endswith("+00:00") and it["feed"]["format"] == "rss"


def test_atom_entries_use_the_alternate_link_the_author_and_the_categories():
    it = feeds.parse(atom(("urn:1", "Titre", "Résumé", 3, ["a", "b"])))["items"][0]
    assert (
        it["id"] == "urn:1"
        and it["link"] == "https://exemple.test/urn:1"
        and it["author"] == "Anne"
        and it["categories"] == ["a", "b"]
    )
    assert it["feed"]["format"] == "atom" and it["published"]


def test_an_rss_1_0_rdf_feed_and_a_missing_guid_are_handled():
    rdf = (
        b'<?xml version="1.0"?><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#" xmlns="http://purl.org/rss/1.0/" xmlns:dc="http://purl.org/dc/elements/1.1/">'
        b'<channel><title>RDF</title></channel><item rdf:about="https://x.test/1"><title>Un</title><link>https://x.test/1</link><dc:date>2026-12-01T10:00:00Z</dc:date></item></rdf:RDF>'
    )
    out = feeds.parse(rdf)
    assert (
        out["format"] == "rss1"
        and out["items"][0]["id"] == "https://x.test/1"
        and out["items"][0]["published"] == "2026-12-01T10:00:00+00:00"
    )
    bare = feeds.parse(b"<rss version='2.0'><channel><item><title>Sans id</title></item></channel></rss>")["items"][0]
    assert (
        bare["id"]
        and bare["id"]
        == feeds.parse(b"<rss version='2.0'><channel><item><title>Sans id</title></item></channel></rss>")["items"][0][
            "id"
        ]
    )  # stable d'un relevé à l'autre


@pytest.mark.parametrize(
    "data, fragment",
    [
        (b"", "vide"),
        (b"pas du xml", "XML"),
        (b"<html><body>x</body></html>", "ni un flux RSS ni un flux Atom"),
        (b"<rss version='2.0'></rss>", "channel"),
        (b"x" * feeds.MAX_BYTES, "Mio"),
    ],
)
def test_an_unreadable_feed_is_a_clear_error(data, fragment):
    with pytest.raises(feeds.FeedError, match=fragment):
        feeds.parse(data)


def test_entities_and_external_references_are_never_resolved():
    bomb = (
        b'<?xml version="1.0"?><!DOCTYPE r [<!ENTITY a "AAAAAAAAAA"><!ENTITY b "&a;&a;&a;&a;&a;&a;&a;&a;&a;&a;"><!ENTITY x SYSTEM "file:///etc/passwd">]>'
        b"<rss version='2.0'><channel><item><title>&b;&x;</title><guid>1</guid></item></channel></rss>"
    )
    title = feeds.parse(bomb)["items"][0]["title"]
    assert "root:" not in title and len(title) < 50  # ni fichier local lu, ni expansion


def test_a_long_item_is_cut_and_the_list_is_bounded():
    big = rss(("g", "t" * 1000, "d" * 9000, 1, []))
    it = feeds.parse(big)["items"][0]
    assert len(it["title"]) == 300 and len(it["summary"]) == 2000
    many = rss(*[(f"g{i}", f"t{i}", "d", 1, []) for i in range(feeds.MAX_ITEMS + 50)])
    assert len(feeds.parse(many)["items"]) == feeds.MAX_ITEMS


# --- déclencheur ----------------------------------------------------------------------------------------------------------------
def test_the_first_poll_remembers_what_is_there_then_each_new_item_starts_one_run_with_its_data(ws, world, server):
    SERVE["body"] = rss(*ENTRIES[:2])
    t = create(world, server)
    t = poll(t)
    assert t.last_ok and "mémorisé" in t.last_note and WorkflowRun.objects.count() == 0
    SERVE["body"] = rss(*ENTRIES)
    t = poll(t)
    assert t.last_ok and WorkflowRun.objects.count() == 1
    run = WorkflowRun.objects.get()
    assert (
        run.inputs["item"]["title"] == "Panne mineure à Lyon"
        and run.inputs["item"]["link"] == "https://exemple.test/g3"
    )
    assert "match" not in run.inputs["item"]  # pas de filtre : pas de verdict
    t = poll(t)
    assert WorkflowRun.objects.count() == 1  # rien de nouveau : rien ne part


def test_atom_feeds_work_the_same_way(ws, world, server):
    SERVE["body"] = atom(*ENTRIES[:1])
    t = poll(create(world, server))
    SERVE["body"] = atom(*ENTRIES)
    poll(t)
    assert WorkflowRun.objects.count() == 2


def test_the_filter_keeps_what_matters_and_the_rest_is_remembered_not_reevaluated(ws, world, server):
    flt = {
        "version": 1,
        "rule": {
            "all": [
                {"field": "title", "op": "contains", "value": "panne"},
                {"field": "categories", "op": "in", "value": ["réseau"]},
            ]
        },
    }
    SERVE["body"] = rss()
    t = poll(create(world, server, item_filter=flt))
    SERVE["body"] = rss(*ENTRIES)
    t = poll(t)
    runs = list(WorkflowRun.objects.order_by("created_at"))
    assert [r.inputs["item"]["title"] for r in runs] == ["Panne majeure à Paris", "Panne mineure à Lyon"]
    assert "1 écarté(s) par le filtre" in t.last_note and t.fired_total == 2 and t.filtered_total == 1
    assert runs[0].inputs["item"]["match"]["rules"] and runs[0].inputs["item"]["match"]["score"] == 0
    assert "g2" in t.seen_ids  # l'élément écarté est mémorisé : il ne sera pas réévalué
    poll(t)
    assert WorkflowRun.objects.count() == 2


def test_scores_rank_items_and_a_minimum_score_selects_them(ws, world, server):
    flt = {
        "version": 1,
        "scoring": [
            {"rule": {"field": "title", "op": "contains", "value": "majeure"}, "points": 5},
            {"rule": {"field": "text", "op": "contains", "value": "réseau"}, "points": 2},
        ],
        "min_score": 5,
    }
    SERVE["body"] = rss()
    t = poll(create(world, server, item_filter=flt))
    SERVE["body"] = rss(*ENTRIES)
    poll(t)
    runs = list(WorkflowRun.objects.all())
    assert [r.inputs["item"]["title"] for r in runs] == ["Panne majeure à Paris"] and runs[0].inputs["item"]["match"][
        "score"
    ] == 7


def test_the_hourly_ceiling_delays_the_surplus_without_losing_it(ws, world, server):
    SERVE["body"] = rss()
    t = poll(create(world, server, max_runs_per_hour=2))
    SERVE["body"] = rss(*ENTRIES)
    t = poll(t)
    assert (
        WorkflowRun.objects.count() == 2
        and "1 en attente" in t.last_note
        and "g1" in t.seen_ids
        and "g2" in t.seen_ids
        and "g3" not in t.seen_ids
    )
    t = poll(t)
    assert WorkflowRun.objects.count() == 2  # plafond atteint dans l'heure : le troisième attend encore
    WorkflowRun.objects.update(created_at=datetime.now(UTC) - timedelta(hours=2))
    t = poll(t)
    assert WorkflowRun.objects.count() == 3 and "g3" in t.seen_ids  # une heure plus tard : il part


def test_an_unchanged_feed_answers_304_and_costs_nothing(ws, world, server):
    SERVE.update(body=rss(*ENTRIES[:1]), etag='"v1"')
    t = poll(create(world, server))
    assert t.etag == '"v1"'
    t = poll(t)
    assert t.last_ok and "inchangé" in t.last_note.lower() and SERVE["hits"][-1]["If-None-Match"] == '"v1"'
    SERVE.update(body=rss(*ENTRIES), etag='"v2"')
    t = poll(t)
    assert t.etag == '"v2"' and WorkflowRun.objects.count() == 2


def test_the_preview_reports_each_item_verdict_and_starts_nothing(ws, world, server):
    flt = {"version": 1, "rule": {"field": "title", "op": "contains", "value": "lyon"}}
    SERVE["body"] = rss()
    t = poll(create(world, server, item_filter=flt, fire_existing=True))
    SERVE["body"] = rss(*ENTRIES)
    PollTrigger.objects.filter(pk=t.pk).update(preview_next=True)
    t = poll(t)
    assert "seraient lancées" in t.last_note and WorkflowRun.objects.count() == 0
    by = {r["title"]: r for r in t.last_preview}
    assert by["Panne mineure à Lyon"]["passed"] is True and by["Panne majeure à Paris"]["passed"] is False
    assert (
        any("✖" in line for line in by["Maintenance planifiée"]["why"]) and "g1" not in t.seen_ids
    )  # un essai ne mémorise rien


def test_a_redirect_is_followed_but_each_hop_is_checked_and_an_internal_target_is_refused(ws, world, server, settings):
    SERVE.update(body=rss(*ENTRIES[:1]), redirect=f"{server}/ailleurs")
    t = create(world, server, request={"url": f"{server}/start"})
    assert poll(t).last_ok
    settings.ORCH_EGRESS_ALLOWLIST = ""
    SERVE["redirect"] = "http://169.254.169.254/latest/meta-data/"
    refused = poll(PollTrigger.objects.get(pk=t.pk))
    assert not refused.last_ok and "refus" in refused.last_note.lower()


def test_a_broken_feed_or_server_error_is_reported_and_the_trigger_keeps_going(ws, world, server):
    SERVE["body"] = b"<html>pas un flux</html>"
    t = poll(create(world, server))
    assert t.last_ok is False and "ni un flux RSS ni un flux Atom" in t.last_note and t.next_poll_at is not None
    SERVE.update(body=rss(*ENTRIES), status=500)
    assert "500" in poll(t).last_note


# --- API -------------------------------------------------------------------------------------------------------------------------
def test_the_api_validates_the_feed_url_the_filter_and_the_ceiling(ws, world, server):
    c = client_for(world["designer"])
    base = {
        "name": "x",
        "workflow": "analyse-flux",
        "source": "feed",
        "request": {"url": f"{server}/f"},
        "interval_seconds": 60,
    }
    assert c.post(f"{BASE}/poll-triggers/", {**base, "request": {"url": "ftp://x"}}, format="json").status_code == 400
    assert c.post(f"{BASE}/poll-triggers/", {**base, "request": {}}, format="json").status_code == 400
    bad = c.post(
        f"{BASE}/poll-triggers/",
        {**base, "item_filter": {"version": 1, "rule": {"field": "title", "op": "bidon", "value": 1}}},
        format="json",
    )
    assert bad.status_code == 400 and "inconnu" in json.dumps(bad.json(), ensure_ascii=False)
    assert c.post(f"{BASE}/poll-triggers/", {**base, "max_runs_per_hour": 0}, format="json").status_code == 400
    ok = c.post(
        f"{BASE}/poll-triggers/",
        {**base, "item_filter": {"version": 1, "rule": {"field": "title", "op": "contains", "value": "x"}}},
        format="json",
    )
    assert ok.status_code == 201 and ok.json()["max_runs_per_hour"] == 60 and ok.json()["id_path"] == "id"
    patched = c.patch(f"{BASE}/poll-triggers/{ok.json()['id']}/", {"item_filter": {"version": 9}}, format="json")
    assert patched.status_code == 400


def test_the_filter_checker_validates_and_says_which_sample_items_pass_and_why(ws, world):
    c = client_for(world["viewer"])
    flt = {"version": 1, "rule": {"field": "title", "op": "contains", "value": "panne"}}
    r = c.post(
        f"{BASE}/poll-triggers/filter-check/",
        {"filter": flt, "items": [{"title": "Panne"}, {"title": "Calme"}]},
        format="json",
    )
    assert (
        r.status_code == 200
        and r.json()["valid"] is True
        and [x["passed"] for x in r.json()["results"]] == [True, False]
    )
    bad = c.post(
        f"{BASE}/poll-triggers/filter-check/",
        {"filter": {"version": 1, "rule": {"field": "t", "op": "x"}}, "items": [{"title": "a"}]},
        format="json",
    ).json()
    assert bad["valid"] is False and bad["problems"] and bad["results"] == []
    ops = c.get(f"{BASE}/poll-triggers/filter-check/").json()
    assert ops["version"] == 1 and "contains_any" in {o["op"] for o in ops["operators"]}
    assert (
        c.post(f"{BASE}/poll-triggers/filter-check/", {"filter": flt, "items": [{}] * 31}, format="json").status_code
        == 400
    )
