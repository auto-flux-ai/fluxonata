"""Attendre une exécution longtemps, en un appel (flux SSE) ; comparer deux versions ; lire l'avancement d'un parent sans ouvrir ses enfants."""

import json
from datetime import timedelta

import pytest
from django.utils import timezone

from runs.models import ServiceInstance, WorkflowRun
from tests.test_mcp_design import rpc
from tests.test_mcp_design_runs import token_client
from tests.test_mcp_design_write import call
from tests.wf_helpers import launch, node, publish, schema
from workflows import mcp, mcp_design_runs
from workflows.models import Workflow


@pytest.fixture
def version(ws, world):
    v = publish(
        ws,
        "salue",
        [node("a", action="text-stats", inputs={"text": "{{inputs.nom}}"})],
        [],
        inputs=schema(["nom"], nom={"type": "string"}),
        user=world["designer"],
    )
    Workflow.objects.filter(slug="salue").update(draft_graph=v.graph)
    return v


@pytest.fixture
def c(world, ws):
    user = world["designer"]
    yield token_client(user, ws)
    del user._token


@pytest.fixture(autouse=True)
def _fast(monkeypatch):
    monkeypatch.setattr(mcp_design_runs, "POLL_SECONDS", 0.02)


def events(response) -> list:
    """Les messages (`data:`) et les signes de vie (commentaires) d'un flux SSE."""
    text = b"".join(response.streaming_content).decode()
    return [line for line in text.splitlines() if line.startswith(("data:", ":"))]


def stream_wait(c, run_id, **args):
    return rpc(
        c,
        "tools/call",
        {"name": "wait_run", "arguments": {"run_id": str(run_id), **args}, "_meta": {"progressToken": "tok"}},
        HTTP_ACCEPT="application/json, text/event-stream",
    )


# --- wait_run : flux ---------------------------------------------------------------------------------------------------------
def test_a_client_that_accepts_a_stream_gets_one_open_response_with_signs_of_life_then_the_answer(
    ws, world, version, c, monkeypatch
):
    run = launch(ws, version, world["designer"], {"nom": "Ada"})
    monkeypatch.setattr(mcp, "STREAM_BEAT", 0)  # un signe de vie à chaque pas, pour le voir dans le test
    r = stream_wait(c, run.id, timeout=1)
    assert r.status_code == 200 and r["Content-Type"].startswith("text/event-stream") and r["X-Accel-Buffering"] == "no"
    lines = events(r)
    assert lines[0] == ": flux ouvert"
    messages = [json.loads(line[5:]) for line in lines if line.startswith("data:")]
    progress = [m for m in messages if m.get("method") == "notifications/progress"]
    assert progress and progress[0]["params"]["progressToken"] == "tok" and progress[0]["params"]["total"] == 1
    final = messages[-1]
    assert final["id"] == 1 and final["result"]["isError"] is False
    assert (
        final["result"]["structuredContent"]["timed_out"] is True
        and final["result"]["structuredContent"]["next_wait"] == 600
    )


def test_without_a_progress_token_the_stream_keeps_alive_with_comments(ws, world, version, c, monkeypatch):
    run = launch(ws, version, world["designer"], {"nom": "Ada"})
    monkeypatch.setattr(mcp, "STREAM_BEAT", 0)
    r = rpc(
        c,
        "tools/call",
        {"name": "wait_run", "arguments": {"run_id": str(run.id), "timeout": 1}},
        HTTP_ACCEPT="text/event-stream",
    )
    lines = events(r)
    assert ": en attente" in lines and not any("notifications/progress" in line for line in lines)


def test_a_stream_can_wait_up_to_600_seconds_where_a_single_answer_stops_at_50(ws, world, version, c):
    run = launch(ws, version, world["designer"], {"nom": "Ada"})
    WorkflowRun.objects.filter(pk=run.pk).update(status="succeeded", finished_at=timezone.now())
    streamed = json.loads(next(line for line in events(stream_wait(c, run.id, timeout=600)) if '"result"' in line)[5:])
    assert "capped_to" not in streamed["result"]["structuredContent"]  # 600 s acceptés en flux
    _, plain = call(c, "wait_run", {"run_id": str(run.id), "timeout": 600})
    assert plain["capped_to"] == 50 and "text/event-stream" in plain["why"]


