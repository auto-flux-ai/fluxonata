"""Acceptance tests of `cookie_jar: "run"` on the `http` step (ADR 0046), against a local service that keeps its session
in a cookie: POST /login sets it, GET /data needs it."""

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from runs.models import RunCookieJar
from tests.wf_helpers import drain, edge, launch, node, publish, schema
from vault.models import Connection

SESSION = "S3SS10N-VALUE-9f2c"
SESSION_B = "S3SS10N-VALUE-B-77aa"
SEEN: list[dict] = []
SOAP_BODIES: list[str] = []


class Service(BaseHTTPRequestHandler):
    def _send(self, code, body, cookies=()):
        data = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        for line in cookies:
            self.send_header("Set-Cookie", line)
        self.end_headers()
        self.wfile.write(data)

    def _soap(self, cookie):
        """A SOAP-like /sdk: Login sets the session cookie, the property read is anonymous without it."""
        body = SOAP_BODIES[-1]
        if "<Login" in body:
            return self._xml(200, "<LoginResponse/>", [f"soap_session={SESSION}; Path=/; HttpOnly"])
        if "<Logout" in body:
            return self._xml(200, "<LogoutResponse/>")
        if not cookie or "soap_session=" not in cookie:
            return self._xml(200, "<missingSet><fault>System.Read</fault></missingSet>")
        return self._xml(200, "<returnval><numCpuCores>16</numCpuCores><cpuMhz>2600</cpuMhz></returnval>")

    def _xml(self, code, text, cookies=()):
        data = text.encode()
        self.send_response(code)
        self.send_header("Content-Type", "text/xml")
        self.send_header("Content-Length", str(len(data)))
        for line in cookies:
            self.send_header("Set-Cookie", line)
        self.end_headers()
        self.wfile.write(data)

    def _route(self):
        if int(self.headers.get("Content-Length") or 0):
            SOAP_BODIES.append(self.rfile.read(int(self.headers["Content-Length"])).decode())
        sent = self.headers.get("Cookie")
        SEEN.append({"path": self.path, "cookie": sent})
        routes = {
            "/login": lambda: self._send(200, {"login": "ok"}, [f"sid={SESSION}; Path=/; HttpOnly"]),
            "/login-b": lambda: self._send(200, {"login": "b"}, [f"sid={SESSION_B}; Path=/; HttpOnly"]),
            "/login-short": lambda: self._send(200, {"login": "ok"}, ["sid=abc; Path=/; HttpOnly"]),
            "/login-two": lambda: self._send(200, {}, ["a=AAAA1111; Path=/", "b=BBBB2222; Path=/"]),
            "/login-secure": lambda: self._send(200, {}, [f"sid={SESSION}; Path=/; Secure"]),
            "/logout": lambda: self._send(200, {"bye": True}, ["sid=; Max-Age=0; Path=/"]),
        }
        if self.path in routes:
            return routes[self.path]()
        if self.path == "/sdk":
            return self._soap(sent)
        if self.path == "/data":
            if not sent or "sid=" not in sent or sent.split("sid=")[1].split(";")[0] == "":
                return self._send(401, {"error": "anonymous"})
            return self._send(200, {"data": 1, "you_sent": sent})  # echoes the cookie: it must come back masked
        return self._send(404, {})

    do_GET = do_POST = _route

    def log_message(self, *a):
        pass


def _serve():
    srv = HTTPServer(("127.0.0.1", 0), Service)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


@pytest.fixture
def servers(settings):
    a, b = _serve(), _serve()
    settings.ORCH_EGRESS_ALLOWLIST = "127.0.0.1"
    SEEN.clear()
    yield f"http://127.0.0.1:{a.server_port}", f"http://127.0.0.1:{b.server_port}"
    a.shutdown()
    b.shutdown()


@pytest.fixture
def ws(world, servers):
    ws = world["ws_a"]
    for name, base in (("svc", servers[0]), ("svc2", servers[0]), ("other-origin", servers[1])):
        Connection.objects.create(workspace=ws, name=name, label=name, kind="http_none", config={"base_url": base})
    return ws


def step(nid, path, jar="run", method="GET", connection="svc", **extra):
    fields = {"mode": "reel", "method": method, "path": path, "connection": connection, "fail_on_status": True}
    if jar is not None:
        fields["cookie_jar"] = jar
    return node(nid, "http", **{**fields, **extra})


