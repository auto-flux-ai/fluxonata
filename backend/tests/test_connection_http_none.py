"""Connexion « Service HTTP (sans authentification) » : un service public ne reçoit ni jeton ni clé, et n'a pas de secret à garder."""

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from dashboards import refresh
from tests.conftest import client_for
from vault import auth
from vault.models import Connection

BASE = "/api/v1/workspaces/team-a"
SEEN: list[dict] = []


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        SEEN.append({k.lower(): v for k, v in self.headers.items()})
        data = json.dumps({"data": {"rows": [{"id": "CVE-1", "cve": {"score": 9.8}}]}}).encode()
        self.send_response(200)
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
    SEEN.clear()
    yield f"http://127.0.0.1:{srv.server_port}"
    srv.shutdown()


def payload(url, **kw):
    return {"name": "public", "label": "Public", "kind": "http_none", "config": {"base_url": url}, **kw}


def test_a_public_connection_is_created_without_secret_and_refuses_one(world, server):
    c = client_for(world["designer"])
    r = c.post(f"{BASE}/connections/", payload(server), format="json")
    assert r.status_code == 201, r.data
    assert r.data["kind"] == "http_none" and r.data["secret"] is None
    other = payload(server, name="autre", secret_value="un-jeton-inutile")
    refused = c.post(f"{BASE}/connections/", other, format="json")
    assert refused.status_code == 400 and "secret" in str(refused.data)
    assert not Connection.objects.filter(name="autre").exists()
    chosen = c.post(f"{BASE}/connections/", payload(server, name="encore", secret="x"), format="json")
    assert chosen.status_code == 400


def test_a_public_connection_cannot_be_given_a_secret_later(world, server):
    c = client_for(world["designer"])
    pk = c.post(f"{BASE}/connections/", payload(server), format="json").data["id"]
    r = c.patch(f"{BASE}/connections/{pk}/", {"secret_value": "un-jeton"}, format="json")
    assert r.status_code == 400
    assert Connection.objects.get(pk=pk).secret is None


def test_it_adds_nothing_to_the_call_and_needs_no_secret(world, server):
    conn = Connection.objects.create(
        workspace=world["ws_a"], name="public", label="P", kind="http_none", config={"base_url": server}
    )
    cred = auth.credentials(conn)
    assert cred.headers == {} and cred.query == {} and cred.secrets == [] and cred.signer is None


def test_a_widget_reads_a_public_service_and_no_authorization_is_sent(world, server):
    ws = world["ws_a"]
    Connection.objects.create(workspace=ws, name="public", label="P", kind="http_none", config={"base_url": server})
    c = client_for(world["designer"])
    body = {
        "name": "CVE",
        "widgets": [
            {
                "key": "cve",
                "kind": "table",
                "title": "CVE",
                "source": {"type": "http", "connection": "public", "path": "/cve", "value_path": "data.rows"},
                "display": {"columns": ["id", "cve.score"]},
            }
        ],
    }
    slug = c.post(f"{BASE}/dashboards/", {"name": "CVE"}, format="json").data["slug"]
    assert c.put(f"{BASE}/dashboards/{slug}/", body, format="json").status_code == 200, "definition refused"
    c.get(f"{BASE}/dashboards/{slug}/")  # a viewed dashboard is worth refreshing
    while refresh.process_one("w1"):
        pass
    data = c.get(f"{BASE}/dashboards/{slug}/").data["widgets"][0]["snapshot"]
    assert data["status"] == "ok", data
    assert data["data"]["rows"] == [{"id": "CVE-1", "cve.score": 9.8}]  # a path through the nested object
    assert SEEN and all("authorization" not in h and "x-api-key" not in h for h in SEEN)
