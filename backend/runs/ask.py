"""The « Formulaire » step: a question put to the person who launched the run, in the run page, between technical steps.

How it works: the step creates a `FormInteraction` (the form, frozen at publication, with what is prefilled from earlier steps) and waits. The
person answers in the run page; the answers are checked on the server against the form (required fields, hidden fields dropped, types, lengths:
`triggers.formengine.validate_submission`), the step finishes and the workflow goes on with `steps.<id>.output.answers`. Only the person who
launched the run answers (nobody else, administrators included), and only while the run is running.

Going back: the person may return to the previous question. The steps from that question on (the question itself, the technical steps that used its
answers, the questions after it) are removed from the run, the interactions they produced are marked `superseded` (kept, readable) and the question is
asked again, prefilled with the last answers: the workflow recomputes everything after it. Effects that technical steps already had are NOT undone:
steps placed after a question should be reads or checks that can be repeated. Resuming needs nothing: the run is durable, the question stays pending
until it is answered, whenever the person comes back."""

from collections import deque

from django.db import transaction
from django.db.models import Max
from django.utils import timezone

from audit.models import record
from triggers import formengine
from workflows.expressions import resolve

from .models import FormInteraction, RunEvent, StepRun, WorkflowRun

I = FormInteraction.Status  # noqa: E741 - short alias used throughout this module
MAX_PREFILL_KEYS = 100


class AskError(Exception):
    """`code` is stable; `message` is shown to the person. `status` is the HTTP status the API answers."""

    def __init__(self, code: str, message: str, status: int = 409):
        super().__init__(message)
        self.code, self.message, self.status = code, message, status


# ----------------------------------------------------------------------------------------------- the step
def start(run: WorkflowRun, node: dict, sr: StepRun, ctx: dict) -> FormInteraction:
    """Puts the question: the title, the introduction and the prefill are computed now, from what earlier steps produced. When the person already
    answered this step (and went back), the last answers prefill the form, ahead of what is computed."""
    definition = node.get("form")
    if not isinstance(definition, dict) or "sections" not in definition:
        raise AskError(
            "ASK_FORM", "Le formulaire de l'étape est absent ou illisible : choisissez un formulaire publié."
        )
    computed = resolve(node.get("prefill") or {}, ctx)
    computed = computed if isinstance(computed, dict) else {}
    last = run.interactions.filter(node_id=node["id"]).filter(answers__isnull=False).order_by("-turn").first()
    prefill = {**computed, **((last.answers or {}) if last else {})}
    for field in formengine.iter_fields(
        definition
    ):  # a chart receives rows, bounded and flat, whatever the workflow computed
        if field.get("type") == "chart" and field.get("key") in prefill:
            prefill[field["key"]] = formengine.clean_chart_rows(prefill[field["key"]])
    turn = (run.interactions.aggregate(m=Max("turn"))["m"] or 0) + 1
    return FormInteraction.objects.create(
        run=run,
        step_run=sr,
        node_id=node["id"],
        turn=turn,
        title=str(resolve(node.get("title", ""), ctx))[:200],
        intro=str(resolve(node.get("intro", ""), ctx))[:20000],
        definition=definition,
        prefill=dict(list(prefill.items())[:MAX_PREFILL_KEYS]),
    )


def outcome(sr: StepRun) -> dict | None:
    """The step's output once answered, None while the question is pending."""
    it = FormInteraction.objects.filter(step_run=sr, status=I.ANSWERED).first()
    if it is None:
        return None
    return {
        "answers": it.answers or {},
        "answered_by": it.answered_by.username if it.answered_by else "",
        "answered_at": it.answered_at.isoformat() if it.answered_at else "",
        "turn": it.turn,
    }


# ------------------------------------------------------------------------------------------- the person
def _locked(run_id, user) -> WorkflowRun:
    run = WorkflowRun.objects.select_for_update().filter(pk=run_id).first()
    if run is None or run.requested_by_id is None or run.requested_by_id != getattr(user, "pk", None):
        raise AskError("ASK_NOT_FOUND", "Introuvable.", 404)  # someone else's run answers like a missing one
    if run.status != WorkflowRun.Status.RUNNING:
        raise AskError("ASK_CLOSED", "Cette exécution n'attend plus de réponse.")
    return run


def pending(run: WorkflowRun) -> FormInteraction | None:
    return run.interactions.filter(status=I.PENDING).order_by("-turn").first()


