"""Execution state machine and durable claim/lease/fencing logic (PostgreSQL = source of truth).

Transitions: queued -> running -> {succeeded, failed, cancelled}; queued -> cancelled;
running -> queued (lease lost, retry safe). Delivery is at-least-once: a lost attempt of an action with external
side effects is NOT retried blindly (OUTCOME_UNKNOWN).

Claim policy: per-workspace concurrency cap (ORCH_MAX_CONCURRENT_PER_WORKSPACE), then fairness (workspace with
the fewest running executions first), then priority, then age.
"""

from datetime import timedelta

from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import Count, F, Q, Window
from django.db.models.functions import RowNumber
from django.utils import timezone

from audit.models import record

from . import proposed
from .models import Attempt, Execution, ExecutionEvent

S = Execution.Status
ALLOWED: dict[str, set[str]] = {
    S.QUEUED: {
        S.RUNNING,
        S.CANCELLED,
        S.FAILED,
    },  # FAILED : une exécution en file qui ne pourra jamais partir (runner imposé supprimé)
    S.RUNNING: {S.QUEUED, S.SUCCEEDED, S.FAILED, S.CANCELLED},
    S.SUCCEEDED: set(),
    S.FAILED: set(),
    S.CANCELLED: set(),
}


def _transition(execution: Execution, new: str) -> None:
    if new not in ALLOWED[execution.status]:
        raise ValueError(f"Transition interdite {execution.status} -> {new}")
    execution.status = new


def add_event(execution: Execution, type_: str, message: str, **data) -> ExecutionEvent:
    last = execution.events.order_by("-seq").values_list("seq", flat=True).first() or 0
    return ExecutionEvent.objects.create(
        execution=execution, seq=last + 1, type=type_, message=message[:300], data=data
    )


def enqueue(
    *,
    workspace,
    environment,
    action_version,
    user,
    inputs,
    step_run=None,
    priority=0,
    idempotency_key=None,
    connections=None,
    limits=None,
    pinned_runner=None,
):
    proposed.refuse_proposed_version(action_version)  # ADR 0025 : dernier barrage, toute exécution passe ici
    execution = Execution.objects.create(
        workspace=workspace,
        environment=environment,
        action_version=action_version,
        requested_by=user,
        inputs=inputs,
        step_run=step_run,
        priority=priority,
        connections=connections or {},
        limits=limits,
        idempotency_key=idempotency_key or None,
        pinned_runner=pinned_runner,
        pinned=pinned_runner is not None,  # imposé : jamais pris par un autre que lui
    )
    add_event(execution, "queued", "Demande enregistrée, en attente d'un worker.")
    return execution


@transaction.atomic
def _require_same_caller(existing, action_version, user):
    """Une clé d'idempotence ne rejoue jamais l'exécution d'une autre action ni d'un autre appelant (audit Z2-F2)."""
    if existing.action_version.action_id != action_version.action_id or existing.requested_by_id != user.pk:
        from .engine import IdempotencyConflict

        raise IdempotencyConflict()


def create_execution(*, workspace, environment, action_version, user, inputs, idempotency_key=None, connections=None):
    """Returns (execution, created). Same idempotency key in the workspace returns the existing run."""
    if idempotency_key:
        existing = Execution.objects.filter(workspace=workspace, idempotency_key=idempotency_key).first()
        if existing:
            _require_same_caller(existing, action_version, user)
            return existing, False
    try:
        with transaction.atomic():
            execution = enqueue(
                workspace=workspace,
                environment=environment,
                action_version=action_version,
                user=user,
                inputs=inputs,
                idempotency_key=idempotency_key,
                connections=connections,
            )
    except IntegrityError:
        existing = Execution.objects.get(workspace=workspace, idempotency_key=idempotency_key)
        _require_same_caller(existing, action_version, user)
        return existing, False
    record(
        "execution.create",
        actor=user,
        workspace=workspace,
        target=execution,
        action_slug=action_version.action.slug,
        version=action_version.version,
        environment=environment.kind,
    )
    return execution, True


MIN_AGENT_FOR_SUPPORT_FILES = (
    0,
    2,
    0,
)  # première version d'agent qui dépose les fichiers d'appui d'une tâche (rôles Ansible)


