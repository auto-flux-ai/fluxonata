"""Déclencheurs de flux continu : un message devient une exécution (filtre, doublons, plafond), reconnexion, reprise, arrêt, bail, essai, API."""

import base64
import hashlib
import json
import socket
import threading
import time

import pytest
from django.utils import timezone

from runs.models import WorkflowRun
from tests.conftest import client_for
from tests.wf_helpers import ACTIONS, make_action, node, publish, schema
from triggers import streamproto as sp
from triggers import streams
from triggers.models import StreamTrigger
from vault.models import Connection, Secret

BASE = "/api/v1/workspaces/team-a"


@pytest.fixture(autouse=True)
def _fast(settings, monkeypatch):
    settings.ORCH_EGRESS_ALLOWLIST = "127.0.0.1"
    monkeypatch.setattr(streams, "BACKOFF", (0.02,))
    monkeypatch.setattr(streams, "TICK", 1.0)


@pytest.fixture
def ws(world):
    ws = world["ws_a"]
    for slug in ACTIONS:
        make_action(ws, slug)
    publish(
        ws,
        "reagit",
        [node("e", action="echo", inputs={"value": "{{ inputs.item.data }}"})],
        [],
        inputs=schema(["item"], item={"type": "object"}),
        user=world["designer"],
    )
    return ws


# --- serveurs de test ----------------------------------------------------------------------------------------------------------------------
class Scripted:
    """Un serveur dont la n-ième connexion reçoit la n-ième réponse ; la dernière est un refus définitif (401) qui arrête le flux de lui-même."""

    def __init__(self, responses):
        self.responses, self.requests, self.count = list(responses), [], 0
        self.sock = socket.socket()
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(5)
        self.port = self.sock.getsockname()[1]
        threading.Thread(target=self._accept, daemon=True).start()

    def _accept(self):
        try:
            while True:
                conn, _ = self.sock.accept()
                threading.Thread(target=self._serve, args=(conn,), daemon=True).start()
        except OSError:
            return

    def _serve(self, conn):
        data = b""
        while b"\r\n\r\n" not in data:
            chunk = conn.recv(4096)
            if not chunk:
                return
            data += chunk
        self.requests.append(data.decode())
        n, self.count = self.count, self.count + 1
        reply = self.responses[n] if n < len(self.responses) else b"HTTP/1.1 401 Unauthorized\r\n\r\n"
        if callable(reply):
            reply = reply(data.decode())
        conn.sendall(reply)
        time.sleep(0.05)
        conn.close()

    def close(self):
        self.sock.close()


def sse(*events: str) -> bytes:
    return b"HTTP/1.1 200 OK\r\nContent-Type: text/event-stream\r\n\r\n" + "".join(events).encode()


def ws_reply(*frames: bytes):
    def reply(request: str) -> bytes:
        key = next(
            line.split(":", 1)[1].strip()
            for line in request.split("\r\n")
            if line.lower().startswith("sec-websocket-key")
        )
        proof = base64.b64encode(hashlib.sha1((key + sp.GUID).encode(), usedforsecurity=False).digest()).decode()
        head = f"HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: {proof}\r\n\r\n".encode()
        return head + b"".join(frames) + sp.ws_frame(sp.OP_CLOSE, b"\x03\xe8", mask=False)

    return reply


def make(ws, world, server, **extra):
    body = {
        "name": "Flux",
        "workflow": "reagit",
        "protocol": "sse",
        "request": {"url": f"http://127.0.0.1:{server.port}/events"},
        **extra,
    }
    r = client_for(world["designer"]).post(f"{BASE}/stream-triggers/", body, format="json")
    assert r.status_code == 201, r.content
    return StreamTrigger.objects.get(pk=r.json()["id"])


def run_until_stopped(t, worker="w1"):
    """Fait tourner le flux dans CE fil jusqu'à son arrêt (le serveur de test termine par un refus définitif)."""
    StreamTrigger.objects.filter(pk=t.pk).update(claimed_by=worker, lease_until=timezone.now() + streams.LEASE)
    runner = streams.Runner(t.pk, worker, threading.Event())
    runner.run()
    return StreamTrigger.objects.get(pk=t.pk)


