"""HTTP protocol of runner agents (see docs/RUNNERS.md). The runner pulls jobs; the platform never connects to it.

GET|POST /api/v1/runner/me/                    configuration (POST: the agent reports its version/platform/runtimes)
POST     /api/v1/runner/jobs/request/          long-poll for the next job it may run (204 when none)
POST     /api/v1/runner/jobs/<id>/heartbeat/   extend the lease; answers whether to cancel (409 when fenced out)
POST     /api/v1/runner/jobs/<id>/complete/    hand the outcome back (masked, validated and recorded by the platform)
"""

import json
import threading
import time

from django.conf import settings
from rest_framework import serializers
from rest_framework.exceptions import NotFound
from rest_framework.response import Response
from rest_framework.views import APIView

from audit.models import record
from vault.external import ExternalVaultError
from vault.injection import InjectionError, resolve_env

from . import services, ssh_node
from .finalize import finalize_attempt
from .inventory_inputs import InventoryError, effective_inputs, effective_support_files
from .models import Execution, Runner
from .runner_auth import IsRunner, RunnerAuthentication, RunnerThrottle
from .runners import RunOutcome

RUNNER_PROTOCOL = (
    1  # numéro du protocole agent ↔ plateforme (docs/VERSIONING.md) ; un changement incompatible incrémente ce numéro
)


def _version_tuple(v: str) -> tuple:
    return tuple(int(x) if x.isdigit() else 0 for x in str(v).split(".")[:4])


def agent_too_old(request) -> str | None:
    """La version annoncée par l'agent (en-tête User-Agent `fluxonata-runner/x.y.z`) est-elle inférieure au minimum exigé ? (None = acceptée ou pas d'exigence)"""
    minimum = settings.ORCH_MIN_AGENT_VERSION
    if not minimum:
        return None
    ua = request.headers.get("User-Agent", "")
    version = ua.split("fluxonata-runner/", 1)[1].split()[0] if "fluxonata-runner/" in ua else "0"
    return minimum if _version_tuple(version) < _version_tuple(minimum) else None


class RunnerView(APIView):
    authentication_classes = [RunnerAuthentication]
    permission_classes = [IsRunner]
    throttle_classes = [RunnerThrottle]


