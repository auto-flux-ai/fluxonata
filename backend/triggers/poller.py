"""Polling triggers, run by a thread of the WORKER process (never the web process)."""

import hashlib
import imaplib
import logging
import threading
from dataclasses import dataclass, field
from datetime import timedelta

from django.db import close_old_connections, transaction
from django.db.models import F
from django.utils import timezone

from runs import engine, http_node
from runs.serializers import validate_inputs_against
from tenancy.models import Membership
from tenancy.permissions import ROLE_PERMISSIONS, RUN
from workflows.expressions import resolve

from . import feeds, itemfilter
from .models import PollTrigger

log = logging.getLogger("fluxonata.poll")
MAX_SEEN = 5000
MAX_NEW_PER_POLL = 100
LEASE = timedelta(minutes=3)


def _dig(value, path: str):
    for key in [k for k in (path or "").split(".") if k]:
        if isinstance(value, dict):
            value = value.get(key)
        elif isinstance(value, list) and key.isdigit() and int(key) < len(value):
            value = value[int(key)]
        else:
            return None
    return value


def claim_due() -> PollTrigger | None:
    now = timezone.now()
    with transaction.atomic():
        t = (
            PollTrigger.objects.select_for_update(skip_locked=True, of=("self",))
            .select_related("workspace", "workflow", "environment", "created_by")
            .filter(enabled=True, next_poll_at__lte=now)
            .exclude(claimed_until__gt=now)
            .order_by("next_poll_at")
            .first()
        )
        if t is None:
            return None
        t.claimed_until = now + LEASE
        t.save(update_fields=["claimed_until"])
        return t


def _fetch_mail(t: PollTrigger):
    from vault.models import Connection

    from . import mail

    req = t.request
    conn = (
        Connection.objects.select_related("secret")
        .filter(workspace=t.workspace, name=req.get("connection"), kind="imap")
        .first()
    )
    if conn is None or conn.secret is None:
        return None, "Connexion e-mail (IMAP) introuvable ou sans secret."
    try:
        user, password = conn.login()
        session = mail.connect({**conn.config, "username": user}, password)
        try:
            return mail.fetch_new(
                session,
                req.get("folder") or conn.config.get("folder", "INBOX"),
                req.get("from_contains", ""),
                req.get("subject_contains", ""),
            ), None
        finally:
            try:
                session.logout()
            except Exception:  # noqa: BLE001
                log.debug("imap logout failed", exc_info=True)
    except mail.MailError as exc:
        return None, str(exc)
    except (
        OSError,
        imaplib.IMAP4.error,
    ) as exc:  # a read that timed out or a connection dropped in the middle of a poll
        return (
            None,
            f"Le serveur de messagerie n'a pas répondu à temps ({type(exc).__name__}) : le prochain relevé réessaiera.",
        )


def _fetch_sftp(t: PollTrigger):
    """Files of a folder (not sub-folders): `id` changes when a file is replaced (name + size + modification time)."""
    from . import sftp_watch

    return sftp_watch.list_files(t)


def _fetch_feed(t: PollTrigger):
    """Un flux RSS / Atom : (éléments normalisés, erreur). `(None, None)` : le serveur a répondu 304, le flux n'a pas changé."""
    url = str((t.request or {}).get("url") or "")
    try:
        data, state = feeds.fetch(url, t.etag, t.last_modified)
        if state["not_modified"]:
            return None, None
        parsed = feeds.parse(data or b"")
    except feeds.FeedError as exc:
        return None, str(exc)
    t.etag, t.last_modified = state["etag"], state["last_modified"]
    return parsed["items"], None


def _fetch(t: PollTrigger):
    """(items, error message). The request is prepared like an HTTP step (templates see no run data: inputs are empty)."""
    if t.source == "feed":
        return _fetch_feed(t)
    if t.source == "imap":
        return _fetch_mail(t)
    if t.source == "sftp":
        return _fetch_sftp(t)
    node = {**t.request, "type": "http", "mode": "reel"}
    try:
        spec = http_node.prepare(
            node, resolve, {"inputs": {}, "vars": {}, "steps": {}}, t.workspace_id, t.environment_id
        )
    except http_node.HttpStepError as exc:
        return None, exc.message
    result, error = http_node.execute_spec(spec, t.workspace, t.environment_id, t)
    if error:
        return None, error["message"]
    if result is None:
        return None, "Le service n'a renvoyé aucune réponse."
    if not result["ok"]:
        return None, f"Le service a répondu {result['status']}."
    items = _dig(result["body"], t.items_path) if t.items_path else result["body"]
    if not isinstance(items, list):
        return None, "La réponse ne contient pas de liste à l'emplacement indiqué."
    return items, None


