"""Management of polling triggers (people who may publish)."""

from django.http import Http404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from audit.models import record
from runs import http_node
from tenancy.models import Environment
from tenancy.permissions import PUBLISH, VIEW, get_workspace
from workflows import access
from workflows.expressions import resolve
from workflows.models import Workflow

from . import itemfilter
from .models import PollTrigger


class PollSerializer(serializers.ModelSerializer):
    workflow = serializers.SlugRelatedField(slug_field="slug", queryset=Workflow.objects.none())
    environment = serializers.CharField(source="environment.kind", read_only=True)

    class Meta:
        model = PollTrigger
        fields = [
            "id",
            "name",
            "workflow",
            "environment",
            "source",
            "request",
            "interval_seconds",
            "items_path",
            "id_path",
            "mode",
            "fire_existing",
            "item_filter",
            "max_runs_per_hour",
            "fired_total",
            "filtered_total",
            "last_preview",
            "enabled",
            "last_poll_at",
            "last_ok",
            "last_note",
            "next_poll_at",
            "created_at",
        ]
        read_only_fields = [
            "id",
            "last_poll_at",
            "last_ok",
            "last_note",
            "next_poll_at",
            "created_at",
            "fired_total",
            "filtered_total",
            "last_preview",
        ]
        extra_kwargs = {"request": {"required": False}, "id_path": {"required": False}}

    def validate_interval_seconds(self, v):
        if not 60 <= v <= 86400:
            raise serializers.ValidationError("Entre 60 secondes et 24 heures.")
        return v

    def validate_source(self, v):
        if v not in ("http", "imap", "sftp", "feed"):
            raise serializers.ValidationError("Source : http, imap, sftp ou feed (flux RSS / Atom).")
        return v

    def validate_item_filter(self, v):
        if problems := itemfilter.validate(v):
            raise serializers.ValidationError([f"{p['path'] or 'filtre'} : {p['message']}" for p in problems[:8]])
        return v or {}

    def validate_max_runs_per_hour(self, v):
        if not 1 <= v <= 1000:
            raise serializers.ValidationError("Entre 1 et 1000 exécutions par heure.")
        return v

    def validate(self, data):
        source = data.get("source", getattr(self.instance, "source", "http"))
        req = data.get("request", getattr(self.instance, "request", None))
        if source == "feed":
            url = str((req or {}).get("url") or "") if isinstance(req, dict) else ""
            if not url.lower().startswith(("https://", "http://")) or len(url) > 1000:
                raise serializers.ValidationError({"request": "Indiquez l'adresse du flux (https://… ou http://…)."})
            data["request"] = {"url": url.strip()}
            data["id_path"], data["items_path"] = (
                "id",
                "",
            )  # les éléments d'un flux ont tous un identifiant stable (`id`)
        elif not isinstance(req, dict) or not req.get("connection"):
            raise serializers.ValidationError(
                {"request": "Décrivez la requête (connexion, et opération ou méthode + chemin)."}
            )
        return data


def _check(ws, env, workflow, data):
    """The request must be well-formed and the workflow able to receive `item` / `items`."""
    if data.get("source") == "feed":
        pass  # une adresse : la vérification réseau (aucune adresse interne) se fait à chaque relevé, par le worker
    elif data.get("source") == "imap":
        from vault.models import Connection

        if not Connection.objects.filter(workspace=ws, name=data["request"].get("connection"), kind="imap").exists():
            raise serializers.ValidationError({"request": "Connexion e-mail (type « Boîte e-mail IMAP ») introuvable."})
    elif data.get("source") == "sftp":
        from vault.models import Connection

        if not Connection.objects.filter(workspace=ws, name=data["request"].get("connection"), kind="sftp").exists():
            raise serializers.ValidationError({"request": "Connexion « Serveur SFTP » introuvable."})
        if not str(data["request"].get("path") or "").startswith("/"):
            raise serializers.ValidationError(
                {"request": "Indiquez le dossier à surveiller (chemin absolu, ex. /depot)."}
            )
    else:
        _check_http(ws, env, data)
    version = workflow.latest_version()
    if version is None:
        raise serializers.ValidationError({"workflow": "Ce workflow n'a pas de version publiée."})
    _check_inputs(version, data)


def _check_http(ws, env, data):
    try:
        http_node.prepare(
            {**data["request"], "type": "http"}, resolve, {"inputs": {}, "vars": {}, "steps": {}}, ws.pk, env.pk
        )
    except http_node.HttpStepError as exc:
        raise serializers.ValidationError({"request": exc.message}) from None


def _check_inputs(version, data):
    schema = version.input_schema or {}
    key = "items" if data.get("mode") == PollTrigger.Mode.BATCH else "item"
    if key not in (schema.get("properties") or {}):
        raise serializers.ValidationError(
            {"workflow": f"Le workflow doit déclarer une entrée « {key} » pour recevoir les données."}
        )
    others = [r for r in schema.get("required", []) if r != key]
    if others:
        raise serializers.ValidationError(
            {"workflow": f"Entrées obligatoires non fournies par le déclencheur : {', '.join(others)}."}
        )
    if not str(data.get("id_path", "")).strip():
        raise serializers.ValidationError({"id_path": "Indiquez où lire l'identifiant de chaque élément (ex. id)."})