def _config(runner: Runner) -> dict:
    return {
        "id": str(runner.id),
        "name": runner.name,
        "scope": runner.scope,
        "tags": runner.tags,
        "runtimes": runner.runtimes,
        "max_concurrent": runner.max_concurrent,
        "paused": runner.paused,
        "lease_seconds": settings.ORCH_LEASE_SECONDS,
        "heartbeat_seconds": max(2, settings.ORCH_LEASE_SECONDS // 3),
        "long_poll_seconds": settings.ORCH_RUNNER_LONG_POLL_SECONDS,
        "protocol": RUNNER_PROTOCOL,
        "min_agent_version": settings.ORCH_MIN_AGENT_VERSION,
    }


class MeIn(serializers.Serializer):
    version = serializers.CharField(max_length=40, required=False, allow_blank=True, default="")
    platform = serializers.CharField(max_length=120, required=False, allow_blank=True, default="")


class RunnerMeView(RunnerView):
    def get(self, request):
        return Response(_config(request.auth))

    def post(self, request):
        ser = MeIn(data=request.data)
        ser.is_valid(raise_exception=True)
        Runner.objects.filter(pk=request.auth.pk).update(
            agent_version=ser.validated_data["version"], platform=ser.validated_data["platform"]
        )
        return Response(_config(Runner.objects.get(pk=request.auth.pk)))


def _spec(execution: Execution, attempt: int, env: dict, inputs: dict, support_files: dict) -> dict:
    v = execution.action_version
    limits = {**v.limits, **(execution.limits or {})}  # per-execution override (script tasks); versions stay immutable
    return {
        "job_id": str(execution.id),
        "attempt": attempt,
        "workspace": execution.workspace.slug,
        "runtime": v.runtime,
        "entrypoint": v.entrypoint,
        "source": v.source,
        "network_policy": v.network_policy,
        "limits": limits,
        "timeout_seconds": int(limits.get("timeout_seconds", 30)),
        "inputs": inputs,
        "support_files": support_files,  # rôles Ansible (chemin relatif -> texte) ; vide pour les autres langages
        "env": env,
        "lease_seconds": settings.ORCH_LEASE_SECONDS,
    }


def _freeze_mask(execution, to_mask: list[str]) -> None:
    """Fige, chiffrée, la liste de ce qui sera masqué à la fin : un secret changé ou une résolution en échec entre-temps ne démasque rien."""
    if not to_mask:
        return
    from vault import crypto

    blob = crypto.encrypt(json.dumps(sorted(set(to_mask))), "run-mask")[1]
    Execution.objects.filter(pk=execution.pk).update(mask_blob=blob)


def _mask_list(ex) -> list[str]:
    """Les valeurs figées à l'attribution, plus celles que le coffre donne maintenant ; si rien n'est connu, `None` (on ne publie rien en clair)."""
    from vault import crypto

    frozen: list[str] = []
    if ex.mask_blob:
        try:
            frozen = json.loads(crypto.decrypt(ex.mask_blob, "run-mask"))
        except Exception:  # noqa: BLE001 - clé absente ou donnée illisible : traité comme une liste inconnue
            frozen = []
    try:
        _, now = resolve_env(ex, ex.action_version, audit=False)  # the platform masks, not the runner
    except InjectionError:
        now = []
    return sorted(set(frozen) | set(now))


def _claim_one(runner: Runner) -> dict | None:
    while True:
        claimed = services.claim_next(f"runner:{runner.name}", runner)
        if claimed is None:
            return None
        execution, attempt = claimed
        try:
            if execution.action_version.runtime == "ssh":
                inputs, env, to_mask = ssh_node.runner_material(
                    execution.inputs, execution.workspace, execution.environment_id
                )
                support = {}
            else:
                env, to_mask = resolve_env(
                    execution, execution.action_version
                )  # decrypted here, handed to THIS job only
                support = effective_support_files(execution)  # rôles Ansible figés de la version d'action
                inputs = effective_inputs(
                    execution
                )  # `inventory_ref` -> rendered inventory, resolved here by the platform
        except (InjectionError, ExternalVaultError, ssh_node.SshStepError) as exc:
            services.complete_attempt(
                execution.id,
                attempt,
                ok=False,
                error={
                    "code": exc.code,
                    "message": exc.message,
                    "next_step": "Vérifiez la connexion dans « Connexions ».",
                },
            )
            continue  # that job is over; look for the next one
        except InventoryError as exc:
            services.complete_attempt(
                execution.id,
                attempt,
                ok=False,
                error={
                    "code": exc.code,
                    "message": exc.message,
                    "next_step": "Vérifiez l'inventaire dans « Inventaires ».",
                },
            )
            continue
        _freeze_mask(execution, to_mask)
        return _spec(execution, attempt, env, inputs, support)


class RequestIn(serializers.Serializer):
    wait = serializers.IntegerField(min_value=0, max_value=300, required=False, default=0)


# AR1.3 — une attente longue occupe un thread de l'API pendant toute sa durée (ADR 0013). Sans plafond, quelques dizaines de runners en
# attente prennent les 16 threads de la pile de production et l'interface ne répond plus. On plafonne donc, PAR PROCESSUS, le nombre
# d'attentes simultanées (ORCH_RUNNER_LONG_POLL_SLOTS) : au-delà, la demande ne bloque pas, elle reçoit « réessayez dans N s ».
_lp_lock = threading.Lock()
_lp_active = 0


def _enter_long_poll() -> bool:
    global _lp_active
    with _lp_lock:
        if _lp_active >= settings.ORCH_RUNNER_LONG_POLL_SLOTS:
            return False
        _lp_active += 1
        return True


def _leave_long_poll() -> None:
    global _lp_active
    with _lp_lock:
        _lp_active = max(0, _lp_active - 1)


class JobRequestView(RunnerView):
    def post(self, request):
        if (minimum := agent_too_old(request)) is not None:  # AR3.7 : 426 Upgrade Required, avec la version à installer
            return Response(
                {
                    "error": {
                        "code": "agent_too_old",
                        "message": f"Mettez l'agent à jour (version minimale {minimum}).",
                        "details": {"min_agent_version": minimum},
                    }
                },
                status=426,
            )
        ser = RequestIn(data=request.data)
        ser.is_valid(raise_exception=True)
        deadline = time.monotonic() + min(ser.validated_data["wait"], settings.ORCH_RUNNER_LONG_POLL_SECONDS)
        runner = request.auth
        slot = False  # le créneau d'attente n'est pris qu'au moment où l'on va réellement dormir
        try:
            while True:
                runner = Runner.objects.filter(
                    pk=runner.pk
                ).first()  # pause / token rotation / deletion apply to a waiting call
                if runner is None:
                    return Response(
                        {"error": {"code": "runner_revoked", "message": "Runner supprimé.", "details": None}},
                        status=401,
                    )
                job = None if runner.paused else _claim_one(runner)
                if job is not None:
                    return Response(job)  # une tâche disponible est toujours servie, même quand les créneaux sont pris
                if time.monotonic() >= deadline:
                    return Response(status=204)
                if not slot:
                    slot = _enter_long_poll()
                    if not slot:
                        retry = settings.ORCH_RUNNER_BUSY_RETRY_SECONDS
                        return Response(
                            {
                                "error": {
                                    "code": "long_poll_busy",
                                    "message": "Trop d'attentes longues en cours sur ce serveur : réessayez.",
                                    "details": {"retry_after": retry},
                                }
                            },
                            status=429,
                            headers={"Retry-After": str(retry)},
                        )
                time.sleep(1.0)
        finally:
            if slot:
                _leave_long_poll()


def _job(runner: Runner, pk) -> Execution:
    """A runner only ever sees its own jobs (same answer for 'unknown' and 'someone else's')."""
    ex = Execution.objects.select_related("action_version", "workspace").filter(pk=pk, runner=runner).first()
    if ex is None:
        raise NotFound()
    return ex


class HeartbeatIn(serializers.Serializer):
    attempt = serializers.IntegerField(min_value=1)


class JobHeartbeatView(RunnerView):
    def post(self, request, pk):
        ser = HeartbeatIn(data=request.data)
        ser.is_valid(raise_exception=True)
        ex = _job(request.auth, pk)
        if not services.heartbeat(ex.id, ser.validated_data["attempt"]):
            return Response(
                {
                    "error": {
                        "code": "stale",
                        "message": "Cette tentative n'est plus la tentative en cours.",
                        "details": None,
                    }
                },
                status=409,
            )
        return Response({"cancel": services.cancel_requested(ex.id)})


class CompleteIn(serializers.Serializer):
    attempt = serializers.IntegerField(min_value=1)
    ok = serializers.BooleanField()
    result = serializers.JSONField(required=False, allow_null=True, default=None)
    error = serializers.JSONField(required=False, allow_null=True, default=None)
    logs = serializers.CharField(required=False, allow_blank=True, default="", trim_whitespace=False)
    exit_code = serializers.IntegerField(required=False, allow_null=True, default=None)
    cancelled = serializers.BooleanField(required=False, default=False)


def _clean_error(error) -> dict | None:
    if not isinstance(error, dict):
        return None
    return {k: str(error[k])[:300] for k in ("code", "message", "next_step") if k in error}


class JobCompleteView(RunnerView):
    def post(self, request, pk):
        ser = CompleteIn(data=request.data)
        ser.is_valid(raise_exception=True)
        d = ser.validated_data
        ex = _job(request.auth, pk)
        logs = d["logs"][-settings.ORCH_MAX_LOG_BYTES :]
        outcome = RunOutcome(
            d["ok"],
            result=d["result"],
            error=_clean_error(d["error"]),
            logs=logs,
            exit_code=d["exit_code"],
            cancelled=d["cancelled"],
        )
        if outcome.result is not None and len(json.dumps(outcome.result)) > settings.ORCH_MAX_RESULT_BYTES:
            outcome = RunOutcome(
                False,
                error={"code": "RESULT_TOO_LARGE", "message": "Le résultat dépasse la taille autorisée."},
                logs=logs,
                exit_code=d["exit_code"],
            )
        to_mask = _mask_list(ex)
        if not to_mask and ex.action_version.secrets_required and ex.connections:
            # des secrets avaient été remis au runner mais aucune liste de masquage n'est disponible : rien n'est publié en clair
            outcome.logs = "[journal retiré : les secrets de la tâche n'ont pas pu être résolus pour le masquage]"
            if outcome.ok:
                outcome.result = {}
        finalized = finalize_attempt(ex, d["attempt"], outcome, to_mask)
        if finalized and ex.mask_blob:
            Execution.objects.filter(pk=ex.pk).update(mask_blob="")  # les valeurs figées ne restent pas en base
        if finalized and ex.action_version.runtime == "ssh":
            result = outcome.result if isinstance(outcome.result, dict) else {}
            spec = ex.inputs if isinstance(ex.inputs, dict) else {}
            record(
                "ssh.session",
                workspace=ex.workspace,
                target=ex.step_run or ex,
                hops=len(spec.get("jumps") or []),
                session=spec.get("session", "exec"),
                items=len(result.get("results") or []),
                status=result.get("status", "failed"),
                error_type=result.get("error_type"),
                secrets_used=sorted((spec.get("secrets") or {}).values()),
                runner=ex.runner.name if ex.runner else "",
            )
        if not finalized:
            return Response(
                {"error": {"code": "stale", "message": "Résultat tardif ignoré.", "details": None}}, status=409
            )
        return Response({"recorded": True})
