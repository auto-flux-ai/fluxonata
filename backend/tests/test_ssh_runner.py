"""Routage d'une étape SSH native vers le runner imposé au workflow."""

import base64
import hashlib
import json
import shutil
import subprocess
from types import SimpleNamespace

import pytest
from django.utils import timezone

from runs import engine, runner_api, services
from runs.models import Execution, Runner
from runs.runners import DockerRunner, _parse, _prepare
from tests.ssh_helpers import PASSWORD
from tests.wf_helpers import launch, node, publish
from workflows.models import Workflow


def make_runner(name="ssh-local", *, runtimes=None, version="0.3.0"):
    token = f"orr_{name}" + "0" * 40
    return Runner.objects.create(
        name=name,
        scope="shared",
        runtimes=runtimes if runtimes is not None else ["ssh"],
        tags=[],
        token_hash=hashlib.sha256(token.encode()).hexdigest(),
        token_prefix=token[:12],
        agent_version=version,
        last_contact_at=timezone.now(),
    )


def ssh_version(ws, world, *, mode="reel", slug="ssh-sur-runner"):
    step = node(
        "s",
        "ssh",
        connection="cible",
        mode=mode,
        session="exec",
        commands=[{"id": "c1", "run": "echo ok"}],
    )
    return publish(ws, slug, [step], [], user=world["designer"])


def pin(slug, runner):
    Workflow.objects.filter(slug=slug).update(runner=runner)


@pytest.mark.django_db
def test_real_ssh_is_claimed_only_by_the_pinned_runner_and_secrets_are_materialized_after_claim(ssh_ws, target, world):
    runner = make_runner()
    version = ssh_version(ssh_ws, world)
    pin("ssh-sur-runner", runner)
    run = launch(ssh_ws, version, world["designer"])

    engine.advance(run.pk)
    execution = Execution.objects.get()
    step = run.steps.get(node_id="s")
    assert execution.pinned_runner == runner and execution.action_version.runtime == "ssh"
    assert execution.inputs["connection"] == "cible" and PASSWORD not in json.dumps(execution.inputs)
    assert step.http_job is None and services.claim_next("worker-intégré") is None

    job = runner_api._claim_one(runner)
    execution.refresh_from_db()
    assert job is not None and job["runtime"] == "ssh"
    assert PASSWORD not in json.dumps(job["inputs"]) and PASSWORD not in json.dumps(job["env"])
    secret_env = job["inputs"]["hops"][0]["secret_env"]
    assert base64.b64decode(job["env"][secret_env]).decode() == PASSWORD
    assert execution.mask_blob and PASSWORD not in json.dumps(execution.inputs)


@pytest.mark.django_db
def test_without_a_pinned_runner_real_ssh_stays_on_the_platform(ssh_ws, target, world):
    version = ssh_version(ssh_ws, world, slug="ssh-plateforme")
    run = launch(ssh_ws, version, world["designer"])
    engine.advance(run.pk)
    step = run.steps.get(node_id="s")
    assert not Execution.objects.exists()
    assert step.status == "waiting" and step.http_job["state"] == "queued"


@pytest.mark.django_db
def test_test_mode_remains_a_simulation_without_runner_job(ssh_ws, target, world):
    runner = make_runner()
    version = ssh_version(ssh_ws, world, mode="test", slug="ssh-simule")
    pin("ssh-simule", runner)
    run = launch(ssh_ws, version, world["designer"])
    engine.advance(run.pk)
    step = run.steps.get(node_id="s")
    assert step.status == "succeeded" and step.output["simulated"] is True
    assert not Execution.objects.exists() and step.http_job is None


@pytest.mark.django_db
@pytest.mark.parametrize("runtimes,version", [(["python"], "0.3.0"), (["ssh"], "0.2.0")])
def test_an_incompatible_pinned_runner_fails_before_any_job(ssh_ws, target, world, runtimes, version):
    runner = make_runner(runtimes=runtimes, version=version)
    workflow = ssh_version(ssh_ws, world, slug=f"ssh-refuse-{version}-{runtimes[0]}")
    pin(workflow.workflow.slug, runner)
    run = launch(ssh_ws, workflow, world["designer"])
    engine.advance(run.pk)
    step = run.steps.get(node_id="s")
    assert step.status == "failed" and step.error["code"] == "RUNNER_INCOMPATIBLE"
    assert not Execution.objects.exists()