# --- un message devient une exécution -----------------------------------------------------------------------------------------------------
def test_each_event_starts_one_run_duplicates_are_ignored_and_the_filter_applies(ws, world):
    srv = Scripted(
        [
            sse(
                "id: 1\ndata: panne réseau Paris\n\n",
                "id: 2\ndata: tout va bien\n\n",
                "id: 1\ndata: panne réseau Paris\n\n",
                "id: 3\ndata: panne Lyon\n\n",
            )
        ]
    )
    try:
        flt = {"version": 1, "rule": {"field": "data", "op": "contains", "value": "panne"}}
        t = run_until_stopped(make(ws, world, srv, item_filter=flt))
        runs = list(WorkflowRun.objects.order_by("created_at"))
        assert [r.inputs["item"]["data"] for r in runs] == ["panne réseau Paris", "panne Lyon"]
        assert (
            runs[0].inputs["item"]["id"] == "1"
            and runs[0].inputs["item"]["event"] == "message"
            and runs[0].inputs["item"]["match"]["rules"]
        )
        assert (t.received_total, t.fired_total, t.filtered_total) == (
            4,
            2,
            1,
        )  # le doublon est reçu mais ne compte ni comme lancé ni comme écarté
        assert t.last_event_id == "3" and {"1", "2", "3"} <= set(t.seen_ids)
        assert t.claimed_by == "" and t.connected is False  # le bail est rendu à l'arrêt
    finally:
        srv.close()


def test_the_stream_reconnects_by_itself_and_resumes_after_the_last_event_id(ws, world):
    srv = Scripted([sse("id: 10\ndata: a\n\n"), sse("id: 11\ndata: b\n\n")])
    try:
        t = run_until_stopped(make(ws, world, srv))
        assert WorkflowRun.objects.count() == 2 and t.reconnects >= 2
        assert (
            "Last-Event-ID" not in srv.requests[0] and "Last-Event-ID: 10" in srv.requests[1]
        )  # reprise là où le flux s'est coupé
    finally:
        srv.close()


def test_a_final_refusal_stops_the_stream_and_says_why_without_hammering_the_server(ws, world):
    srv = Scripted([b"HTTP/1.1 401 Unauthorized\r\n\r\n"])
    try:
        t = run_until_stopped(make(ws, world, srv))
        assert t.enabled is False and t.last_ok is False and "401" in t.last_note and t.last_note.startswith("Arrêté")
        assert srv.count == 1  # une seule tentative : un refus définitif ne se réessaie pas
    finally:
        srv.close()


def test_json_messages_are_parsed_and_the_id_path_and_json_fields_are_usable(ws, world):
    srv = Scripted(
        [
            sse(
                'data: {"id": "m1", "niveau": "critique", "texte": "disque plein"}\n\n',
                'data: {"id": "m1", "niveau": "critique", "texte": "disque plein"}\n\n',
                'data: {"id": "m2", "niveau": "info"}\n\n',
            )
        ]
    )
    try:
        flt = {"version": 1, "rule": {"field": "json.niveau", "op": "equals", "value": "critique"}}
        t = run_until_stopped(make(ws, world, srv, id_path="json.id", item_filter=flt))
        runs = list(WorkflowRun.objects.all())
        assert len(runs) == 1 and runs[0].inputs["item"]["json"]["texte"] == "disque plein"
        assert t.received_total == 3 and t.filtered_total == 1
    finally:
        srv.close()


def test_a_websocket_stream_works_with_a_subscribe_message(ws, world):
    frames = [sp.ws_frame(sp.OP_TEXT, json.dumps({"id": i, "msg": f"m{i}"}).encode(), mask=False) for i in (1, 2)]
    srv = Scripted([ws_reply(*frames)])
    try:
        t = make(
            ws, world, srv, protocol="websocket", request={"url": f"ws://127.0.0.1:{srv.port}/ws"}, id_path="json.id"
        )
        t = run_until_stopped(t)
        assert sorted(r.inputs["item"]["json"]["msg"] for r in WorkflowRun.objects.all()) == ["m1", "m2"]
        assert t.reconnects >= 1 and "403" in t.last_note or "401" in t.last_note
    finally:
        srv.close()


def test_the_credentials_of_a_connection_are_sent_and_never_stored_on_the_trigger(ws, world):
    secret = Secret(workspace=ws, name="jeton")
    secret.set_value("jeton-secret-123456")
    secret.save()
    Connection.objects.create(
        workspace=ws,
        name="flux-api",
        label="F",
        kind="http_bearer",
        config={"base_url": "http://127.0.0.1"},
        secret=secret,
    )
    srv = Scripted([sse("data: x\n\n")])
    try:
        t = make(
            ws,
            world,
            srv,
            request={
                "url": f"http://127.0.0.1:{srv.port}/e",
                "connection": "flux-api",
                "headers": {"X-App": "fluxonata"},
            },
        )
        t = run_until_stopped(t)
        assert "Authorization: Bearer jeton-secret-123456" in srv.requests[0] and "X-App: fluxonata" in srv.requests[0]
        assert "jeton-secret" not in json.dumps(t.request) and "jeton-secret" not in t.last_note
    finally:
        srv.close()


