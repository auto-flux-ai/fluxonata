"""MCP de conception — SUIVRE les exécutions et DEMANDER un lancement (ADR 0025, amendement du 2026-11-26).

Lecture : `list_runs`, `get_run` (étapes, sorties, erreurs, événements), `list_run_requests`, `get_run_request`. Mêmes droits que l'interface :
dossiers privés respectés, aucun jeton de reprise d'une attente, journaux déjà masqués par les workers.

Lancement : `request_run` dépose une demande (dev ou recette seulement) qu'une personne connectée confirme dans l'interface
(Approbations › Lancements demandés par un assistant) ; sans confirmation, elle expire. Seule exception : si un administrateur a activé la « validation
automatique » de l'espace, la demande est lancée tout de suite au nom du propriétaire du jeton. Voir `runs/run_requests.py` pour les garde-fous."""

import json
import threading
import time

from django.conf import settings
from django.http import Http404
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from rest_framework import serializers

from audit.models import record
from runs import run_requests
from runs.approval_wait import approval_wait
from runs.models import RunRequest, StepRun, WorkflowRun
from workflows import access

from .mcp_design_common import FIELDS, LIMIT, SLUG, _cursor, _limit, _ok, _project, _spec, _text
from .models import Workflow

STEP_OUTPUT = 2_000  # caractères de sortie par étape dans get_run (la sortie entière : paramètre `step`)
STEP_FULL = 20_000
LOG_TAIL = 1_500
LOG_FULL = 8_000
MAX_EVENTS = 40
DEFAULT_EVENTS = 10
WAIT_DEFAULT, WAIT_MAX, POLL_SECONDS = (
    30,
    50,
    1.0,
)  # sans flux : bornée sous le délai de lecture de la passerelle (60 s)
WAIT_DEFAULT_STREAM, WAIT_MAX_STREAM = 120, 600  # en flux SSE (un signe de vie toutes les 10 s)
UNTIL = ("finished", "failed", "waiting_approval")
RUN_STATUS = [s for s, _ in WorkflowRun.Status.choices]


def _json_clip(value, limit: int):
    """La valeur telle quelle si elle tient ; sinon son JSON tronqué (texte), avec l'indication."""
    text = json.dumps(value, ensure_ascii=False, default=str)
    if len(text) <= limit:
        return value, False
    return text[:limit], True