@pytest.mark.django_db
@pytest.mark.parametrize("host", ["169.254.169.254", "10.9.8.7", "metadata.google.internal"])
def test_the_platform_address_policy_still_applies_to_a_step_sent_to_a_pinned_runner(ssh_ws, target, world, host):
    """Un hôte interdit ou privé non autorisé est refusé par la plateforme AVANT tout envoi au runner : ni secret remis, ni job."""
    from vault.models import Connection

    Connection.objects.filter(name="cible").update(config={**Connection.objects.get(name="cible").config, "host": host})
    runner = make_runner()
    workflow = ssh_version(ssh_ws, world, slug="ssh-refuse-hote")
    pin("ssh-refuse-hote", runner)
    run = launch(ssh_ws, workflow, world["designer"])
    engine.advance(run.pk)
    execution = Execution.objects.get()
    assert runner_api._claim_one(runner) is None  # refusé à l'attribution : aucun matériel n'est envoyé
    execution.refresh_from_db()
    assert execution.status == "failed" and execution.error["code"] == "SSH_BLOCKED"
    assert not execution.mask_blob


@pytest.mark.django_db
def test_failed_runner_ssh_keeps_its_bounded_partial_result(ssh_ws, target, world):
    runner = make_runner()
    version = ssh_version(ssh_ws, world, slug="ssh-partiel")
    pin("ssh-partiel", runner)
    run = launch(ssh_ws, version, world["designer"])
    engine.advance(run.pk)
    execution = Execution.objects.get()
    runner_api._claim_one(runner)
    partial = {"status": "failed", "results": [{"id": "c1", "status": "failed"}]}
    assert services.complete_attempt(
        execution.pk,
        1,
        ok=False,
        result=partial,
        error={"code": "SSH_REMOTE_STATUS", "message": "échec"},
    )
    execution.refresh_from_db()
    assert execution.result == partial
    engine.advance(run.pk)
    step = run.steps.get(node_id="s")
    assert step.status == "failed" and step.output == partial


def test_runner_protocol_keeps_a_partial_result_from_a_failed_runtime():
    envelope = b'{"protocol":1,"ok":false,"result":{"status":"failed"},"error":{"code":"SSH_CONNECT","message":"x"}}\n'
    outcome = _parse(envelope, b"", 1)
    assert outcome.ok is False and outcome.result == {"status": "failed"}


def test_ssh_runtime_package_contains_the_isolated_harness_and_its_modules():
    version = SimpleNamespace(runtime="ssh", source="{}", entrypoint="run", support_files={})
    work = _prepare(version, {"invalid": True})
    try:
        assert (work / "harness.py").is_file()
        assert (work / "core" / "netsec.py").is_file()
        assert (work / "runs" / "ssh_core.py").is_file()
        assert (work / "runs" / "ssh_shell.py").is_file()
    finally:
        shutil.rmtree(work, ignore_errors=True)


def _ssh_image_ready() -> bool:
    from django.conf import settings

    return (
        bool(shutil.which("docker"))
        and subprocess.run(
            ["docker", "image", "inspect", settings.ORCH_ANSIBLE_IMAGE], capture_output=True, check=False
        ).returncode
        == 0
    )


@pytest.mark.skipif(not _ssh_image_ready(), reason="docker ou image SSH/Ansible indisponible")
def test_ssh_harness_starts_in_its_isolated_container_and_rejects_an_invalid_mission():
    version = SimpleNamespace(
        runtime="ssh",
        source="{}",
        entrypoint="run",
        network_policy="none",
        limits={"memory_mb": 128},
        support_files={},
    )
    outcome = DockerRunner().run(version, {"invalid": True}, 20, env={})
    assert outcome.ok is False
    assert outcome.error == {"code": "SSH_CONFIG", "message": "Mission SSH invalide."}