def test_an_unknown_run_is_refused_in_the_stream_like_anywhere_else(ws, world, version, c):
    r = stream_wait(c, "00000000-0000-0000-0000-000000000000", timeout=1)
    final = json.loads(next(line for line in events(r) if '"result"' in line)[5:])
    assert final["result"]["isError"] is True and "Introuvable" in final["result"]["content"][0]["text"]


def test_a_person_cannot_start_more_than_four_waits_at_once(ws, world, version, c, monkeypatch):
    run = launch(ws, version, world["designer"], {"nom": "Ada"})
    monkeypatch.setitem(mcp_design_runs._waiting, world["designer"].pk, mcp_design_runs.MAX_WAITS_PER_USER)
    res, _ = call(c, "wait_run", {"run_id": str(run.id), "timeout": 1})
    assert res["isError"] is True and "attentes simultanées" in res["content"][0]["text"]


# --- diff_workflow ------------------------------------------------------------------------------------------------------------
def test_two_published_versions_are_compared_in_one_short_answer(ws, world, version, c):
    v2 = publish(
        ws,
        "salue",
        [
            node("a", action="text-stats", inputs={"text": "bonjour {{inputs.nom}}"}),
            node("b", action="text-stats", inputs={"text": "x"}),
        ],
        [{"from": "a", "to": "b"}],
        inputs=schema(["nom"], nom={"type": "string"}),
        user=world["designer"],
    )
    res, out = call(c, "diff_workflow", {"slug": "salue", "de": "1.0.0", "vers": v2.version})
    assert out["de"] == "1.0.0" and out["vers"] == v2.version and out["identical"] is False
    assert [n["id"] for n in out["nodes_added"]] == ["b"] and [n["id"] for n in out["nodes_changed"]] == ["a"]
    change = out["nodes_changed"][0]["fields"][0]
    assert change["field"] == "inputs" and "bonjour" in json.dumps(change["after"], ensure_ascii=False)
    assert out["edges_added"] == [{"from": "a", "to": "b", "label": None}] and out["nodes_removed"] == []
    assert len(res["content"][0]["text"]) < 1500


def test_by_default_the_last_published_version_is_compared_with_the_draft(ws, world, version, c):
    _, same = call(c, "diff_workflow", {"slug": "salue"})
    assert same["de"] == "1.0.0" and same["vers"] == "draft" and same["identical"] is True
    wf = Workflow.objects.get(slug="salue")
    wf.draft_graph = {**wf.draft_graph, "outputs": {"n": "{{ steps.a.output.words }}"}}
    wf.save()
    _, changed = call(c, "diff_workflow", {"slug": "salue"})
    assert "outputs" in changed["sections"] and changed["identical"] is False


def test_an_unknown_version_is_refused_with_the_known_ones(ws, world, version, c):
    res, _ = call(c, "diff_workflow", {"slug": "salue", "de": "9.9.9"})
    assert res["isError"] is True and "9.9.9" in res["content"][0]["text"] and "1.0.0" in res["content"][0]["text"]
    assert call(c, "diff_workflow", {"slug": "absent"})[0]["isError"] is True
    publish(ws, "neuf", [node("a", action="text-stats", inputs={"text": "x"})], [], user=world["designer"])
    Workflow.objects.filter(slug="neuf").update(draft_graph={})
    assert call(c, "diff_workflow", {"slug": "neuf", "de": "1.0.0", "vers": "1.0.0"})[1]["identical"] is True


def test_pins_are_part_of_the_comparison(ws, world, version, c):
    sub = {
        "id": "s",
        "type": "subworkflow",
        "name": "S",
        "workflow": "salue",
        "version": "1.0.0",
        "inputs": {"nom": "x"},
    }
    publish(
        ws,
        "salue",
        [node("a", action="text-stats", inputs={"text": "x"})],
        [],
        user=world["designer"],
        inputs=schema(["nom"], nom={"type": "string"}),
    )
    first = publish(ws, "chef", [sub], [], user=world["designer"])
    second = publish(ws, "chef", [{**sub, "version": "1.1.0"}], [], user=world["designer"])
    _, out = call(c, "diff_workflow", {"slug": "chef", "de": first.version, "vers": second.version})
    assert [n["id"] for n in out["nodes_changed"]] == ["s"] and out["nodes_changed"][0]["fields"][0][
        "field"
    ] == "version"