def _clip_fields(value, limit: int):
    """Une sortie trop grande est coupée CHAMP PAR CHAMP : un champ volumineux n'avale plus la part des autres. Les petits champs restent
    entiers, les gros se partagent le reste. Renvoie (valeur, coupée, [{field, size, shown}])."""
    text = json.dumps(value, ensure_ascii=False, default=str)
    if len(text) <= limit:
        return value, False, []
    if not isinstance(value, dict) or not value:
        return text[:limit], True, []
    sizes = {k: len(json.dumps(v, ensure_ascii=False, default=str)) for k, v in value.items()}
    out: dict = {}
    cut: list = []
    left = limit
    for i, k in enumerate(sorted(value, key=lambda name: sizes[name])):
        share = max(left // (len(value) - i), 100)
        if sizes[k] <= share:
            out[k], left = value[k], left - sizes[k]
        else:
            out[k] = json.dumps(value[k], ensure_ascii=False, default=str)[:share]
            cut.append({"field": k, "size": sizes[k], "shown": share})
            left -= share
    return {k: out[k] for k in value}, True, cut


def _parent_of(r: WorkflowRun) -> dict:
    step = r.parent_step
    if step is None:
        return {}
    return {"parent": {"run_id": str(step.run_id), "step": step.node_id, "index": r.child_index}}


def _run_row(r: WorkflowRun) -> dict:
    return {
        "run_id": str(r.id),
        "workflow": r.definition["workflow"]["slug"],
        "version": r.definition["workflow"]["version"],
        "environment": r.environment.kind,
        "status": r.status,
        "requested_by": getattr(r.requested_by, "username", None),
        "created_at": r.created_at.isoformat(),
        "finished_at": r.finished_at.isoformat() if r.finished_at else None,
        "error": (r.error or {}).get("message") if r.error else None,
        **({"error_code": (r.error or {}).get("code")} if r.error else {}),
        **_parent_of(r),
    }


def _visible_runs(ws, user):
    qs = WorkflowRun.objects.filter(workspace=ws, parent_step__isnull=True).select_related(
        "environment", "requested_by", "workflow_version__workflow"
    )
    return access.only_token_environments(access.visible_runs(qs, user, ws), user)


def _since(args):
    raw = args.get("since")
    if raw in (None, ""):
        return None
    when = parse_datetime(raw) if isinstance(raw, str) else None
    if when is None:
        raise serializers.ValidationError({"since": "Date et heure ISO 8601 (ex. 2026-12-01T08:00:00)."})
    return when if when.tzinfo else timezone.make_aware(when)


def _compact_row(r: WorkflowRun) -> str:
    """Une ligne par exécution : de quoi choisir sans relire des objets entiers."""
    seconds = _seconds(r.created_at, r.finished_at)
    code = f" {(r.error or {}).get('code')}" if r.error and (r.error or {}).get("code") else ""
    return (
        f"{r.id} {r.definition['workflow']['slug']}@{r.definition['workflow']['version']} {r.environment.kind} {r.status}"
        f"{'' if seconds is None else f' {seconds}s'}{code}"
    )


def list_runs(request, ws, args):
    qs = _visible_runs(ws, request.user)
    slug, status, env = _text(args, "workflow"), _text(args, "status"), _text(args, "environment")
    by = _text(args, "requested_by")
    if slug:
        qs = qs.filter(workflow_version__workflow__slug=slug)
    if status in RUN_STATUS:
        qs = qs.filter(status=status)
    if env in ("dev", "test", "prod"):
        qs = qs.filter(environment__kind=env)
    if by:
        qs = qs.filter(requested_by__username__iexact=by)
    if (since := _since(args)) is not None:
        qs = qs.filter(created_at__gte=since)
    total = qs.count()
    start, limit = _cursor(args), _limit(args)
    runs = list(qs.order_by("-created_at")[start : start + limit])
    head = {"total": total, "count": len(runs), "next_cursor": str(start + limit) if start + limit < total else None}
    if args.get("compact") is True:
        return _ok(
            {
                **head,
                "format": "id workflow@version env statut [durée] [code d'erreur]",
                "results": [_compact_row(r) for r in runs],
            }
        )
    return _ok({**head, "results": [_run_row(r) for r in runs]})


def _seconds(start, end) -> float | None:
    return round((end - start).total_seconds(), 1) if start and end else None


def _without_items(step_type: str, output):
    """Une boucle rappelle sa liste `items` complète à chaque lecture : on n'en garde que le nombre."""
    if step_type == "foreach" and isinstance(output, dict) and isinstance(output.get("items"), list):
        return {**{k: v for k, v in output.items() if k != "items"}, "items_count": len(output["items"])}
    return output


MAX_ITERATIONS_SHOWN = 200


def _iterations(step: StepRun) -> list[dict]:
    """Les exécutions filles d'une boucle (une par élément ou par répétition) : de quoi trouver l'itération lente ou en échec,
    puis l'ouvrir avec get_run(run_id)."""
    rows = []
    kids = step.child_runs.order_by("child_index", "created_at")[:MAX_ITERATIONS_SHOWN]
    for ch in kids:
        rows.append(
            {
                "index": ch.child_index,
                "run_id": str(ch.id),
                "status": ch.status,
                "started_at": ch.created_at.isoformat(),
                "finished_at": ch.finished_at.isoformat() if ch.finished_at else None,
                "duration_seconds": _seconds(ch.created_at, ch.finished_at),
                **({"error": (ch.error or {}).get("message")} if ch.error else {}),
            }
        )
    return rows


def _step_row(s: StepRun, names: dict, detail: bool, limit: int | None = None) -> dict:
    out, cut, cut_fields = _clip_fields(
        _without_items(s.node_type, s.output), limit or (STEP_FULL if detail else STEP_OUTPUT)
    )
    row = {
        "step": s.node_id,
        "name": names.get(s.node_id, s.node_id),
        "type": s.node_type,
        "status": s.status,
        "attempt": s.attempt,
        "started_at": s.started_at.isoformat() if s.started_at else None,
        "finished_at": s.finished_at.isoformat() if s.finished_at else None,
        "duration_seconds": _seconds(s.started_at, s.finished_at),
        "output": out,
        "output_truncated": cut,
        **({"truncated_fields": cut_fields} if cut_fields else {}),
        "error": s.error,
        **({"iterations": _iterations(s)} if s.node_type in ("foreach", "while") else {}),
    }
    if hasattr(s, "approval"):  # combien de temps cette étape a attendu (ou attend encore) une décision humaine
        wait = approval_wait(s.approval)
        row["approval_wait"] = {
            "status": wait["status"],
            "seconds": wait["seconds"],
            "decided_by": wait["decided_by"],
        }
    ex = s.executions.order_by("-created_at").first()
    if ex is not None:
        logs = "\n".join(a.logs for a in ex.attempts.order_by("number") if a.logs)
        row["logs_tail"] = logs[-(LOG_FULL if detail else LOG_TAIL) :]
    return row


FIELD_PAGE = 40_000  # caractères d'un champ rendus par appel (`field` + `offset`)


def _field_page(step, field: str, offset) -> dict:
    """Un champ de la sortie d'une étape, en entier, par tranches : pour relire une grande sortie sans tout recevoir."""
    out = step.output if isinstance(step.output, dict) else {}
    if field not in out:
        raise Http404()
    value = out[field]
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, default=str)
    start = offset if isinstance(offset, int) and offset >= 0 else 0
    end = start + FIELD_PAGE
    return {
        "step": step.node_id,
        "field": field,
        "size": len(text),
        "offset": start,
        "text": text[start:end],
        "next_offset": end if end < len(text) else None,
        "hint": "Rappelez avec `offset` = next_offset pour la suite." if end < len(text) else "Champ lu en entier.",
    }


def _run_or_child(ws, user, pk):
    """Une exécution visible, ou l'exécution fille d'une exécution visible (une itération de boucle) : mêmes droits que la racine."""
    visible = _visible_runs(ws, user)
    run = visible.filter(pk=pk).first()
    if run is not None:
        return run
    child = (
        WorkflowRun.objects.filter(workspace=ws, pk=pk, parent_step__isnull=False)
        .select_related("environment", "requested_by", "workflow_version__workflow", "parent_step__run")
        .first()
    )
    root = child
    for _ in range(10):  # profondeur de sous-workflows bornée
        if root is None or root.parent_step_id is None:
            break
        root = root.parent_step.run
    if child is None or root is None or not visible.filter(pk=root.pk).exists():
        return None
    return child