def _runnable(version, tags: set, runner) -> bool:
    """Cette version d'action peut-elle être prise par ce worker (`runner=None`) ou cet agent, portant ces étiquettes ? Les étiquettes exigées, puis les règles d'Ansible
    (ADR 0037) : un playbook sans étiquette n'est servi par personne, et un playbook qui utilise des rôles ne part pas sur un agent trop ancien pour les déposer."""
    if not set(version.required_tags or []) <= tags:
        return False
    if version.runtime == "ssh" and runner is not None:
        from .runner_pin import MIN_AGENT_FOR_SSH, agent_version_tuple

        if agent_version_tuple(runner.agent_version) < MIN_AGENT_FOR_SSH:
            return False
    if version.runtime != "ansible":
        return True
    if not version.required_tags:
        return False
    if runner is not None and version.ansible_roles:
        reported = tuple(int(x) if x.isdigit() else 0 for x in (runner.agent_version or "0").split(".")[:3])
        return reported >= MIN_AGENT_FOR_SUPPORT_FILES
    return True


@transaction.atomic
def claim_next(worker_id: str, runner=None, runtimes=None):
    """Claim one queued execution (SKIP LOCKED). Returns (execution, attempt_number) or None.

    Who may run what:
    - the built-in workers (`runner=None`) serve the *shared* pool: spaces that allow shared runners, jobs whose required
      tags they carry (ORCH_WORKER_TAGS);
    - a runner agent serves only its scope (the spaces it is dedicated to, or the shared pool), only runtimes it is
      allowed to run, jobs whose required tags it carries, never AI steps, and never more than its own concurrency.

    `runtimes` (built-in workers only) restricts the claim to those runtimes: a worker without the `exec` role (no Docker socket)
    only ever claims `("ai",)` — in-process AI steps — and can therefore never be handed a container action."""
    now = timezone.now()
    qs = Execution.objects.filter(
        status=S.QUEUED
    )  # sans verrou : on choisit d'abord les candidats, on ne verrouille que ceux-là (FOR UPDATE interdit avec une fonction de fenêtre)
    if runner is None:
        qs, tags = qs.filter(workspace__use_shared_runners=True, pinned=False), set(settings.ORCH_WORKER_TAGS)
        if runtimes is not None:
            qs = qs.filter(action_version__runtime__in=runtimes)
    else:
        if runner.paused or Execution.objects.filter(runner=runner, status=S.RUNNING).count() >= runner.max_concurrent:
            return None
        scope = (
            Q(workspace__in=runner.workspaces.all())
            if runner.scope == "dedicated"
            else Q(workspace__use_shared_runners=True)
        )
        qs = qs.filter(scope, action_version__runtime__in=runner.runtimes).exclude(action_version__runtime="ai")
        qs = qs.filter(
            Q(pinned=False) | Q(pinned_runner=runner)
        )  # une exécution imposée à un runner n'est pour aucun autre
        tags = set(runner.tags)
    running = dict(
        Execution.objects.filter(status=S.RUNNING)
        .values_list("workspace_id")
        .annotate(n=Count("id"))
        .values_list("workspace_id", "n")
    )
    cap = settings.ORCH_MAX_CONCURRENT_PER_WORKSPACE
    # Équité (AR5.4) : les espaces déjà au plafond sont écartés AVANT de choisir, et les candidats sont les plus anciens PAR ESPACE (fenêtre), pas les 200 plus anciens
    # tous espaces confondus — sinon un espace au plafond avec un long carnet remplissait la fenêtre de tâches inéligibles et en affamait un autre (reproduit : test_fairness.py).
    qs = qs.exclude(workspace_id__in=[w for w, n in running.items() if n >= cap])
    window = settings.ORCH_CLAIM_WINDOW_PER_WORKSPACE
    ranked = (
        qs.annotate(
            rn=Window(
                RowNumber(), partition_by=[F("workspace_id")], order_by=[F("priority").desc(), F("created_at").asc()]
            )
        )
        .filter(rn__lte=window)
        .values_list("pk", flat=True)
    )
    candidates = [
        c
        for c in Execution.objects.select_for_update(skip_locked=True, of=("self",))
        .select_related("action_version__action")
        .filter(pk__in=list(ranked), status=S.QUEUED)
        .order_by("-priority", "created_at")
        if _runnable(c.action_version, tags, runner)
    ]
    if not candidates:
        return None
    eligible = candidates  # les espaces au plafond ont déjà été exclus
    # fairness: least-loaded workspace first; stable w.r.t. priority/age thanks to min() keeping first minimum
    execution = min(eligible, key=lambda c: (-c.priority, running.get(c.workspace_id, 0)))
    _transition(execution, S.RUNNING)
    execution.attempt_count += 1
    execution.worker_id = worker_id
    execution.runner = runner
    execution.lease_expires_at = now + timedelta(seconds=settings.ORCH_LEASE_SECONDS)
    execution.started_at = execution.started_at or now
    execution.save()
    Attempt.objects.create(execution=execution, number=execution.attempt_count, worker_id=worker_id)
    add_event(
        execution, "attempt_started", f"Tentative {execution.attempt_count} démarrée.", attempt=execution.attempt_count
    )
    return execution, execution.attempt_count


