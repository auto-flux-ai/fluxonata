"""Gestion des déclencheurs de flux continu (SSE, WebSocket) : personnes qui peuvent publier. La connexion elle-même est tenue par un worker, jamais ici."""

import re

from django.http import Http404
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from audit.models import record
from tenancy.models import Environment
from tenancy.permissions import PUBLISH, VIEW, get_workspace
from workflows import access
from workflows.models import Workflow

from . import itemfilter
from .models import StreamTrigger

MAX_PER_WORKSPACE = 10
FORBIDDEN_HEADERS = {
    "host",
    "upgrade",
    "connection",
    "content-length",
    "sec-websocket-key",
    "sec-websocket-version",
    "transfer-encoding",
}
ID_PATH = re.compile(r"^[A-Za-z0-9_.-]{1,120}$")
HTTP_KINDS = ("http_bearer", "api_key", "basic", "oauth2_client", "oauth2_code")


class StreamSerializer(serializers.ModelSerializer):
    workflow = serializers.SlugRelatedField(slug_field="slug", queryset=Workflow.objects.none())
    environment = serializers.CharField(source="environment.kind", read_only=True)

    class Meta:
        model = StreamTrigger
        fields = [
            "id",
            "name",
            "workflow",
            "environment",
            "protocol",
            "request",
            "id_path",
            "item_filter",
            "max_runs_per_hour",
            "enabled",
            "connected",
            "connected_at",
            "last_event_at",
            "last_ok",
            "last_note",
            "reconnects",
            "received_total",
            "fired_total",
            "filtered_total",
            "dropped_total",
            "last_preview",
            "preview_requested",
            "created_at",
        ]
        read_only_fields = [
            "id",
            "connected",
            "connected_at",
            "last_event_at",
            "last_ok",
            "last_note",
            "reconnects",
            "received_total",
            "fired_total",
            "filtered_total",
            "dropped_total",
            "last_preview",
            "preview_requested",
            "created_at",
        ]

    def validate_item_filter(self, v):
        if problems := itemfilter.validate(v):
            raise serializers.ValidationError([f"{p['path'] or 'filtre'} : {p['message']}" for p in problems[:8]])
        return v or {}

    def validate_max_runs_per_hour(self, v):
        if not 1 <= v <= 1000:
            raise serializers.ValidationError("Entre 1 et 1000 exécutions par heure.")
        return v

    def validate_id_path(self, v):
        if v and not ID_PATH.match(v):
            raise serializers.ValidationError("Un chemin comme json.id (lettres, chiffres, _ - .).")
        return v

    def validate(self, data):
        protocol = data.get("protocol", getattr(self.instance, "protocol", "sse"))
        req = data.get("request", getattr(self.instance, "request", None))
        if not isinstance(req, dict):
            raise serializers.ValidationError({"request": "Décrivez le flux (au moins son adresse)."})
        data["request"] = _clean_request(protocol, req)
        return data


def _clean_request(protocol: str, req: dict) -> dict:
    url = str(req.get("url") or "").strip()
    schemes = ("ws://", "wss://") if protocol == "websocket" else ("http://", "https://")
    if not url.lower().startswith(schemes) or len(url) > 1000 or any(c in url for c in " \r\n\0"):
        raise serializers.ValidationError({"request": f"Adresse du flux : {' ou '.join(schemes)}…"})
    out: dict = {"url": url}
    headers = req.get("headers") or {}
    if not isinstance(headers, dict) or len(headers) > 10:
        raise serializers.ValidationError({"request": "En-têtes : un objet de 10 entrées au plus."})
    for k, v in headers.items():
        if (
            not isinstance(v, (str, int))
            or any(c in f"{k}{v}" for c in "\r\n\0")
            or str(k).lower() in FORBIDDEN_HEADERS
            or not str(k)
            or len(f"{k}{v}") > 500
        ):
            raise serializers.ValidationError({"request": f"En-tête refusé : {str(k)[:30]}."})
    if headers:
        out["headers"] = {str(k): str(v) for k, v in headers.items()}
    if req.get("connection"):
        out["connection"] = str(req["connection"])[:120]
    if req.get("subscribe"):
        if protocol != "websocket" or not isinstance(req["subscribe"], str) or len(req["subscribe"]) > 2000:
            raise serializers.ValidationError(
                {"request": "Message d'abonnement : un texte de 2000 caractères au plus, pour un flux WebSocket."}
            )
        out["subscribe"] = req["subscribe"]
    return out