FINISHED = ("succeeded", "failed", "cancelled")
# Date du dernier changement du contrat des outils de conception (noms, paramètres, réponses) : `get_autonomy` la donne, pour qu'un assistant sache si le serveur
# qu'il interroge est à jour (la version de l'image n'est renseignée que si elle a été donnée à la construction). À mettre à jour à chaque changement de contrat.
DESIGN_CONTRACT = "2026-12-02.4"


def _progress(step: StepRun) -> dict:
    """Où en est une étape qui lance d'autres exécutions, lisible sans ouvrir chaque exécution fille : pour une boucle, les itérations faites / au total /
    en échec et celles en cours ; pour un sous-workflow, l'exécution fille et son statut."""
    kids = list(step.child_runs.order_by("child_index", "created_at").values("id", "status", "child_index"))
    if not kids:
        return {}
    if step.node_type in ("foreach", "while"):
        total = (step.output or {}).get("count") if isinstance(step.output, dict) else None
        running = [
            {"index": k["child_index"], "run_id": str(k["id"]), "status": k["status"]}
            for k in kids
            if k["status"] not in FINISHED
        ]
        return {
            "iterations": {
                "done": sum(1 for k in kids if k["status"] == "succeeded"),
                "total": total if isinstance(total, int) else None,
                "failed": sum(1 for k in kids if k["status"] in ("failed", "cancelled")),
                "running": running[:5],
            }
        }
    last = kids[-1]
    return {"child": {"run_id": str(last["id"]), "status": last["status"]}}


def _freshness(run) -> dict:
    """Ce qui permet de juger si l'état lu est à jour : l'âge de la dernière mise à jour connue et la présence de l'orchestrateur et d'un worker (sans
    eux, un état « en cours » ne bouge plus : ce n'est pas l'exécution qui est bloquée, c'est son avancement qui n'est plus calculé)."""
    if run.status in FINISHED:
        return {}
    from runs.health import STALE
    from runs.models import ServiceInstance

    now = timezone.now()
    last_event = run.events.order_by("-seq").values_list("created_at", flat=True).first()
    stamps = [t for t in (last_event, run.created_at) if t]
    age = int((now - max(stamps)).total_seconds())
    fresh = {
        kind: ServiceInstance.objects.filter(kind=kind, last_seen_at__gte=now - STALE).exists()
        for kind in ("orchestrator", "worker")
    }
    out: dict = {
        "last_update_age_seconds": age,
        "orchestrator_alive": fresh["orchestrator"],
        "worker_alive": fresh["worker"],
    }
    if not fresh["orchestrator"]:
        out |= {
            "etat_peut_etre_en_retard": True,
            "why": "Aucun orchestrateur actif : l'avancement n'est plus calculé (voir Administration > Santé).",
        }
    elif not fresh["worker"] and run.steps.filter(status__in=("queued", "retry_wait")).exists():
        out |= {"etat_peut_etre_en_retard": True, "why": "Aucun worker actif : les étapes en file ne démarrent pas."}
    return out


def _as_of() -> str:
    """L'instant de la lecture : un état « en cours » a pu changer depuis (l'écart se juge avec ce repère)."""
    return timezone.now().isoformat(timespec="seconds")


def _run_summary(run, names: dict, limit: int | None = None) -> dict:
    """La lecture par défaut d'une exécution : statut, avancement, durée totale, durée et état de chaque étape, étapes en échec, sorties du
    workflow (coupées). Sans entrées, sans sortie d'étape, sans journaux ni événements : `step`, `events` ou `summary: false` pour aller plus loin."""
    steps = list(run.steps.select_related("approval").order_by("started_at", "id"))
    rows = [
        {
            "step": s.node_id,
            "name": names.get(s.node_id, s.node_id),
            "type": s.node_type,
            "status": s.status,
            "duration_seconds": _seconds(s.started_at, s.finished_at),
            **(_progress(s) if s.node_type in ("foreach", "while", "subworkflow") else {}),
            **(
                {"approval_wait": {"status": s.approval.status, "seconds": approval_wait(s.approval)["seconds"]}}
                if hasattr(s, "approval")
                else {}
            ),
        }
        for s in steps
    ]
    outputs, outputs_cut, outputs_fields = _clip_fields(run.outputs, limit or STEP_OUTPUT)
    done = sum(1 for s in steps if s.status == "succeeded")
    return {
        **_run_row(run),
        "as_of": _as_of(),
        "finished": run.status in ("succeeded", "failed", "cancelled"),
        "duration_seconds": _seconds(run.created_at, run.finished_at),
        "progress": f"{done}/{len(names)} étapes réussies",
        **_freshness(run),
        "current_steps": [s.node_id for s in steps if s.status in ("running", "waiting", "retry_wait", "queued")],
        "steps": rows,
        "failed_steps": [
            {
                "step": s.node_id,
                "code": (s.error or {}).get("code"),
                "error": (s.error or {}).get("message") if s.error else None,
            }
            for s in steps
            if s.status in ("failed", "cancelled")
        ],
        **({"outputs": outputs, "outputs_truncated": outputs_cut} if run.outputs else {}),
        **({"outputs_truncated_fields": outputs_fields} if outputs_fields else {}),
        "hint": "Lecture courte (boucle : `iterations` done/total/failed/running ; sous-workflow : `child`). `step` (+ `field`) : sortie et journaux d'une étape ; `summary: false` : tout (entrées, sorties d'étapes, événements) ; `fields` : seulement des chemins précis.",
    }