@transaction.atomic
def fail_pinned(runner) -> int:
    """Le runner va être supprimé : les exécutions EN FILE qui lui étaient imposées échouent clairement (RUNNER_DELETED) au lieu d'attendre indéfiniment
    ou, pire, d'être reprises par un autre runner. Les exécutions en cours suivent la reprise habituelle (bail expiré)."""
    now = timezone.now()
    waiting = list(Execution.objects.select_for_update().filter(pinned_runner=runner, status=S.QUEUED))
    for ex in waiting:
        _transition(ex, S.FAILED)
        ex.error = {
            "code": "RUNNER_DELETED",
            "message": f"Le runner « {runner.name} » imposé à ce workflow a été supprimé.",
            "next_step": "Choisissez un autre runner dans les réglages du workflow, puis relancez.",
        }
        ex.finished_at = now
        ex.save()
        add_event(ex, "failed", ex.error["message"], code="RUNNER_DELETED")
        _wake_run_of(ex)
    return len(waiting)


def heartbeat(execution_id, attempt: int) -> bool:
    """Extend the lease; False if the attempt is no longer the live one (fenced out)."""
    updated = Execution.objects.filter(pk=execution_id, status=S.RUNNING, attempt_count=attempt).update(
        lease_expires_at=timezone.now() + timedelta(seconds=settings.ORCH_LEASE_SECONDS)
    )
    return bool(updated)


def attempt_is_live(execution_id, attempt: int) -> bool:
    """Is `attempt` still the running attempt of this execution? (the fencing test, without recording anything)"""
    return Execution.objects.filter(pk=execution_id, status=S.RUNNING, attempt_count=attempt).exists()


def cancel_requested(execution_id) -> bool:
    return Execution.objects.filter(pk=execution_id, cancel_requested=True).exists()


@transaction.atomic
def request_cancel(execution: Execution) -> None:
    """Cooperative first: queued runs cancel immediately; running ones get a flag that the worker honours
    (container stopped with a grace period, then killed). Effects already produced are not undone."""
    ex = Execution.objects.select_for_update().get(pk=execution.pk)
    if ex.status == S.QUEUED:
        _transition(ex, S.CANCELLED)
        ex.finished_at = timezone.now()
        ex.error = {"code": "CANCELLED", "message": "Annulée avant démarrage."}
        ex.save()
        add_event(ex, "cancelled", "Annulée avant démarrage.")
    elif ex.status == S.RUNNING and not ex.cancel_requested:
        ex.cancel_requested = True
        ex.save()
        add_event(ex, "cancel_requested", "Annulation demandée, arrêt en cours.")