def _node(run: WorkflowRun, node_id: str) -> dict:
    return next((n for n in run.definition["graph"]["nodes"] if n["id"] == node_id), {})


def view(run: WorkflowRun) -> dict:
    """What the page needs: the pending question (form, prefill), whether going back is possible, and the answers given so far."""
    it = pending(run)
    done = list(run.interactions.filter(status=I.ANSWERED).order_by("turn"))
    can_back = bool(it and done and _node(run, it.node_id).get("allow_back") is not False)
    return {
        "pending": None
        if it is None
        else {
            "turn": it.turn,
            "node": it.node_id,
            "title": it.title,
            "intro": it.intro,
            "definition": it.definition,
            "prefill": it.prefill,
        },
        "can_back": can_back,
        "history": [{"turn": d.turn, "node": d.node_id, "title": d.title, "answers": d.answers} for d in done],
    }


@transaction.atomic
def answer(run_id, user, turn, values) -> FormInteraction:
    run = _locked(run_id, user)
    it = pending(run)
    if it is None or it.turn != turn:
        raise AskError("ASK_STALE", "Cette question n'est plus d'actualité : rechargez la page.")
    if not isinstance(values, dict):
        raise AskError("ASK_ANSWERS", "Les réponses forment un objet.", 400)
    clean, problems = formengine.validate_submission(it.definition, values)
    if problems:
        raise AskError("ASK_INVALID", "; ".join(f"{k} : {v}" for k, v in list(problems.items())[:5]), 422)
    it.answers, it.status, it.answered_by, it.answered_at = clean, I.ANSWERED, user, timezone.now()
    it.save(update_fields=["answers", "status", "answered_by", "answered_at"])
    record(
        "ask.answered",
        actor=user,
        workspace=run.workspace,
        target=run,
        step=it.node_id,
        turn=it.turn,
        fields=sorted(clean),
    )
    _wake(run)
    return it


# --------------------------------------------------------------------------------------------- going back
def downstream(run: WorkflowRun, node_id: str) -> set[str]:
    """The node and every node that can be reached from it."""
    out_edges: dict[str, list[str]] = {}
    for e in run.definition["graph"].get("edges", []):
        out_edges.setdefault(e["from"], []).append(e["to"])
    seen, queue = {node_id}, deque([node_id])
    while queue:
        for nxt in out_edges.get(queue.popleft(), []):
            if nxt not in seen:
                seen.add(nxt)
                queue.append(nxt)
    return seen


@transaction.atomic
def back(run_id, user) -> dict:
    run = _locked(run_id, user)
    it = pending(run)
    done = run.interactions.filter(status=I.ANSWERED).order_by("-turn").first()
    if it is None or done is None:
        raise AskError("ASK_NO_BACK", "Il n'y a pas de question précédente.")
    if _node(run, it.node_id).get("allow_back") is False:
        raise AskError("ASK_NO_BACK", "Le retour en arrière n'est pas permis à cette étape.")
    undone = downstream(run, done.node_id)
    steps = run.steps.filter(node_id__in=undone)
    if steps.exclude(status__in=StepRun.TERMINAL).exclude(pk=it.step_run_id or 0).exists():
        raise AskError(
            "ASK_BUSY", "Une étape est encore en cours : patientez quelques secondes avant de revenir en arrière."
        )
    run.interactions.filter(node_id__in=undone, status__in=[I.PENDING, I.ANSWERED]).update(status=I.SUPERSEDED)
    steps.delete()
    record("ask.back", actor=user, workspace=run.workspace, target=run, to=done.node_id, turn=done.turn)
    _event(run, f"Retour à la question « {done.title or done.node_id} ».", done.node_id)
    _wake(run)
    return view(run)


def _event(run: WorkflowRun, message: str, node_id: str) -> None:
    """Journal de l'exécution. Écrit ici plutôt que par `engine` : le moteur importe ce module, l'inverse ferait un cycle d'imports."""
    last = run.events.order_by("-seq").values_list("seq", flat=True).first() or 0
    RunEvent.objects.create(run=run, seq=last + 1, type="ask_back", node_id=node_id, message=message[:300])


def _wake(run: WorkflowRun) -> None:
    """L'orchestrateur doit repasser sur cette exécution au prochain tour (même effet que `engine.wake`)."""
    WorkflowRun.objects.filter(pk=run.pk).update(next_check_at=timezone.now())