def _max_chars(args) -> int | None:
    """`max_chars` : taille maximale de chaque champ de sortie rendu (200 à 40 000) ; absent : les bornes par défaut."""
    raw = args.get("max_chars")
    return max(200, min(FIELD_PAGE, raw)) if isinstance(raw, int) and not isinstance(raw, bool) else None


def _events_wanted(args) -> int:
    raw = args.get("events")
    if raw is False:
        return 0
    return max(0, min(MAX_EVENTS, raw)) if isinstance(raw, int) and not isinstance(raw, bool) else DEFAULT_EVENTS


def get_run(request, ws, args):
    try:
        pk = serializers.UUIDField().run_validation(args.get("run_id"))
    except serializers.ValidationError:
        raise Http404() from None
    run = _run_or_child(ws, request.user, pk)
    if run is None:
        raise Http404()
    names = {n["id"]: n.get("name", n["id"]) for n in run.definition["graph"]["nodes"]}
    limit = _max_chars(args)
    only = args.get("step") if isinstance(args.get("step"), str) else None
    keep = ("run_id", "status", "finished", "as_of")
    if not only:
        if args.get(
            "fields"
        ):  # des chemins précis : n'importe lequel (entrées, sorties, étapes, événements) est lisible, sans rendre le reste
            return _ok(_project(_run_everything(run, names, limit, args), args.get("fields"), keep))
        body = _run_full(run, names, limit, args) if args.get("summary") is False else _run_summary(run, names, limit)
        if args.get("children") in ("failed", "running"):
            body["children"] = _children(run, args["children"])
        return _ok(body)
    steps = run.steps.order_by("started_at", "id").filter(node_id=only)
    if not steps.exists():
        raise Http404()
    if isinstance(args.get("field"), str):
        return _ok(_field_page(steps.first(), args["field"], args.get("offset")))
    # une étape : ni les entrées du run, ni ses sorties, ni ses événements, ni les autres étapes (déjà connus de l'appelant)
    body = {
        **_run_row(run),
        "as_of": _as_of(),
        "finished": run.status in ("succeeded", "failed", "cancelled"),
        "steps": [_step_row(s, names, True, limit) for s in steps],
        "hint": "Une étape : `field` rend un champ de sa sortie en entier, par tranches.",
    }
    return _ok(_project(body, args.get("fields"), ("run_id", "status", "finished", "as_of")))


def _children(run, which: str) -> list[dict]:
    """Les exécutions filles en échec (ou en cours) d'une exécution, avec leur erreur : de quoi trouver la cause sans ouvrir chaque enfant."""
    wanted = ("failed", "cancelled") if which == "failed" else ("running", "queued", "waiting")
    rows = []
    kids = (
        WorkflowRun.objects.filter(parent_step__run=run, status__in=wanted)
        .select_related("parent_step")
        .order_by("child_index", "created_at")
    )
    for ch in kids[:20]:
        rows.append(
            {
                "step": ch.parent_step.node_id if ch.parent_step else None,
                "index": ch.child_index,
                "run_id": str(ch.id),
                "status": ch.status,
                **(
                    {"error": (ch.error or {}).get("message"), "error_code": (ch.error or {}).get("code")}
                    if ch.error
                    else {}
                ),
            }
        )
    return rows


def _run_everything(run, names: dict, limit: int | None, args) -> dict:
    """Tout ce qu'on peut lire d'une exécution (résumé, entrées, sorties, étapes, événements, enfants) : source de `fields` et de `return_fields`."""
    full = _run_full(run, names, limit, {**args, "events": args.get("events", MAX_EVENTS)})
    return {**_run_summary(run, names, limit), **full, "children": _children(run, "failed")}


def _run_full(run, names: dict, limit: int | None, args) -> dict:
    """La lecture complète (`summary: false`) : entrées, sorties, toutes les étapes avec leurs sorties et la fin de leurs journaux, événements."""
    inputs, inputs_cut = _json_clip(run.inputs, limit or STEP_OUTPUT)
    outputs, outputs_cut, outputs_fields = _clip_fields(run.outputs, limit or STEP_OUTPUT)
    wanted = _events_wanted(args)
    return {
        **_run_row(run),
        "as_of": _as_of(),
        "finished": run.status in ("succeeded", "failed", "cancelled"),
        "inputs": inputs,
        "inputs_truncated": inputs_cut,
        "outputs": outputs,
        "outputs_truncated": outputs_cut,
        **({"outputs_truncated_fields": outputs_fields} if outputs_fields else {}),
        "error_detail": run.error,
        "steps": [_step_row(s, names, False, limit) for s in run.steps.order_by("started_at", "id")],
        "events": [
            {"type": e.type, "step": e.node_id, "message": e.message, "at": e.created_at.isoformat()}
            for e in (run.events.order_by("-seq")[:wanted][::-1] if wanted else [])
        ],
        "children": run.steps.filter(child_runs__isnull=False).distinct().count(),
        "hint": "Rappelez get_run (ou wait_run) tant que finished est faux ; `step` donne la sortie complète d'une étape.",
    }