@transaction.atomic
def complete_attempt(
    execution_id, attempt: int, *, ok: bool, result=None, error=None, logs="", exit_code=None, cancelled=False
) -> bool:
    """Record an attempt outcome. A late answer from an old attempt is rejected (fencing token)."""
    execution = Execution.objects.select_for_update().get(pk=execution_id)
    if execution.status != S.RUNNING or execution.attempt_count != attempt:
        Attempt.objects.filter(execution=execution, number=attempt, finished_at__isnull=True).update(
            status=Attempt.Status.LOST, finished_at=timezone.now(), logs=logs
        )
        add_event(
            execution, "stale_result_ignored", f"Résultat tardif de la tentative {attempt} ignoré.", attempt=attempt
        )
        return False
    now = timezone.now()
    Attempt.objects.filter(execution=execution, number=attempt).update(
        status=Attempt.Status.SUCCEEDED if ok else Attempt.Status.FAILED,
        finished_at=now,
        logs=logs,
        exit_code=exit_code,
    )
    if cancelled:
        _transition(execution, S.CANCELLED)
        execution.error = {
            "code": "CANCELLED",
            "message": "Annulée pendant l'exécution (effets déjà produits non annulés).",
        }
    else:
        _transition(execution, S.SUCCEEDED if ok else S.FAILED)
        # A failed SSH session keeps its already bounded and server-masked partial results for the workflow's error branch.
        execution.result, execution.error = (
            (result, None) if ok else (result if execution.action_version.runtime == "ssh" else None, error)
        )
    execution.finished_at, execution.lease_expires_at = now, None
    execution.save()
    _wake_run_of(execution)  # l'étape de workflow qui attend ce résultat doit être reprise tout de suite (AR4.4)
    if cancelled:
        add_event(execution, "cancelled", "Exécution annulée.")
    elif ok:
        add_event(execution, "succeeded", "Exécution terminée avec succès.")
    else:
        add_event(execution, "failed", error["message"] if error else "Échec.", code=(error or {}).get("code"))
    return True


@transaction.atomic
def reconcile_expired() -> int:
    """Handle orphaned runs whose lease expired (worker crash). Returns number of runs handled."""
    now = timezone.now()
    expired = list(
        Execution.objects.select_for_update(skip_locked=True, of=("self",))
        .select_related("action_version")
        .filter(status=S.RUNNING)
        .filter(Q(lease_expires_at__lt=now))
    )
    for ex in expired:
        Attempt.objects.filter(execution=ex, number=ex.attempt_count, finished_at__isnull=True).update(
            status=Attempt.Status.LOST, finished_at=now
        )
        av = ex.action_version
        unsafe = av.side_effects != av.SideEffects.NONE and not av.idempotent
        if unsafe:
            _transition(ex, S.FAILED)
            ex.error = {
                "code": "OUTCOME_UNKNOWN",
                "message": "Le worker a disparu pendant une action à effet externe : l'issue est inconnue.",
                "next_step": "Vérifiez dans le système cible si l'effet a eu lieu avant de relancer.",
            }
            ex.finished_at, ex.lease_expires_at = now, None
            add_event(ex, "outcome_unknown", "Issue inconnue : relance automatique refusée.")
        elif ex.attempt_count >= settings.ORCH_MAX_ATTEMPTS:
            _transition(ex, S.FAILED)
            ex.error = {
                "code": "ATTEMPTS_EXHAUSTED",
                "message": "Le nombre maximal de tentatives est atteint.",
                "next_step": "Relancez l'exécution ou contactez le propriétaire de l'action.",
            }
            ex.finished_at, ex.lease_expires_at = now, None
            add_event(ex, "failed", "Tentatives épuisées après perte de worker.")
        elif ex.cancel_requested:
            _transition(ex, S.CANCELLED)
            ex.finished_at, ex.lease_expires_at = now, None
            add_event(ex, "cancelled", "Annulée (worker perdu).")
        else:
            _transition(ex, S.QUEUED)
            ex.lease_expires_at = None
            add_event(ex, "requeued", f"Worker perdu : tentative {ex.attempt_count} abandonnée, nouvelle tentative.")
        ex.save()
        _wake_run_of(ex)  # échec définitif ou nouvelle tentative : le run doit le voir tout de suite
    return len(expired)


def _wake_run_of(execution) -> None:
    """Réveille le run dont une étape attend cette exécution (aucun effet pour une exécution lancée seule, sans workflow)."""
    from .models import WorkflowRun

    if execution.step_run_id:
        WorkflowRun.objects.filter(steps__pk=execution.step_run_id).update(next_check_at=timezone.now())
