"""Transition commune des étapes Action, Script et Ansible vers la file (`runs.engine._mark_attempt_running`, `_enqueue_step`) :
numéro de tentative, état de l'étape, options transmises à l'exécution, et ce qui se passe quand l'étape échoue avant ou après le passage en cours."""

from runs import engine
from runs.models import Execution
from tests.test_engine_start import raw_version
from tests.wf_helpers import launch, node, schema, step

SCRIPT = {"language": "python", "script": "x = 1\n", "outputs": [{"name": "x", "type": "integer"}]}


def test_a_script_is_attempted_once_and_queued_with_its_timeout(ws, world):
    user = world["designer"]
    v = raw_version(ws, "s1", [node("s", "script", timeout_seconds=7, **SCRIPT)], [], user)
    run = launch(ws, v, user)
    engine.advance(run.pk)
    sr = step(run, "s")
    ex = Execution.objects.get(step_run=sr)
    assert (sr.attempt, sr.status) == (1, "running")
    assert ex.limits == {"timeout_seconds": 7} and ex.pinned_runner is None and ex.connections == {}


def test_a_script_whose_binding_fails_has_already_taken_its_attempt_and_queues_nothing(ws, world):
    """Ordre conservé : la tentative est comptée AVANT l'évaluation des liaisons du script."""
    user = world["designer"]
    v = raw_version(
        ws,
        "s2",
        [node("s", "script", bindings={"v": "{{ inputs.n / 0 }}"}, **SCRIPT)],
        [],
        user,
        inputs=schema(["n"], n={"type": "integer"}),
    )
    run = launch(ws, v, user, {"n": 1})
    engine.advance(run.pk)
    sr = step(run, "s")
    assert sr.status == "failed" and sr.error["code"] == "EXPRESSION_ERROR" and sr.attempt == 1
    assert not Execution.objects.filter(step_run=sr).exists()


def test_an_action_is_attempted_once_and_keeps_its_connections(ws, world):
    user = world["designer"]
    v = raw_version(
        ws, "a1", [node("a", action="echo", inputs={"value": "x"}, connections={"slot": "ma-connexion"})], [], user
    )
    run = launch(ws, v, user)
    engine.advance(run.pk)
    sr = step(run, "a")
    ex = Execution.objects.get(step_run=sr)
    assert (sr.attempt, sr.status) == (1, "running") and ex.connections == {"slot": "ma-connexion"}


def test_an_ai_step_is_attempted_once_and_queued_with_its_prompt(ws, world):
    user = world["designer"]
    out = schema(["label"], label={"type": "string"})
    v = raw_version(ws, "i1", [node("i", "ai", provider="fake", prompt="Bonjour", output_schema=out)], [], user)
    run = launch(ws, v, user)
    engine.advance(run.pk)
    sr = step(run, "i")
    ex = Execution.objects.get(step_run=sr)
    assert (sr.attempt, sr.status) == (1, "running")
    assert ex.inputs == {"prompt": "Bonjour", "output_schema": out, "provider": "fake"}
    assert ex.limits is None and ex.pinned_runner is None and ex.connections == {}