def _wait_state(run) -> dict:
    """L'état court rendu par wait_run : seulement de quoi décider de la suite (le reste se lit avec get_run)."""
    steps = list(run.steps.select_related("approval").order_by("started_at", "id"))
    waiting = any(hasattr(s, "approval") and s.approval.status == "pending" for s in steps)
    return {
        "run_id": str(run.id),
        "status": run.status,
        "finished": run.status in ("succeeded", "failed", "cancelled"),
        "duration_seconds": _seconds(run.created_at, run.finished_at),
        "current_steps": [s.node_id for s in steps if s.status in ("running", "waiting", "retry_wait", "queued")],
        "waiting_approval": waiting,
        **(
            {"error": (run.error or {}).get("message"), "error_code": (run.error or {}).get("code")}
            if run.error
            else {}
        ),
        "as_of": _as_of(),
        **_freshness(run),
    }


def _reached(state: dict, until: list) -> list:
    hit = []
    if "finished" in until and state["finished"]:
        hit.append("finished")
    if "failed" in until and state["status"] in ("failed", "failing"):
        hit.append("failed")
    if "waiting_approval" in until and state["waiting_approval"]:
        hit.append("waiting_approval")
    return hit


_waiting: dict = {}  # utilisateur -> nombre d'attentes en cours dans ce processus (chaque attente tient un fil du serveur)
_waiting_lock = threading.Lock()
MAX_WAITS_PER_USER = 4


def _wait_limits(request, args) -> tuple[int, int, bool]:
    """(délai effectif, plafond, flux). En flux (le client accepte `text/event-stream`), l'attente va jusqu'à 600 s : un signe de vie toutes les 10 s
    garde la connexion ouverte à travers la passerelle et le client. Sans flux, une réponse unique ne doit pas rester muette plus de 50 s (délai de lecture
    de la passerelle : 60 s) : le plafond est alors de 50 s et la réponse conseille de rappeler (`next_wait`)."""
    streaming = bool(getattr(request, "_mcp_streaming", False))
    cap = getattr(settings, "ORCH_MCP_WAIT_RUN_MAX", WAIT_MAX_STREAM)
    if not streaming:
        cap = min(cap, WAIT_MAX)
    asked = args.get("timeout")
    timeout = (
        max(1, min(cap, asked))
        if isinstance(asked, int) and not isinstance(asked, bool)
        else min(WAIT_DEFAULT_STREAM if streaming else WAIT_DEFAULT, cap)
    )
    return timeout, cap, streaming


def _requested_fields(run, args) -> dict:
    """Les chemins demandés avec `return_fields`, lus dans la même réponse qu'une attente (ex. `outputs.statut`), pour éviter un get_run ensuite."""
    wanted = args.get("return_fields")
    if not (isinstance(wanted, list) and wanted):
        return {}
    names = {n["id"]: n.get("name", n["id"]) for n in run.definition["graph"]["nodes"]}
    got = _project(_run_everything(run, names, None, {}), wanted)
    return {
        "fields": got.get("fields", {}),
        **({"missing_fields": got["missing_fields"]} if got.get("missing_fields") else {}),
    }


def wait_run(request, ws, args):
    """Attend qu'une exécution se termine, échoue ou attende une approbation, puis rend un état court. Générateur : il rend un point d'avancement
    par seconde (le flux SSE s'en sert pour garder la connexion en vie), et RETOURNE la réponse. Un seul appel remplace une série de get_run :
    rien d'autre n'est relu, donc rien d'autre ne s'ajoute au contexte de l'assistant."""
    try:
        pk = serializers.UUIDField().run_validation(args.get("run_id"))
    except serializers.ValidationError:
        raise Http404() from None
    run = _run_or_child(ws, request.user, pk)
    if run is None:
        raise Http404()
    raw = args.get("until")
    until = [u for u in raw if u in UNTIL] if isinstance(raw, list) else []
    until = until or ["finished"]
    timeout, cap, streaming = _wait_limits(request, args)
    key = request.user.pk
    with _waiting_lock:
        if _waiting.get(key, 0) >= MAX_WAITS_PER_USER:
            raise serializers.ValidationError(
                {"wait_run": f"{MAX_WAITS_PER_USER} attentes simultanées au plus : attendez la fin de l'une d'elles."}
            )
        _waiting[key] = _waiting.get(key, 0) + 1
    started = time.monotonic()
    try:
        while True:
            run = WorkflowRun.objects.select_related("environment", "requested_by", "workflow_version__workflow").get(
                pk=run.pk
            )
            state = _wait_state(run)
            hit = _reached(state, until)
            elapsed = time.monotonic() - started
            if hit or elapsed >= timeout:
                break
            yield {"elapsed": round(elapsed), "total": timeout}
            time.sleep(POLL_SECONDS)
    finally:
        with _waiting_lock:
            _waiting[key] = max(0, _waiting.get(key, 1) - 1)
    state |= {"reached": hit, "timed_out": not hit, "waited_seconds": round(time.monotonic() - started)}
    asked = args.get("timeout")
    if isinstance(asked, int) and not isinstance(asked, bool) and asked > cap:
        state["capped_to"] = cap
        if not streaming:
            state["why"] = (
                f"Réponse unique : plafonnée à {cap} s ; avec un client qui accepte text/event-stream, jusqu'à {WAIT_MAX_STREAM} s."
            )
    state |= _requested_fields(run, args)
    if hit:
        state["next"] = "Condition atteinte : lisez le détail avec get_run (step, fields) seulement si nécessaire."
    else:
        state["next_wait"] = cap if streaming else WAIT_MAX
        state["next"] = (
            "Délai écoulé, l'exécution continue : rappelez wait_run (timeout=next_wait) ; ne relisez pas get_run entre deux attentes."
        )
    return _ok(state)