class PollListCreateView(APIView):
    serializer_class = PollSerializer

    def get(self, request, workspace):
        ws = get_workspace(request.user, workspace, VIEW)
        rows = PollTrigger.objects.filter(workspace=ws).select_related("workflow", "environment").order_by("name")
        rows = access.visible(rows, request.user, ws, "workflow__folder")
        return Response({"results": PollSerializer(rows, many=True).data})

    def post(self, request, workspace):
        ws = get_workspace(request.user, workspace, PUBLISH)
        ser = PollSerializer(data=request.data)
        ser.fields["workflow"].queryset = access.visible(Workflow.objects.filter(workspace=ws), request.user, ws)
        ser.is_valid(raise_exception=True)
        if "workflow" in ser.validated_data:
            access.require(request.user, ws, ser.validated_data["workflow"].folder, PUBLISH)
        d = ser.validated_data
        env = Environment.objects.filter(workspace=ws, kind=request.data.get("environment", "test")).first()
        if env is None:
            raise serializers.ValidationError({"environment": "Environnement inconnu."})
        _check(ws, env, d["workflow"], d)
        t = PollTrigger.objects.create(
            workspace=ws, environment=env, created_by=request.user, next_poll_at=timezone.now(), **d
        )
        record("poll_trigger.create", actor=request.user, workspace=ws, target=t, workflow=t.workflow.slug)
        return Response(PollSerializer(t).data, status=201)


class PollDetailView(APIView):
    def _get(self, request, workspace, pk):
        ws = get_workspace(request.user, workspace, PUBLISH)
        t = PollTrigger.objects.filter(workspace=ws, pk=pk).select_related("workflow", "environment").first()
        if t is None:
            raise Http404()
        access.require(request.user, ws, t.workflow.folder, PUBLISH)
        return ws, t

    def patch(self, request, workspace, pk):
        ws, t = self._get(request, workspace, pk)
        ser = PollSerializer(t, data=request.data, partial=True)
        ser.fields["workflow"].queryset = access.visible(Workflow.objects.filter(workspace=ws), request.user, ws)
        ser.is_valid(raise_exception=True)
        if "workflow" in ser.validated_data:
            access.require(request.user, ws, ser.validated_data["workflow"].folder, PUBLISH)
        merged = {
            **{f: getattr(t, f) for f in ("request", "mode", "id_path", "source", "item_filter")},
            **ser.validated_data,
            "workflow": ser.validated_data.get("workflow", t.workflow),
        }
        _check(ws, t.environment, merged["workflow"], merged)
        ser.save()
        record("poll_trigger.update", actor=request.user, workspace=ws, target=t, fields=sorted(request.data))
        return Response(PollSerializer(t).data)

    def delete(self, request, workspace, pk):
        ws, t = self._get(request, workspace, pk)
        record("poll_trigger.delete", actor=request.user, workspace=ws, target=t)
        t.delete()
        return Response(status=204)


class PollNowView(APIView):
    """Asks the worker to poll right away; `preview: true` only reports what would be started (nothing is memorised)."""

    def post(self, request, workspace, pk):
        ws = get_workspace(request.user, workspace, PUBLISH)
        t = PollTrigger.objects.filter(workspace=ws, pk=pk).first()
        if t is None:
            raise Http404()
        PollTrigger.objects.filter(pk=t.pk).update(
            next_poll_at=timezone.now(),
            preview_next=bool(request.data.get("preview")),
            claimed_until=None,
            last_note="Relevé demandé…",
        )
        return Response({"status": "requested"}, status=202)


class FilterCheckSerializer(serializers.Serializer):
    filter = serializers.JSONField()
    items = serializers.ListField(child=serializers.DictField(), max_length=30, required=False)


class PollFilterCheckView(APIView):
    """Vérifie un filtre d'éléments et, sur des éléments donnés (30 au plus, par exemple ceux d'un essai), dit lesquels passent et pourquoi. Aucun accès réseau : le
    calcul est borné (60 règles, 30 éléments). Les opérateurs servent l'éditeur du filtre."""

    serializer_class = FilterCheckSerializer

    def get(self, request, workspace):
        get_workspace(request.user, workspace, VIEW)
        return Response({"version": itemfilter.VERSION, "operators": itemfilter.describe_operators()})

    def post(self, request, workspace):
        get_workspace(request.user, workspace, VIEW)
        ser = FilterCheckSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        flt = ser.validated_data["filter"]
        problems = itemfilter.validate(flt)
        results = []
        if not problems:
            for it in ser.validated_data.get("items", []):
                v = itemfilter.evaluate(flt, it)
                results.append({"passed": v.passed, "score": v.score, "why": v.why[:10]})
        return Response({"valid": not problems, "problems": problems[:20], "results": results})