# --- avancement lisible dans le parent ----------------------------------------------------------------------------------------------
def test_the_short_read_names_the_child_run_of_a_sub_workflow_and_its_status(ws, world, version, c):
    parent_version = publish(
        ws,
        "parent",
        [
            {
                "id": "s",
                "type": "subworkflow",
                "name": "S",
                "workflow": "salue",
                "version": "1.0.0",
                "inputs": {"nom": "x"},
            }
        ],
        [],
        user=world["designer"],
    )
    run = launch(ws, parent_version, world["designer"])
    child = launch(ws, version, world["designer"], {"nom": "Ada"})
    step = run.steps.create(node_id="s", node_type="subworkflow", status="running")
    WorkflowRun.objects.filter(pk=child.pk).update(parent_step=step, child_index=0)
    _, out = call(c, "get_run", {"run_id": str(run.id)})
    row = next(s for s in out["steps"] if s["step"] == "s")
    assert row["child"] == {"run_id": str(child.id), "status": child.status}


def test_a_stale_state_is_flagged_when_nothing_is_there_to_advance_the_run(ws, world, version, c):
    run = launch(ws, version, world["designer"], {"nom": "Ada"})
    ServiceInstance.objects.all().delete()
    _, out = call(c, "get_run", {"run_id": str(run.id)})
    assert (
        out["etat_peut_etre_en_retard"] is True and out["orchestrator_alive"] is False and "orchestrateur" in out["why"]
    )
    assert out["last_update_age_seconds"] >= 0
    now = timezone.now()
    ServiceInstance.objects.create(kind="orchestrator", name="o", last_seen_at=now)
    ServiceInstance.objects.create(kind="worker", name="w", last_seen_at=now)
    _, fine = call(c, "get_run", {"run_id": str(run.id)})
    assert "etat_peut_etre_en_retard" not in fine and fine["orchestrator_alive"] is True
    WorkflowRun.objects.filter(pk=run.pk).update(status="succeeded", finished_at=now)
    _, done = call(c, "get_run", {"run_id": str(run.id)})
    assert "orchestrator_alive" not in done  # un run terminé n'a pas d'état en retard
    ServiceInstance.objects.filter(kind="orchestrator").update(last_seen_at=now - timedelta(minutes=5))
    WorkflowRun.objects.filter(pk=run.pk).update(status="running", finished_at=None)
    assert call(c, "wait_run", {"run_id": str(run.id), "timeout": 1})[1]["etat_peut_etre_en_retard"] is True


def test_diff_workflow_can_be_compact_and_a_publication_names_what_it_changed(ws, world, version, c):
    v2 = publish(
        ws,
        "salue",
        [
            node("a", action="text-stats", inputs={"text": "bonjour {{inputs.nom}}"}),
            node("b", action="text-stats", inputs={"text": "x"}),
        ],
        [{"from": "a", "to": "b"}],
        inputs=schema(["nom"], nom={"type": "string"}),
        user=world["designer"],
    )
    full = call(c, "diff_workflow", {"slug": "salue", "de": "1.0.0", "vers": v2.version})
    short = call(c, "diff_workflow", {"slug": "salue", "de": "1.0.0", "vers": v2.version, "compact": True})
    assert (
        short[1]["nodes_added"] == ["b"]
        and short[1]["nodes_changed"] == {"a": ["inputs"]}
        and short[1]["edges_added"] == ["a>b"]
    )
    assert "before" not in json.dumps(short[1]) and len(short[0]["content"][0]["text"]) < len(
        full[0]["content"][0]["text"]
    )
    from workflows.mcp_design_unrestricted import _changes

    now = Workflow.objects.get(slug="salue")
    prev = now.versions.get(version="1.0.0")
    assert _changes(now, prev)["nodes_added"] == ["b"] and _changes(now, prev)["from"] == "1.0.0"
    assert _changes(now, None) == {"from": None}