def _request_row(r: RunRequest) -> dict:
    return {
        "request_id": str(r.id),
        "workflow": r.workflow_version.workflow.slug,
        "version": r.workflow_version.version,
        "environment": r.environment.kind,
        "status": r.status,
        "reason": r.reason,
        "created_at": r.created_at.isoformat(),
        "expires_at": r.expires_at.isoformat(),
        "decided_by": getattr(r.decided_by, "username", None),
        "comment": r.comment,
        "run_id": str(r.run_id) if r.run_id else None,
    }


def _request_ack(r: RunRequest) -> dict:
    """L'accusé de réception d'une demande : de quoi la suivre, rien de plus (le détail se relit avec get_run_request)."""
    return {
        "request_id": str(r.id),
        "status": r.status,
        "version": r.workflow_version.version,
        "environment": r.environment.kind,
        "expires_at": r.expires_at.isoformat(timespec="seconds"),
        **({"run_id": str(r.run_id)} if r.run_id else {}),
    }


def _requests(ws, user):
    qs = RunRequest.objects.filter(workspace=ws, requested_by=user).select_related(
        "workflow_version__workflow", "environment", "decided_by"
    )
    return access.only_token_environments(access.visible(qs, user, ws, "workflow_version__workflow__folder"), user)


def list_run_requests(request, ws, args):
    run_requests.expire_stale(ws)
    rows = [_request_row(r) for r in _requests(ws, request.user)[: _limit(args)]]
    return _ok({"count": len(rows), "results": rows})


def get_run_request(request, ws, args):
    run_requests.expire_stale(ws)
    try:
        pk = serializers.UUIDField().run_validation(args.get("request_id"))
    except serializers.ValidationError:
        raise Http404() from None
    r = _requests(ws, request.user).filter(pk=pk).first()
    if r is None:
        raise Http404()
    row = _request_row(r)
    if r.status == RunRequest.Status.LAUNCHED:
        row["next"] = "Lancée : suivez-la avec get_run(run_id)."
    elif r.status == RunRequest.Status.PENDING:
        row["next"] = "En attente de la confirmation d'une personne dans l'application ; ne relancez pas la demande."
    return _ok(row)


def request_run(request, ws, args):
    """Dépose une demande de lancement : une personne la confirme, sauf si l'espace a activé la validation automatique (dev et recette)."""
    wf = access.visible(Workflow.objects.filter(workspace=ws, slug=str(args.get("slug", ""))), request.user, ws).first()
    if wf is None:
        raise Http404()
    allowed = access.token_environments(request.user)
    if (
        allowed and str(args.get("environment", "")) not in allowed
    ):  # le jeton ne vaut que pour ses environnements (audit Z2-F14)
        raise serializers.ValidationError({"environment": "Ce jeton n'est pas autorisé pour cet environnement."})
    req = run_requests.create(
        workspace=ws,
        user=request.user,
        workflow=wf,
        version_name=args.get("version") or None,
        environment=str(args.get("environment", "")),
        inputs=args.get("inputs") or {},
        reason=args.get("reason", ""),
        client=str(request.META.get("HTTP_USER_AGENT", ""))[:120],
    )
    record(
        "run_request.create",
        actor=request.user,
        workspace=ws,
        target=req,
        workflow=wf.slug,
        environment=req.environment.kind,
        external_assistant=True,
    )
    req, waiting = run_requests.auto_launch(
        ws, req
    )  # vide si l'espace a activé la validation automatique et que la demande est partie
    ack = _request_ack(req)
    if not waiting:
        return _ok(ack | {"automatic": True, "next": "Lancé : wait_run(run_id)."})
    return _ok(ack | {"automatic": False, "next": "Une personne doit confirmer : get_run_request(request_id)."})


FORBIDDEN_ALWAYS = [
    "la production (lancements et promotions)",
    "les décisions humaines d'approbation",
    "les suppressions",
    "les connexions, les secrets, les utilisateurs et les jetons",
]


def _exposed_tools(specs: list) -> dict:
    """Les outils que le serveur offre MAINTENANT à ce jeton. Ce serveur ne peut pas prévenir un client dont la liste est ancienne :
    à l'assistant de comparer (nombre, empreinte, noms) avec la liste qu'il a reçue au démarrage."""
    import hashlib

    names = sorted(spec["name"] for spec in specs)
    return {
        "nombre": len(names),
        "empreinte": hashlib.sha256("\n".join(names).encode()).hexdigest()[:12],
        "noms": names,
        "a_verifier": "Si un de ces noms manque dans votre liste d'outils, votre client a gardé une liste ancienne (elle n'est relue "
        "qu'à la connexion) : dites à la personne de reconnecter le connecteur (/mcp, puis Reconnect).",
    }