def run_flow(ws, world, nodes, slug="flow"):
    edges = [edge(a["id"], b["id"]) for a, b in zip(nodes, nodes[1:], strict=False)]
    version = publish(ws, slug, nodes, edges, inputs=schema(), user=world["designer"])
    return drain(launch(ws, version, world["designer"], inputs={}))


def test_the_session_cookie_travels_between_steps_without_being_written(ws, world):
    run = run_flow(ws, world, [step("l", "/login", method="POST"), step("d", "/data")])
    assert run.status == "succeeded" and run.steps.get(node_id="d").output["status"] == 200
    assert SEEN[-1] == {"path": "/data", "cookie": f"sid={SESSION}"}


def test_without_cookie_jar_the_second_call_is_anonymous(ws, world):
    run = run_flow(ws, world, [step("l", "/login", jar=None, method="POST"), step("d", "/data", jar=None)])
    assert run.status == "failed" and run.error["code"] == "HTTP_401" and SEEN[-1]["cookie"] is None
    assert RunCookieJar.objects.count() == 0


def test_a_second_run_does_not_see_the_cookie_of_the_first(ws, world):
    run_flow(ws, world, [step("l", "/login", method="POST")], slug="one")
    SEEN.clear()
    run = run_flow(ws, world, [step("d", "/data")], slug="two")
    assert run.status == "failed" and run.error["code"] == "HTTP_401" and SEEN[-1]["cookie"] is None


def test_another_connection_or_another_origin_gets_no_cookie(ws, world):
    for other in ("svc2", "other-origin"):
        SEEN.clear()
        run = run_flow(
            ws, world, [step("l", "/login", method="POST"), step("d", "/data", connection=other)], slug=f"x-{other}"
        )
        assert run.status == "failed" and run.error["code"] == "HTTP_401" and SEEN[-1]["cookie"] is None


def test_a_secure_cookie_is_not_sent_over_plain_http(ws, world):
    run = run_flow(ws, world, [step("l", "/login-secure"), step("d", "/data")])
    assert run.status == "failed" and run.error["code"] == "HTTP_401" and SEEN[-1]["cookie"] is None


def test_max_age_zero_deletes_the_cookie(ws, world):
    run = run_flow(ws, world, [step("l", "/login"), step("o", "/logout"), step("d", "/data")])
    assert run.status == "failed" and run.error["code"] == "HTTP_401" and SEEN[-1]["cookie"] is None


def test_several_set_cookie_lines_are_all_kept(ws, world):
    run_flow(ws, world, [step("l", "/login-two"), step("d", "/data")])
    assert SEEN[-1]["cookie"] in ("a=AAAA1111; b=BBBB2222", "b=BBBB2222; a=AAAA1111")


def test_a_hand_written_cookie_header_is_still_refused(ws, world):
    run = run_flow(ws, world, [step("d", "/data", jar=None, headers={"Cookie": "sid=forged"})])
    assert run.status == "failed" and "interdit" in run.error["message"] and SEEN == []
    run = run_flow(ws, world, [step("d", "/data", headers={"cookie": "sid=forged"})], slug="two")
    assert run.status == "failed" and SEEN == []  # the jar is the only way, even when it is on


def test_the_test_mode_sends_nothing_and_keeps_no_jar(ws, world):
    run = run_flow(ws, world, [step("l", "/login", mode="test"), step("d", "/data", mode="test")])
    assert run.status == "succeeded" and SEEN == [] and RunCookieJar.objects.count() == 0


def test_the_cookie_value_is_in_nothing_a_run_persists(ws, world, caplog):
    import logging

    from django.core import serializers

    from audit.models import AuditEvent
    from runs.models import RunEvent, StepRun, WorkflowRun

    caplog.set_level(logging.DEBUG)
    run = run_flow(ws, world, [step("l", "/login", method="POST"), step("d", "/data")])
    assert run.status == "succeeded" and SEEN[-1]["cookie"] == f"sid={SESSION}"  # the service did get it
    everything = "".join(
        serializers.serialize("json", m.objects.all()) for m in (StepRun, RunEvent, WorkflowRun, AuditEvent)
    )
    assert SESSION not in everything and SESSION not in caplog.text
    assert run.steps.get(node_id="d").output["body"]["you_sent"] == "sid=***"


def test_a_short_cookie_value_is_masked_too(ws, world):
    run = run_flow(ws, world, [step("l", "/login-short"), step("d", "/data")])
    out = run.steps.get(node_id="d").output
    assert run.status == "succeeded" and out["body"]["you_sent"] == "sid=***"


