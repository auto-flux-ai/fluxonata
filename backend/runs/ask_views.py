"""API of the « Formulaire » step (see `runs.ask`): read the pending question, answer it, go back. Only the person who launched the run."""

from django.http import Http404
from rest_framework.response import Response
from rest_framework.views import APIView

from tenancy.models import Membership, Workspace
from tenancy.permissions import CATALOG, RUN, effective_permissions

from . import ask
from .models import WorkflowRun


def _run(request, workspace, pk) -> WorkflowRun:
    """The run, only for the person who launched it, and only while they still belong to the workspace with a right to launch (run or catalog)."""
    ws = Workspace.objects.filter(slug=workspace, archived_at__isnull=True).first()
    member = Membership.objects.filter(user=request.user, workspace=ws).first() if ws else None
    if member is None or not ({RUN, CATALOG} & effective_permissions(request.user, member)):
        raise Http404()
    run = WorkflowRun.objects.filter(workspace=ws, pk=pk, requested_by=request.user).first()
    if run is None:
        raise Http404()
    return run


def _error(exc: ask.AskError) -> Response:
    return Response({"code": exc.code, "detail": exc.message}, status=exc.status)


class AskView(APIView):
    """GET: the pending question (form, prefill), whether going back is possible, the answers so far. POST {turn, answers}: answer it."""

    def get(self, request, workspace, pk):
        return Response(ask.view(_run(request, workspace, pk)))

    def post(self, request, workspace, pk):
        run = _run(request, workspace, pk)
        turn = request.data.get("turn")
        if isinstance(turn, bool) or not isinstance(turn, int):
            return Response({"code": "ASK_ANSWERS", "detail": "Indiquez le numéro de la question (turn)."}, status=400)
        try:
            ask.answer(run.pk, request.user, turn, request.data.get("answers"))
        except ask.AskError as exc:
            return _error(exc)
        run.refresh_from_db()
        return Response(ask.view(run), status=201)


class AskBackView(APIView):
    """POST: return to the previous question (the steps from it on are undone, the question is asked again prefilled with the last answers)."""

    def post(self, request, workspace, pk):
        run = _run(request, workspace, pk)
        try:
            return Response(ask.back(run.pk, request.user))
        except ask.AskError as exc:
            return _error(exc)