def _start(t, inputs: dict, key: str, prefix: str = "poll", trigger: str = "poll"):
    version = t.workflow.latest_version()
    owner = t.created_by
    member = Membership.objects.filter(user=owner, workspace=t.workspace).first() if owner else None
    if version is None or member is None or RUN not in ROLE_PERMISSIONS[member.role]:
        raise PermissionError("Le créateur du déclencheur n'a plus le droit de lancer ce workflow.")
    problems = validate_inputs_against(version.input_schema, inputs)
    if problems:
        raise ValueError(f"Entrées du workflow non satisfaites : {', '.join(problems)}")
    run, _ = engine.start_run(
        workspace=t.workspace,
        environment=t.environment,
        workflow_version=version,
        user=owner,
        inputs=inputs,
        idempotency_key=f"{prefix}-{t.pk}-{key}"[:120],
        trigger=trigger,
    )
    return run


@dataclass
class Plan:
    """Ce qu'un relevé décide : les nouveaux éléments, ce qui part, ce qui est écarté par le filtre, ce qui attend le plafond horaire."""

    first: bool = False
    fresh: list = field(default_factory=list)  # (id, élément) jamais vus
    firing: list = field(default_factory=list)  # ce qui part
    blocked: int = 0  # écartés par le filtre (mémorisés comme vus)
    deferred_ids: set = field(
        default_factory=set
    )  # au-delà du plafond horaire : ni lancés ni mémorisés, le relevé suivant les reprendra


def _identify(items: list, id_path: str):
    ids, missing = [], False
    for it in items:
        ident = _dig(it, id_path)
        if ident is None:
            missing = True
        else:
            ids.append(str(ident)[:200])
    return ids, missing


def _capacity(t, now, prefix: str = "poll") -> int:
    """Combien d'exécutions ce déclencheur peut encore lancer dans l'heure (plafond `max_runs_per_hour`)."""
    from runs.models import WorkflowRun

    used = WorkflowRun.objects.filter(
        workspace=t.workspace_id,
        idempotency_key__startswith=f"{prefix}-{t.pk}-",
        created_at__gte=now - timedelta(hours=1),
    ).count()
    return max(0, t.max_runs_per_hour - used)


def _apply_filter(t: PollTrigger, fresh: list, now) -> tuple[list, int]:
    """Les nouveaux éléments qui passent le filtre (avec leur verdict dans `match`), et le nombre d'écartés."""
    if not t.item_filter:
        return fresh, 0
    kept = []
    for ident, it in fresh:
        verdict = itemfilter.evaluate(t.item_filter, it, now)
        if verdict.passed:
            kept.append((ident, {**it, "match": {"score": verdict.score, "rules": verdict.why[:10]}}))
    return kept, len(fresh) - len(kept)


def _plan(t: PollTrigger, items: list, ids: list, now) -> Plan:
    seen = set(t.seen_ids)
    plan = Plan(first=not t.baselined, fresh=[(i, it) for i, it in zip(ids, items, strict=True) if i not in seen])
    if plan.first and not t.fire_existing:
        return plan
    kept, plan.blocked = _apply_filter(t, plan.fresh, now)
    room = _capacity(t, now)
    plan.firing = kept[: min(MAX_NEW_PER_POLL, room)]
    plan.deferred_ids = {i for i, _ in kept[len(plan.firing) :]} if room < len(kept) else set()
    return plan


def _launch(t: PollTrigger, firing: list) -> None:
    if t.mode == PollTrigger.Mode.BATCH and firing:
        key = hashlib.sha256("|".join(i for i, _ in firing).encode()).hexdigest()[:24]
        _start(t, {"items": [it for _, it in firing]}, key)
    else:
        for ident, it in firing:
            _start(t, {"item": it}, hashlib.sha256(ident.encode()).hexdigest()[:24])