def get_autonomy(request, ws, args, tool_specs=None):
    """Ce que l'assistant a le droit de faire dans cet espace, lu MAINTENANT (un administrateur peut le changer en cours de session).

    `tool_specs` rend la liste des outils offerts à ce jeton : elle est fournie par `mcp_design` (qui importe ce module), pour ne pas créer de cycle."""
    from tenancy.models import Workspace

    from . import mcp_design_unrestricted as unrestricted

    fresh = Workspace.objects.select_related("assistant_auto_run_by").get(pk=ws.pk)
    state = run_requests.auto_setting(fresh)
    total = bool(state["unrestricted"])
    auto = bool(state["enabled"])
    level = "debridage_total" if total else "validation_automatique" if auto else "controle"
    can = [
        "concevoir : brouillons et propositions (workflows, formulaires, contrôles, actions, skills IA)",
        "essais à blanc et tests de code",
    ]
    if auto:
        can.append(
            "lancer un workflow en dev ou recette : la demande part tout de suite, sans confirmation (request_run)"
        )
    else:
        can.append("DEMANDER un lancement en dev ou recette (request_run) : une personne doit le confirmer")
    if total:
        can += [
            "publier workflows, formulaires, contrôles et versions d'action ; activer vos actions et skills proposés (outils publish_*, activate_*, new_action_version)",
            "vos étapes marquées « à relire » sont considérées relues à la publication",
        ]
    return _ok(
        {
            "serveur": {
                "contrat": DESIGN_CONTRACT,
                "version": settings.ORCH_VERSION,
                "revision": settings.ORCH_REVISION,
            },
            "espace": {"slug": fresh.slug, "nom": fresh.name},
            **({"outils_exposes": _exposed_tools(tool_specs())} if tool_specs else {}),
            "jeton_au_nom_de": getattr(request.user, "username", None),
            "niveau": level,
            "validation_automatique": auto,
            "debridage_total": total,
            "active_par": state["enabled_by"],
            "active_le": state["enabled_at"].isoformat() if state["enabled_at"] else None,
            "environnements_ou_vous_lancez": list(run_requests.ASSISTANT_ENVIRONMENTS),
            "vous_pouvez": can,
            "reste_interdit": FORBIDDEN_ALWAYS + ([] if total else ["publier et activer (une personne le fait)"]),
            "outils_de_debridage": sorted(unrestricted.NAMES) if total else [],
            "note": {
                "controle": "Mode contrôlé : une personne confirme chaque lancement, publie et active.",
                "validation_automatique": "Vos demandes de lancement (dev, recette) partent sans confirmation ; une personne publie et active encore.",
                "debridage_total": "Vous menez seul conception, publication, activation et essais en dev et recette ; une personne relit ce qui part en production.",
            }[level],
        }
    )