# --- plafonds ----------------------------------------------------------------------------------------------------------------------------------
def test_the_hourly_ceiling_drops_and_counts_the_surplus(ws, world):
    srv = Scripted([sse(*[f"id: {i}\ndata: m{i}\n\n" for i in range(5)])])
    try:
        t = run_until_stopped(make(ws, world, srv, max_runs_per_hour=2))
        assert (
            WorkflowRun.objects.count() == 2 and t.fired_total == 2 and t.dropped_total == 3 and t.received_total == 5
        )
    finally:
        srv.close()


def test_the_ingest_rate_is_bounded_per_stream():
    bucket = streams.Bucket(5)
    assert sum(bucket.take() for _ in range(50)) == 5
    time.sleep(0.5)
    assert 1 <= sum(bucket.take() for _ in range(50)) <= 4  # le débit se reconstitue avec le temps


def test_build_item_reads_json_text_and_sse_fields():
    item = streams.build_item({"event": "alerte", "id": "7"}, '{"a": 1}')
    assert item["json"] == {"a": 1} and item["event"] == "alerte" and item["id"] == "7" and item["data"] == '{"a": 1}'
    assert streams.build_item(None, "pas du json {")["json"] is None and "event" not in streams.build_item(None, "x")
    assert streams.build_item(None, "[1, 2]")["json"] == [1, 2]


def test_an_id_is_the_chosen_path_then_the_sse_id_then_a_stable_hash(ws, world):
    t = StreamTrigger(id_path="json.k")
    assert streams.item_id(t, {"data": "x", "json": {"k": "abc"}}) == "abc"
    t.id_path = ""
    assert streams.item_id(t, {"data": "x", "id": "9"}) == "9"
    a = streams.item_id(t, {"data": "même texte"})
    assert a == streams.item_id(t, {"data": "même texte"}) and a != streams.item_id(t, {"data": "autre"})


# --- bail, arrêt, essai --------------------------------------------------------------------------------------------------------------------------
def test_a_stream_is_held_by_one_worker_at_a_time_and_an_expired_lease_is_taken_over(ws, world):
    srv = Scripted([])
    try:
        t = make(ws, world, srv)
        assert (
            streams.claim("w1", 5) == [(t.pk, False)] and streams.claim("w2", 5) == []
        )  # tenu par w1 : w2 n'y touche pas
        StreamTrigger.objects.filter(pk=t.pk).update(lease_until=timezone.now() - streams.LEASE)  # w1 est mort
        assert streams.claim("w2", 5) == [(t.pk, False)]
        assert StreamTrigger.objects.get(pk=t.pk).claimed_by == "w2"
        StreamTrigger.objects.filter(pk=t.pk).update(enabled=False, claimed_by="", lease_until=None)
        assert streams.claim("w3", 5) == []  # un flux désactivé n'est pas repris
    finally:
        srv.close()


def test_a_stream_stops_at_once_when_it_is_disabled_or_the_lease_is_lost(ws, world, monkeypatch):
    srv = Scripted([sse("data: a\n\n")] * 50)
    try:
        t = make(ws, world, srv)
        StreamTrigger.objects.filter(pk=t.pk).update(claimed_by="w1", lease_until=timezone.now() + streams.LEASE)
        original, calls = streams.Runner._session, []

        def session(self, trig):
            calls.append(1)
            if len(calls) == 3:  # un autre worker a pris le bail entre deux connexions
                StreamTrigger.objects.filter(pk=trig.pk).update(claimed_by="w9")
            return original(self, trig)

        monkeypatch.setattr(streams.Runner, "_session", session)
        runner = streams.Runner(t.pk, "w1", threading.Event())
        runner.run()
        assert srv.count <= 4 and runner.done.is_set()
        assert StreamTrigger.objects.get(pk=t.pk).claimed_by == "w9"  # le bail de l'autre n'est pas touché
        # désactivé : même arrêt
        StreamTrigger.objects.filter(pk=t.pk).update(claimed_by="w1", enabled=False)
        before = srv.count
        streams.Runner(t.pk, "w1", threading.Event()).run()
        assert srv.count == before
    finally:
        srv.close()


def test_the_preview_reads_a_few_messages_and_reports_the_verdicts_without_launching_anything(ws, world):
    srv = Scripted([sse("data: panne ici\n\n", "data: calme\n\n")])
    try:
        flt = {"version": 1, "rule": {"field": "data", "op": "contains", "value": "panne"}}
        t = make(ws, world, srv, item_filter=flt)
        StreamTrigger.objects.filter(pk=t.pk).update(
            preview_requested=True, claimed_by="w1", lease_until=timezone.now() + streams.LEASE
        )
        streams.run_preview(t.pk, "w1")
        t = StreamTrigger.objects.get(pk=t.pk)
        by = {r["title"]: r for r in t.last_preview}
        assert (
            by["panne ici"]["passed"] is True and by["calme"]["passed"] is False and "1 message(s) sur" in t.last_note
        )
        assert WorkflowRun.objects.count() == 0 and t.seen_ids == [] and t.received_total == 0
        assert t.preview_requested is False and t.claimed_by == ""
    finally:
        srv.close()