def _remember(t: PollTrigger, plan: Plan) -> None:
    """Mémorise comme vus les nouveaux éléments traités (lancés ou écartés par le filtre), pas ceux que le plafond a fait attendre."""
    t.seen_ids = [*t.seen_ids, *[i for i, _ in plan.fresh if i not in plan.deferred_ids]][-MAX_SEEN:]
    t.baselined = True


def _note(t: PollTrigger, items: list, plan: Plan, preview: bool) -> str:
    extra = (f" ; {plan.blocked} écarté(s) par le filtre" if plan.blocked else "") + (
        f" ; {len(plan.deferred_ids)} en attente (plafond de {t.max_runs_per_hour} exécutions par heure)"
        if plan.deferred_ids
        else ""
    )
    if preview:
        return f"Essai : {len(items)} élément(s), {len(plan.fresh)} nouveau(x) ; {len(plan.firing)} exécution(s) seraient lancées{extra}."
    if plan.first and not t.fire_existing:
        return f"{len(items)} élément(s) mémorisé(s) (premier relevé : rien n'est lancé)."
    return f"{len(items)} élément(s), {len(plan.firing)} exécution(s) lancée(s){extra}."


def _preview_rows(t: PollTrigger, items: list, now) -> list[dict]:
    """Pour l'essai : les 30 premiers éléments du flux, avec le verdict du filtre et ses raisons (de quoi régler le filtre sans rien lancer)."""
    rows = []
    for it in items[:30]:
        verdict = itemfilter.evaluate(t.item_filter, it, now)
        rows.append(
            {
                "title": str(it.get("title") or it.get("id") or "")[:140],
                "link": str(it.get("link") or "")[:300],
                "published": it.get("published"),
                "passed": verdict.passed,
                "score": verdict.score,
                "why": verdict.why[:8],
            }
        )
    return rows


def _poll(t: PollTrigger, now) -> tuple[bool, str]:
    items, error = _fetch(t)
    if error:
        return False, error
    if items is None:  # flux inchangé (304) : rien à faire
        return True, "Flux inchangé depuis le dernier relevé."
    ids, missing = _identify(items, t.id_path)
    if missing:
        return False, "Certains éléments n'ont pas d'identifiant à l'emplacement indiqué."
    plan = _plan(t, items, ids, now)
    if t.preview_next:
        t.last_preview = _preview_rows(t, items, now)
        return True, _note(t, items, plan, True)
    _launch(t, plan.firing)
    _remember(t, plan)
    PollTrigger.objects.filter(pk=t.pk).update(
        fired_total=F("fired_total") + len(plan.firing), filtered_total=F("filtered_total") + plan.blocked
    )
    return True, _note(t, items, plan, False)


def poll_once(t: PollTrigger) -> None:
    """One poll of one trigger; always leaves the trigger scheduled again."""
    now = timezone.now()
    try:
        ok, note = _poll(t, now)
    except (PermissionError, ValueError) as exc:
        ok, note = False, str(exc)
    except Exception:  # noqa: BLE001
        log.exception("poll trigger %s failed", t.pk)
        ok, note = False, "Erreur interne pendant le relevé."
    PollTrigger.objects.filter(pk=t.pk).update(
        seen_ids=t.seen_ids,
        baselined=t.baselined,
        etag=t.etag,
        last_modified=t.last_modified,
        last_preview=t.last_preview,
        preview_next=False,
        last_poll_at=now,
        last_ok=ok,
        last_note=note[:300],
        next_poll_at=now + timedelta(seconds=t.interval_seconds),
        claimed_until=None,
    )


def process_one() -> bool:
    t = claim_due()
    if t is None:
        return False
    poll_once(t)
    return True


def run_loop(worker_id: str, stop=None, poll_seconds: float = 2.0) -> None:
    stop = stop or threading.Event()
    while not stop.is_set():
        close_old_connections()
        try:
            if process_one():
                continue
        except Exception:  # noqa: BLE001
            log.exception("poll loop iteration failed")
        stop.wait(poll_seconds)