def read_tools() -> dict:
    ids = {"run_id": {"type": "string", "description": "Identifiant d'une exécution (list_runs)."}}
    return {
        "get_autonomy": (
            _spec(
                "get_autonomy",
                "Savoir ce que vous avez le droit de faire ici",
                "Niveau d'autonomie accordé à l'assistant dans cet espace : contrôle (une personne confirme les lancements, publie et active), validation automatique "
                "(vos demandes de lancement en dev ou recette partent sans confirmation) ou débridage total (vous publiez et activez aussi). Lu à chaque appel : "
                "appelez-le en début de session et avant de décider de demander une confirmation, de publier ou d'activer.",
            ),
            get_autonomy,
        ),
        "list_runs": (
            _spec(
                "list_runs",
                "Lister les exécutions",
                "Exécutions récentes (les plus récentes d'abord), tous environnements, avec leur état et leur erreur. Filtres : workflow (slug), status "
                f"({', '.join(RUN_STATUS)}), environment (dev, test, prod), requested_by (identifiant), since (date et heure ISO 8601). "
                "`compact: true` : une ligne par exécution (« id workflow@version env statut durée code ») : à préférer pour choisir une exécution.",
                {
                    "workflow": SLUG,
                    "status": {"type": "string", "enum": RUN_STATUS},
                    "environment": {"type": "string", "enum": ["dev", "test", "prod"]},
                    "requested_by": {
                        "type": "string",
                        "description": "Identifiant de la personne (ou du compte) qui a lancé.",
                    },
                    "since": {
                        "type": "string",
                        "description": "Seulement les exécutions créées depuis cette date et heure (ISO 8601).",
                    },
                    "compact": {"type": "boolean", "description": "true : une ligne de texte par exécution."},
                    "cursor": {
                        "type": "string",
                        "description": "`next_cursor` d'une réponse précédente : la page suivante.",
                    },
                }
                | LIMIT,
            ),
            list_runs,
        ),
        "get_run": (
            _spec(
                "get_run",
                "Suivre une exécution",
                "Lecture COURTE par défaut : statut, avancement, étapes en cours, durée de chaque étape, étapes en échec avec leur erreur, sorties du workflow (coupées) et `as_of` (l'instant de la lecture). "
                "Une boucle porte `iterations: {done, total, failed, running:[{index, run_id}]}` et un sous-workflow `child: {run_id, status}` : l'avancement se lit ici, sans ouvrir chaque exécution fille. "
                "Un run non terminé porte `last_update_age_seconds`, `orchestrator_alive`, `worker_alive` et, si rien ne peut le faire avancer, `etat_peut_etre_en_retard: true` (l'état affiché a pu changer). "
                "Pour attendre la fin d'une exécution, utilisez wait_run, pas get_run en boucle. `step` (identifiant d'étape) renvoie la sortie et les journaux de cette seule étape ; "
                "`step` + `field` en rend un champ en entier par tranches ; `summary: false` rend tout (entrées, sorties de toutes les étapes, événements) ; "
                "`fields` ne garde que des chemins précis (ex. `outputs.statut`).",
                ids
                | {
                    "step": {
                        "type": "string",
                        "description": "Identifiant d'une étape : sa sortie et ses journaux seulement.",
                    },
                    "fields": {
                        **FIELDS,
                        "description": "Ne rendre que ces chemins, n'importe lequel (`inputs`, `outputs.statut`, `steps.0.status`…) : réponse courte, sans `summary: false`.",
                    },
                    "children": {
                        "type": "string",
                        "enum": ["failed", "running"],
                        "description": "Ajouter les exécutions filles en échec (ou en cours) avec leur erreur, sans ouvrir chaque enfant.",
                    },
                    "max_chars": {
                        "type": "integer",
                        "minimum": 200,
                        "maximum": 40000,
                        "description": "Taille maximale de chaque champ de sortie rendu (les champs coupés sont signalés et se relisent par `step` + `field`).",
                    },
                    "events": {
                        "type": ["integer", "boolean"],
                        "description": "Avec `summary: false` : nombre d'événements récents (10 par défaut, 40 au plus) ; false : aucun.",
                    },
                    "field": {
                        "type": "string",
                        "description": "Avec `step` : nom d'un champ de sa sortie, rendu en entier par tranches de 40 000 caractères.",
                    },
                    "offset": {"type": "integer", "minimum": 0, "description": "Avec `field` : début de la tranche."},
                    "summary": {
                        "type": "boolean",
                        "description": "Défaut true (lecture courte). false : la lecture complète (entrées, sorties de toutes les étapes avec la fin de leurs journaux, événements).",
                    },
                },
                ["run_id"],
            ),
            get_run,
        ),
        "wait_run": (
            _spec(
                "wait_run",
                "Attendre une exécution",
                "Attend que l'exécution se termine (`finished`), échoue (`failed`) ou attende une approbation (`waiting_approval`), puis rend un état court (statut, étapes en cours, durée, erreur). "
                "UN appel remplace une série de get_run. `timeout` : 120 s par défaut, jusqu'à 600 s si votre client accepte les flux SSE (la connexion reste ouverte, avec un signe de vie toutes les 10 s) ; "
                "sans flux, 50 s au plus (la réponse le dit : `capped_to`). Si `timed_out` est vrai, l'exécution continue : rappelez wait_run avec `next_wait`, sans relire get_run.",
                ids
                | {
                    "timeout": {
                        "type": "integer",
                        "minimum": 1,
                        "maximum": WAIT_MAX_STREAM,
                        "description": "Secondes d'attente au plus (défaut 120).",
                    },
                    "until": {
                        "type": "array",
                        "items": {"type": "string", "enum": list(UNTIL)},
                        "description": "Conditions qui mettent fin à l'attente (défaut : finished).",
                    },
                    "return_fields": {
                        "type": "array",
                        "items": {"type": "string"},
                        "maxItems": 20,
                        "description": "Chemins à rendre dans la même réponse (ex. `outputs.statut`) : évite un get_run ensuite.",
                    },
                },
                ["run_id"],
            ),
            wait_run,
        ),
        "list_run_requests": (
            _spec(
                "list_run_requests",
                "Lister mes demandes de lancement",
                "Les demandes de lancement déposées avec ce jeton : en attente, lancées, refusées ou expirées.",
                LIMIT,
            ),
            list_run_requests,
        ),
        "get_run_request": (
            _spec(
                "get_run_request",
                "Lire une demande de lancement",
                "État d'une demande déposée par request_run ; une fois confirmée, donne le run_id à suivre avec get_run.",
                {"request_id": {"type": "string"}},
                ["request_id"],
            ),
            get_run_request,
        ),
    }


def write_tools() -> dict:
    spec = _spec(
        "request_run",
        "Demander le lancement d'un workflow (confirmation humaine, sauf validation automatique)",
        "Lance, ou DEMANDE de lancer, la dernière version publiée d'un workflow en développement (dev) ou en recette (test) ; la production est refusée. "
        "Cela dépend du niveau d'autonomie de l'espace (voir get_autonomy) : avec la validation automatique, le lancement part tout de suite (la réponse indique `automatic: true` et un run_id à suivre) ; "
        "en mode contrôlé, vous ne lancez pas vous-même : une personne connectée examine la demande (workflow, version, environnement, entrées, votre motif) et la confirme ou la refuse dans l'application, "
        "sinon elle expire. Donnez des entrées réalistes et un motif clair. Une seule demande par besoin : ne la répétez pas. "
        "Réponse COURTE (accusé) : `{request_id, status, version, environment, expires_at, automatic, next, run_id?}` ; le détail se lit avec get_run_request. "
        "Une fois lancée (`run_id`), attendez avec wait_run, pas avec get_run en boucle.",
        {
            "slug": SLUG,
            "environment": {"type": "string", "enum": list(run_requests.ASSISTANT_ENVIRONMENTS)},
            "inputs": {
                "type": "object",
                "description": "Entrées du workflow (codes du formulaire / schéma d'entrées).",
            },
            "version": {"type": "string", "description": "Version publiée précise (défaut : la dernière)."},
            "reason": {
                "type": "string",
                "maxLength": 300,
                "description": "Pourquoi ce lancement, en une phrase : montré à la personne.",
            },
        },
        ["slug", "environment", "reason"],
    )
    spec["annotations"] = {
        "readOnlyHint": False,
        "destructiveHint": False,
        "idempotentHint": False,
        "openWorldHint": False,
    }
    return {"request_run": (spec, request_run)}