def test_an_unknown_cookie_jar_value_is_refused_at_execution_too(ws):
    from runs import http_node

    with pytest.raises(http_node.HttpStepError, match="Jar de cookies"):
        http_node.prepare(step("d", "/data", jar="forever"), lambda v, c: v, {}, ws.pk, None)


def test_the_jar_exists_while_the_run_lives_and_is_destroyed_when_it_succeeds(ws, world):
    from runs import cookie_store

    version = publish(
        ws,
        "live",
        [step("l", "/login", method="POST"), step("d", "/data")],
        [edge("l", "d")],
        inputs=schema(),
        user=world["designer"],
    )
    run = drain(
        launch(ws, version, world["designer"], inputs={}),
        until=lambda r: r.steps.filter(node_id="l", status="succeeded").exists(),
    )
    assert run.status == "running" and RunCookieJar.objects.filter(run=run).count() == 1
    assert cookie_store.load(run, "svc")  # the jar is there between the steps
    run = drain(run)
    assert run.status == "succeeded" and RunCookieJar.objects.count() == 0


def test_the_jar_is_destroyed_when_the_run_fails(ws, world):
    run = run_flow(ws, world, [step("l", "/login"), step("d", "/missing")])
    assert run.status == "failed" and SEEN[-1]["cookie"] == f"sid={SESSION}"
    assert RunCookieJar.objects.count() == 0


def test_the_jar_is_destroyed_when_the_run_is_cancelled(ws, world):
    from runs import engine

    version = publish(
        ws,
        "cancel",
        [step("l", "/login"), step("d", "/data")],
        [edge("l", "d")],
        inputs=schema(),
        user=world["designer"],
    )
    run = drain(
        launch(ws, version, world["designer"], inputs={}),
        until=lambda r: r.steps.filter(node_id="l", status="succeeded").exists(),
    )
    assert RunCookieJar.objects.filter(run=run).count() == 1
    engine.request_run_cancel(run.pk, world["designer"])
    run = drain(run)
    assert run.status == "cancelled" and RunCookieJar.objects.count() == 0


def test_a_late_answer_does_not_recreate_the_jar_of_an_ended_run(ws, world):
    from runs import cookie_jar, cookie_store
    from runs.models import WorkflowRun

    run = run_flow(ws, world, [step("l", "/login")])
    assert run.status == "succeeded"
    late = cookie_jar.parse_set_cookie("sid=late", "http://127.0.0.1/x")
    assert cookie_store.absorb(WorkflowRun.objects.get(pk=run.pk), "svc", [late]) == []
    assert RunCookieJar.objects.count() == 0


def test_the_orchestrator_purges_the_jars_of_ended_runs(ws, world):
    from runs import cookie_store, orchestrator
    from runs.models import WorkflowRun

    version = publish(ws, "stray", [step("l", "/login")], [], inputs=schema(), user=world["designer"])
    run = launch(ws, version, world["designer"], inputs={})
    cookie_store.absorb(
        run, "svc", [__import__("runs.cookie_jar", fromlist=["x"]).parse_set_cookie("a=1", "http://127.0.0.1/")]
    )
    WorkflowRun.objects.filter(pk=run.pk).update(status="failed")  # a worker was killed before the run's end hook
    orchestrator._LAST_PURGE = 0.0
    orchestrator._purge_cookie_jars()
    assert RunCookieJar.objects.count() == 0


def _issues(ws, nodes):
    from workflows.validation import validate_graph

    graph = {"inputs": {"type": "object"}, "nodes": nodes, "edges": []}
    return [i for i in validate_graph(graph, ws) if i["level"] == "error"]


def test_the_validator_knows_cookie_jar_and_checks_its_values(ws):
    assert _issues(ws, [step("h", "/data", jar="run")]) == []
    assert _issues(ws, [step("h", "/data", jar="none")]) == []
    bad = _issues(ws, [step("h", "/data", jar="forever")])
    assert [i["code"] for i in bad] == ["bad_http"] and "Jar de cookies" in bad[0]["message"]


def test_cookie_jar_is_refused_on_the_public_step(ws):
    public = node("p", "http_public", url="https://example.org/x", method="GET", mode="reel", cookie_jar="run")
    assert [i["code"] for i in _issues(ws, [public])] == ["bad_http"]
    from runs import http_node, http_public_node

    with pytest.raises(http_node.HttpStepError, match="réservé"):  # the engine's own check, whatever was published
        http_public_node.prepare(public, lambda v, c: v, {}, ws.pk, None)