def test_a_preview_that_cannot_connect_says_why(ws, world):
    srv = Scripted([b"HTTP/1.1 403 Forbidden\r\n\r\n"])
    try:
        t = make(ws, world, srv)
        StreamTrigger.objects.filter(pk=t.pk).update(
            preview_requested=True, claimed_by="w1", lease_until=timezone.now() + streams.LEASE
        )
        streams.run_preview(t.pk, "w1")
        assert (
            "403" in StreamTrigger.objects.get(pk=t.pk).last_note
            and StreamTrigger.objects.get(pk=t.pk).last_ok is False
        )
    finally:
        srv.close()


# --- API ---------------------------------------------------------------------------------------------------------------------------------------
def test_the_api_validates_addresses_headers_connections_and_the_workflow_input(ws, world):
    c = client_for(world["designer"])
    good = {"name": "n1", "workflow": "reagit", "protocol": "sse", "request": {"url": "https://exemple.test/events"}}
    post = lambda **kw: c.post(f"{BASE}/stream-triggers/", {**good, **kw}, format="json")  # noqa: E731
    assert post(request={"url": "wss://x/ws"}).status_code == 400  # wss pour un flux SSE : non
    assert post(protocol="websocket", request={"url": "https://x/e"}).status_code == 400
    assert post(request={"url": "https://x/e", "headers": {"X-A": "b\r\nInjected: 1"}}).status_code == 400
    assert post(request={"url": "https://x/e", "headers": {"Host": "autre"}}).status_code == 400
    assert post(request={"url": "https://x/e", "connection": "inconnue"}).status_code == 400
    assert (
        post(request={"url": "https://x/e", "subscribe": "abonne"}).status_code == 400
    )  # un abonnement n'a de sens qu'en WebSocket
    assert post(id_path="un chemin invalide").status_code == 400
    assert post(item_filter={"version": 1, "rule": {"field": "data", "op": "bidon", "value": 1}}).status_code == 400
    assert post(max_runs_per_hour=5000).status_code == 400
    publish(ws, "sans-item", [node("e", action="echo", inputs={"value": "x"})], [], user=world["designer"])
    assert "item" in json.dumps(post(workflow="sans-item", name="n2").json())
    ok = post()
    assert (
        ok.status_code == 201
        and ok.json()["enabled"] is True
        and ok.json()["connected"] is False
        and ok.json()["max_runs_per_hour"] == 60
    )
    ws_ok = post(name="n3", protocol="websocket", request={"url": "wss://x/ws", "subscribe": '{"action":"subscribe"}'})
    assert ws_ok.status_code == 201
    assert post().status_code == 400  # nom déjà pris


def test_the_number_of_streams_is_bounded_and_rights_are_checked(ws, world):
    c = client_for(world["designer"])
    for i in range(10):
        assert (
            c.post(
                f"{BASE}/stream-triggers/",
                {"name": f"f{i}", "workflow": "reagit", "request": {"url": "https://x/e"}},
                format="json",
            ).status_code
            == 201
        )
    assert (
        c.post(
            f"{BASE}/stream-triggers/",
            {"name": "f10", "workflow": "reagit", "request": {"url": "https://x/e"}},
            format="json",
        ).status_code
        == 400
    )
    viewer = client_for(world["viewer"])
    assert viewer.get(f"{BASE}/stream-triggers/").status_code == 200  # on peut voir
    assert (
        viewer.post(
            f"{BASE}/stream-triggers/",
            {"name": "v", "workflow": "reagit", "request": {"url": "https://x/e"}},
            format="json",
        ).status_code
        == 403
    )
    assert client_for(world["outsider"]).get(f"{BASE}/stream-triggers/").status_code == 404


def test_patch_delete_and_preview_request(ws, world):
    c = client_for(world["designer"])
    srv = Scripted([])
    try:
        t = make(ws, world, srv)
        url = f"{BASE}/stream-triggers/{t.pk}/"
        assert c.patch(url, {"enabled": False}, format="json").json()["enabled"] is False
        assert c.patch(url, {"enabled": True}, format="json").json()["last_note"].startswith("Réactivé")
        assert c.patch(url, {"item_filter": {"version": 3}}, format="json").status_code == 400
        assert c.patch(url, {"request": {"url": "ftp://x"}}, format="json").status_code == 400
        assert (
            c.post(f"{url}preview/", format="json").status_code == 202
            and StreamTrigger.objects.get(pk=t.pk).preview_requested is True
        )
        assert c.delete(url).status_code == 204 and not StreamTrigger.objects.filter(pk=t.pk).exists()
    finally:
        srv.close()