def _check(ws, workflow, data) -> None:
    if name := (data["request"] or {}).get("connection"):
        from vault.models import Connection

        if not Connection.objects.filter(workspace=ws, name=name, kind__in=HTTP_KINDS).exists():
            raise serializers.ValidationError({"request": "Connexion introuvable (jeton, clé d'API, Basic ou OAuth2)."})
    version = workflow.latest_version()
    if version is None:
        raise serializers.ValidationError({"workflow": "Ce workflow n'a pas de version publiée."})
    schema = version.input_schema or {}
    if "item" not in (schema.get("properties") or {}):
        raise serializers.ValidationError(
            {"workflow": "Le workflow doit déclarer une entrée « item » pour recevoir le message."}
        )
    if others := [r for r in schema.get("required", []) if r != "item"]:
        raise serializers.ValidationError(
            {"workflow": f"Entrées obligatoires non fournies par le déclencheur : {', '.join(others)}."}
        )


class StreamListCreateView(APIView):
    serializer_class = StreamSerializer

    def get(self, request, workspace):
        ws = get_workspace(request.user, workspace, VIEW)
        rows = StreamTrigger.objects.filter(workspace=ws).select_related("workflow", "environment")
        return Response(
            {"results": StreamSerializer(access.visible(rows, request.user, ws, "workflow__folder"), many=True).data}
        )

    def post(self, request, workspace):
        ws = get_workspace(request.user, workspace, PUBLISH)
        ser = StreamSerializer(data=request.data)
        ser.fields["workflow"].queryset = access.visible(Workflow.objects.filter(workspace=ws), request.user, ws)
        ser.is_valid(raise_exception=True)
        d = ser.validated_data
        access.require(request.user, ws, d["workflow"].folder, PUBLISH)
        env = Environment.objects.filter(workspace=ws, kind=request.data.get("environment", "test")).first()
        if env is None:
            raise serializers.ValidationError({"environment": "Environnement inconnu."})
        if StreamTrigger.objects.filter(workspace=ws).count() >= MAX_PER_WORKSPACE:
            raise serializers.ValidationError({"name": f"{MAX_PER_WORKSPACE} flux au plus par espace."})
        if StreamTrigger.objects.filter(workspace=ws, name=d["name"]).exists():
            raise serializers.ValidationError({"name": "Ce nom est déjà pris."})
        _check(ws, d["workflow"], d)
        t = StreamTrigger.objects.create(workspace=ws, environment=env, created_by=request.user, **d)
        record(
            "stream_trigger.create",
            actor=request.user,
            workspace=ws,
            target=t,
            workflow=t.workflow.slug,
            protocol=t.protocol,
        )
        return Response(StreamSerializer(t).data, status=201)


class StreamDetailView(APIView):
    def _get(self, request, workspace, pk):
        ws = get_workspace(request.user, workspace, PUBLISH)
        t = StreamTrigger.objects.filter(workspace=ws, pk=pk).select_related("workflow", "environment").first()
        if t is None:
            raise Http404()
        access.require(request.user, ws, t.workflow.folder, PUBLISH)
        return ws, t

    def patch(self, request, workspace, pk):
        ws, t = self._get(request, workspace, pk)
        ser = StreamSerializer(t, data=request.data, partial=True)
        ser.fields["workflow"].queryset = access.visible(Workflow.objects.filter(workspace=ws), request.user, ws)
        ser.is_valid(raise_exception=True)
        if "workflow" in ser.validated_data:
            access.require(request.user, ws, ser.validated_data["workflow"].folder, PUBLISH)
        merged = {
            "request": t.request,
            **ser.validated_data,
            "workflow": ser.validated_data.get("workflow", t.workflow),
        }
        _check(ws, merged["workflow"], merged)
        extra = (
            {"last_note": "Réactivé : connexion en cours…"}
            if ser.validated_data.get("enabled") and not t.enabled
            else {}
        )
        ser.save(**extra)
        record("stream_trigger.update", actor=request.user, workspace=ws, target=t, fields=sorted(request.data))
        return Response(StreamSerializer(t).data)

    def delete(self, request, workspace, pk):
        ws, t = self._get(request, workspace, pk)
        record("stream_trigger.delete", actor=request.user, workspace=ws, target=t)
        t.delete()
        return Response(status=204)


class StreamPreviewView(APIView):
    """Demande au worker un essai : il se connecte, lit jusqu'à 10 messages (20 s) et dit lesquels passeraient le filtre. Rien n'est lancé ni mémorisé."""

    def post(self, request, workspace, pk):
        ws = get_workspace(request.user, workspace, PUBLISH)
        t = StreamTrigger.objects.filter(workspace=ws, pk=pk).select_related("workflow").first()
        if t is None:
            raise Http404()
        access.require(request.user, ws, t.workflow.folder, PUBLISH)
        StreamTrigger.objects.filter(pk=t.pk).update(preview_requested=True, last_note="Essai demandé…")
        return Response({"status": "requested"}, status=202)