def test_the_three_step_soap_scenario_works_against_a_soap_service(ws, world):
    xml = {"Content-Type": "text/xml"}
    login = step("l", "/sdk", method="POST", headers=xml, body="<Login><userName>u</userName></Login>")
    read = step("r", "/sdk", method="POST", headers=xml, body="<RetrievePropertiesEx>host-14</RetrievePropertiesEx>")
    logout = step("o", "/sdk", method="POST", headers=xml, body="<Logout/>")
    run = run_flow(ws, world, [login, read, logout], slug="soap")
    assert run.status == "succeeded"
    props = run.steps.get(node_id="r").output["body"]
    assert "missingSet" not in json.dumps(props) and props["returnval"]["numCpuCores"] == "16"
    assert SEEN[1]["cookie"] == f"soap_session={SESSION}" and SEEN[0]["cookie"] is None
    assert RunCookieJar.objects.count() == 0


def test_without_the_jar_the_same_soap_read_is_anonymous(ws, world):
    xml = {"Content-Type": "text/xml"}
    login = step("l", "/sdk", jar=None, method="POST", headers=xml, body="<Login/>")
    read = step("r", "/sdk", jar=None, method="POST", headers=xml, body="<RetrievePropertiesEx/>")
    run = run_flow(ws, world, [login, read], slug="soap2")
    assert "missingSet" in json.dumps(run.steps.get(node_id="r").output["body"])


def test_two_named_jars_keep_two_sessions_of_one_connection_apart(ws, world):
    """Session A between steps 1 and 3, session B between steps 2 and 4, same connection and same cookie name."""
    run = run_flow(
        ws,
        world,
        [
            step("one", "/login", jar="run:a"),
            step("two", "/login-b", jar="run:b"),
            step("three", "/data", jar="run:a"),
            step("four", "/data", jar="run:b"),
            step("five", "/data", jar="run"),  # the default jar is a third, empty one
        ],
        slug="named",
    )
    cookies = [c["cookie"] for c in SEEN]
    assert cookies[:2] == [None, None]  # logging in sends nothing: each jar was empty
    assert cookies[2] == f"sid={SESSION}" and cookies[3] == f"sid={SESSION_B}"
    assert run.status == "failed" and run.error["code"] == "HTTP_401" and cookies[4] is None
    assert RunCookieJar.objects.count() == 0


def test_a_named_jar_is_shared_by_the_steps_that_use_its_name(ws, world):
    run = run_flow(ws, world, [step("l", "/login", jar="run:a"), step("d", "/data", jar="run:a")], slug="same")
    assert run.status == "succeeded" and SEEN[-1]["cookie"] == f"sid={SESSION}"


def test_a_named_jar_stays_encrypted_and_private_to_its_name(ws, world):
    from runs import cookie_store

    version = publish(
        ws,
        "stored",
        [step("l", "/login", jar="run:a"), step("d", "/data", jar="run:a")],
        [edge("l", "d")],
        inputs=schema(),
        user=world["designer"],
    )
    run = drain(
        launch(ws, version, world["designer"], inputs={}),
        until=lambda r: r.steps.filter(node_id="l", status="succeeded").exists(),
    )
    row = RunCookieJar.objects.get(run=run)
    assert row.name == "a" and SESSION not in row.ciphertext
    assert cookie_store.load(run, "svc", "a") and cookie_store.load(run, "svc", "b") == []
    assert cookie_store.load(run, "svc") == []


@pytest.mark.parametrize("bad", ["run:", "run:A", "run:a b", "run:" + "x" * 33, "run:-a", "RUN", "run;a", "ru:a", 3])
def test_a_bad_jar_name_is_refused_by_the_validator_and_at_execution(ws, bad):
    from runs import http_node

    assert [i["code"] for i in _issues(ws, [step("h", "/data", jar=bad)])] == ["bad_http"]
    with pytest.raises(http_node.HttpStepError, match="Jar de cookies"):
        http_node.prepare(step("h", "/data", jar=bad), lambda v, c: v, {}, ws.pk, None)


def test_good_jar_names_are_accepted(ws):
    for good in ("run:a", "run:session-2", "run:admin_user", "run:" + "x" * 32):
        assert _issues(ws, [step("h", "/data", jar=good)]) == []
