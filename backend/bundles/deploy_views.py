"""Publication d'un workflow vers un autre serveur (ADR 0042) : réception + approbation, envoi, réglages de la plate-forme.

Rien n'est actif tant qu'un administrateur de la plate-forme n'a pas ouvert l'envoi (`send`) ou la réception (`receive`) dans
Plate-forme → Publication. Aucun secret ne voyage ; le jeton d'API du serveur distant est chiffré ; toute sortie réseau passe par
`core.netsec` ; rien ne s'applique sans l'approbation d'un administrateur de l'espace de destination."""

import json
import secrets
import ssl

from django.db import transaction
from django.http import Http404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from audit.models import record
from core import netsec
from runs.artifacts import fetch, get_store
from tenancy.models import PlatformOption
from tenancy.permissions import ADMINISTER, PUBLISH, VIEW, get_workspace, require_human_session, require_platform_admin
from vault import signing
from vault.models import Connection

from . import archive, deploy, service
from .models import DeployTarget, PublicationRequest

OPTION_KEY = "deploy"
MAX_TARGETS = 10
TIMEOUT = 30


def options() -> dict:
    row = PlatformOption.objects.filter(key=OPTION_KEY).values_list("value", flat=True).first()
    row = row if isinstance(row, dict) else {}
    return {"send": bool(row.get("send")), "receive": bool(row.get("receive"))}


def _require(flag: str) -> None:
    if not options()[flag]:
        raise Http404()  # fonction fermée : la route n'existe pas pour l'extérieur


# --- réception ---------------------------------------------------------------------------------------------------------------


def _missing_connections(workspace, names) -> list[str]:
    wanted = {str(n) for n in names or [] if isinstance(n, str)}
    have = set(Connection.objects.filter(workspace=workspace, name__in=wanted).values_list("name", flat=True))
    return sorted(wanted - have)


def _row(r: PublicationRequest) -> dict:
    return {
        "id": r.pk,
        "status": r.status,
        "source": r.source,
        "workflow": r.workflow_slug,
        "version": r.workflow_version,
        "package": f"{r.package_slug} {r.package_version}",
        "items": (r.report or {}).get("items", []),
        "signature": (r.report or {}).get("signature", {}),
        "requires": r.requires,
        "note": r.note,
        "submitted_by": r.submitted_by.get_username() if r.submitted_by else "",
        "decided_by": r.decided_by.get_username() if r.decided_by else "",
        "created_at": r.created_at,
        "decided_at": r.decided_at,
    }


class IncomingView(APIView):
    """multipart : file (archive signée), mode (preview|send), source (nom de l'expéditeur), needs (JSON : connexions requises).
    `preview` ne garde rien ; `send` met la demande en attente d'approbation."""

    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def post(self, request, workspace):
        _require("receive")
        ws = get_workspace(request.user, workspace, PUBLISH)
        up = request.FILES.get("file")
        if up is None or up.size > archive.MAX_ARCHIVE:
            raise serializers.ValidationError({"file": "Archive requise (5 Mo au plus)."})
        mode = request.data.get("mode", "preview")
        if mode not in ("preview", "send"):
            raise serializers.ValidationError({"mode": "preview ou send."})
        data = up.read()
        report = service.import_package(ws, request.user, data, apply=False, strategy="skip")
        sig = (report.get("signature") or {}).get("status")
        if sig != "trusted":
            report["errors"].append(
                "Ce serveur ne reconnaît pas la signature de l'expéditeur : un administrateur de l'espace doit d'abord ajouter "
                "sa clé publique (Paquets → Clés de confiance)."
            )
        try:
            needs = json.loads(request.data.get("needs") or "{}")
        except ValueError:
            needs = {}
        needs = needs if isinstance(needs, dict) else {}
        requires = {
            "connections": needs.get("connections") if isinstance(needs.get("connections"), list) else [],
            "missing_connections": _missing_connections(ws, needs.get("connections")),
            "skills": needs.get("skills") if isinstance(needs.get("skills"), list) else [],
            "roles": needs.get("roles") if isinstance(needs.get("roles"), list) else [],
        }
        report["requires"] = requires
        if report["errors"]:
            raise serializers.ValidationError({"detail": " ".join(report["errors"])[:500], "report": report})
        if mode == "preview":
            return Response({**report, "stored": False})
        pkg = report["package"]
        root = (pkg["slug"].removeprefix("deploy-"), "")
        for w in archive.read(data)[0].get("contents", {}).get("workflows", []):
            if w["slug"] == root[0]:
                root = (w["slug"], w["version"])
        key = f"{ws.id}/incoming/{secrets.token_hex(8)}.zip"
        get_store().put(key, data)
        req = PublicationRequest.objects.create(
            workspace=ws,
            source=str(request.data.get("source") or "")[:120],
            workflow_slug=root[0][:80],
            workflow_version=root[1][:32],
            package_slug=pkg["slug"][:60],
            package_version=pkg["version"][:32],
            archive_key=key,
            checksum=archive.sha(data),
            report=report,
            requires=requires,
            submitted_by=request.user,
        )
        record(
            "deploy.received",
            actor=request.user,
            workspace=ws,
            target=req,
            workflow=req.workflow_slug,
            version=req.workflow_version,
            source=req.source,
        )
        return Response({**_row(req), "stored": True}, status=201)


class StatusView(APIView):
    """Pour le test d'un serveur cible : la réception est-elle ouverte, et ce serveur reconnaît-il la clé publique donnée ?"""

    def get(self, request, workspace):
        _require("receive")
        ws = get_workspace(request.user, workspace, PUBLISH)
        key = str(request.query_params.get("key") or "")
        from .models import TrustedKey

        return Response(
            {
                "receive": True,
                "workspace": ws.slug,
                "trusts_key": TrustedKey.objects.filter(workspace=ws, public_key=key).exists(),
            }
        )


class RequestsView(APIView):
    def get(self, request, workspace):
        ws = get_workspace(request.user, workspace, ADMINISTER)
        rows = (
            PublicationRequest.objects.filter(workspace=ws)
            .select_related("submitted_by", "decided_by")
            .order_by("-id")[:100]
        )
        return Response({"enabled": options()["receive"], "results": [_row(r) for r in rows]})


class _Decision(APIView):
    def _pending(self, request, workspace, pk):
        _require("receive")
        require_human_session(request)
        ws = get_workspace(request.user, workspace, ADMINISTER)
        req = PublicationRequest.objects.filter(workspace=ws, pk=pk).first()
        if req is None:
            raise Http404()
        if req.status != PublicationRequest.Status.PENDING:
            raise serializers.ValidationError({"detail": "Cette demande a déjà été traitée."})
        return ws, req


class ApproveView(_Decision):
    def post(self, request, workspace, pk):
        ws, req = self._pending(request, workspace, pk)
        data = fetch(req.archive_key)
        with transaction.atomic():
            report = service.import_package(ws, request.user, data, apply=True, strategy="skip")
        req.report = report
        req.decided_by, req.decided_at = request.user, timezone.now()
        if report.get("applied"):
            req.status = PublicationRequest.Status.APPLIED
        else:
            req.status = PublicationRequest.Status.FAILED
            req.note = " ".join(report.get("errors") or ["Application impossible."])[:300]
        req.save()
        record(
            "deploy.approved",
            actor=request.user,
            workspace=ws,
            target=req,
            status=req.status,
            workflow=req.workflow_slug,
        )
        if req.status != PublicationRequest.Status.APPLIED:
            raise serializers.ValidationError({"detail": req.note})
        return Response(_row(req))


class RejectView(_Decision):
    def post(self, request, workspace, pk):
        ws, req = self._pending(request, workspace, pk)
        req.status = PublicationRequest.Status.REJECTED
        req.note = str(request.data.get("note") or "")[:300]
        req.decided_by, req.decided_at = request.user, timezone.now()
        req.save()
        record("deploy.rejected", actor=request.user, workspace=ws, target=req, workflow=req.workflow_slug)
        return Response(_row(req))


# --- envoi -------------------------------------------------------------------------------------------------------------------


def _multipart(fields: dict[str, str], filename: str, content: bytes) -> tuple[bytes, str]:
    boundary = "fluxonata" + secrets.token_hex(12)
    parts = []
    for k, v in fields.items():
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode())
    parts.append(
        f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{filename}"\r\n'
        f"Content-Type: application/zip\r\n\r\n".encode()
        + content
        + b"\r\n"
    )
    parts.append(f"--{boundary}--\r\n".encode())
    return b"".join(parts), f"multipart/form-data; boundary={boundary}"


def _remote(
    target: DeployTarget, method: str, path: str, body: bytes | None = None, ctype: str = ""
) -> tuple[int, dict]:
    url = f"{target.base_url.rstrip('/')}/api/v1/workspaces/{target.remote_workspace}/{path}"
    headers = {"Authorization": f"Bearer {target.token()}", "Accept": "application/json"}
    if ctype:
        headers["Content-Type"] = ctype
    try:
        status, _, raw = netsec.safe_request(
            method, url, headers=headers, body=body, timeout=TIMEOUT, max_bytes=1_000_000
        )
    except netsec.UnsafeURL as exc:
        raise serializers.ValidationError(
            {
                "detail": f"Adresse du serveur cible refusée ({exc}). Pour un serveur du réseau interne, autorisez-la dans Plate-forme → Réseau."
            }
        ) from None
    except ssl.SSLError:
        raise serializers.ValidationError({"detail": "Le certificat du serveur cible n'est pas reconnu."}) from None
    except OSError:
        raise serializers.ValidationError({"detail": "Le serveur cible ne répond pas."}) from None
    try:
        return status, json.loads(raw or b"{}")
    except ValueError:
        return status, {}


def _remote_error(status: int, payload: dict) -> str:
    raw_err = payload.get("error")
    err: dict = raw_err if isinstance(raw_err, dict) else {}
    msg = err.get("message") or payload.get("detail") or ""
    if status in (401, 403):
        return "Le serveur cible refuse le jeton (invalide, expiré ou sans droit de publication)."
    if status == 404:
        return "Le serveur cible n'accepte pas de publication (réception fermée ou espace inconnu)."
    return str(msg)[:400] or f"Le serveur cible a répondu {status}."


class WorkflowTargetsView(APIView):
    """Les serveurs cibles proposés dans la page d'un workflow (aucun détail de connexion)."""

    def get(self, request, workspace):
        get_workspace(request.user, workspace, VIEW)
        opts = options()
        rows = DeployTarget.objects.filter(enabled=True).order_by("name") if opts["send"] else []
        return Response({"enabled": opts["send"], "results": [{"id": t.pk, "name": t.name} for t in rows]})


class PublishToView(APIView):
    """`mode=plan` : ce qui partirait, ce qui existe déjà et ce qui manque côté cible ; `mode=send` : l'envoie pour approbation."""

    def post(self, request, workspace, slug):
        _require("send")
        require_human_session(request)
        ws = get_workspace(request.user, workspace, PUBLISH)
        target = DeployTarget.objects.filter(pk=request.data.get("target"), enabled=True).first()
        if target is None:
            raise serializers.ValidationError({"target": "Serveur cible inconnu ou désactivé."})
        mode = request.data.get("mode", "plan")
        if mode not in ("plan", "send"):
            raise serializers.ValidationError({"mode": "plan ou send."})
        try:
            pv, deps = deploy.build_package(ws, request.user, slug, request.data.get("version") or None)
        except deploy.DependencyError as exc:
            raise serializers.ValidationError({"detail": str(exc)}) from None
        data = fetch(pv.archive_key)
        fields = {
            "mode": "preview" if mode == "plan" else "send",
            "source": ws.name[:100],
            "needs": json.dumps(deps["needs"]),
        }
        body, ctype = _multipart(fields, f"{pv.package.slug}-{pv.version}.zip", data)
        status, payload = _remote(target, "POST", "deploy/incoming/", body, ctype)
        summary = {
            "root": deps["root"],
            "workflows": deps["workflows"],
            "actions": deps["actions"],
            "forms": deps["forms"],
            "needs": deps["needs"],
            "warnings": deps["warnings"],
            "package": f"{pv.package.slug} {pv.version}",
        }
        if status not in (200, 201):
            detail = payload.get("detail") or _remote_error(status, payload)
            record("deploy.send_failed", actor=request.user, workspace=ws, target=pv, server=target.name, status=status)
            raise serializers.ValidationError({"detail": str(detail)[:500], **summary})
        remote = {
            "items": payload.get("items", []),
            "requires": payload.get("requires", {}),
            "stored": bool(payload.get("stored")),
        }
        if mode == "send":
            record(
                "deploy.sent",
                actor=request.user,
                workspace=ws,
                target=pv,
                server=target.name,
                workflow=deps["root"]["slug"],
                version=deps["root"]["version"],
            )
        return Response({**summary, "remote": remote, "sent": mode == "send"})


# --- réglages de la plate-forme ----------------------------------------------------------------------------------------------


class _Guarded(APIView):
    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        require_platform_admin(request)


def _target_row(t: DeployTarget) -> dict:
    return {
        "id": t.pk,
        "name": t.name,
        "base_url": t.base_url,
        "remote_workspace": t.remote_workspace,
        "token_set": bool(t.token_ciphertext),
        "enabled": t.enabled,
        "last_test_ok": t.last_test_ok,
        "last_test_at": t.last_test_at,
        "last_test_message": t.last_test_message,
    }


class SettingsView(_Guarded):
    def get(self, request):
        return Response(
            {
                **options(),
                "instance_public_key": signing.public_b64(),
                "targets": [_target_row(t) for t in DeployTarget.objects.order_by("name")],
            }
        )

    def put(self, request):
        before = options()
        new = {k: bool(request.data.get(k, before[k])) for k in ("send", "receive")}
        PlatformOption.objects.update_or_create(key=OPTION_KEY, defaults={"value": new, "updated_by": request.user})
        record("platform.deploy_options", actor=request.user, **new)
        return self.get(request)


class TargetSerializer(serializers.Serializer):
    name = serializers.RegexField(r"^[\w .-]{1,60}$")
    base_url = serializers.URLField(max_length=300)
    remote_workspace = serializers.SlugField()
    token = serializers.CharField(
        max_length=300, required=False, allow_blank=True, write_only=True, trim_whitespace=True
    )
    enabled = serializers.BooleanField(default=True)

    def validate_base_url(self, v):
        v = v.rstrip("/")
        parts = netsec.urlsplit(v)
        if parts.scheme != "https" and not netsec.is_allowlisted(parts.hostname or ""):
            raise serializers.ValidationError(
                "Utilisez https : le jeton d'API circulerait en clair (http n'est accepté que pour une adresse autorisée dans Plate-forme → Réseau)."
            )
        return v


class TargetsView(_Guarded):
    def post(self, request):
        ser = TargetSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        d = ser.validated_data
        if DeployTarget.objects.filter(name=d["name"]).exists():
            raise serializers.ValidationError({"name": "Ce nom est déjà pris."})
        if DeployTarget.objects.count() >= MAX_TARGETS:
            raise serializers.ValidationError({"name": f"{MAX_TARGETS} serveurs au plus."})
        if not d.get("token"):
            raise serializers.ValidationError({"token": "Le jeton d'API du serveur cible est requis."})
        t = DeployTarget(
            name=d["name"],
            base_url=d["base_url"],
            remote_workspace=d["remote_workspace"],
            enabled=d["enabled"],
            updated_by=request.user,
        )
        t.set_token(d["token"])
        t.save()
        record("platform.deploy_target_create", actor=request.user, name=t.name, base_url=t.base_url)
        return Response(_target_row(t), status=201)


class TargetView(_Guarded):
    def _get(self, pk) -> DeployTarget:
        t = DeployTarget.objects.filter(pk=pk).first()
        if t is None:
            raise Http404()
        return t

    def put(self, request, pk):
        t = self._get(pk)
        ser = TargetSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        d = ser.validated_data
        if DeployTarget.objects.filter(name=d["name"]).exclude(pk=t.pk).exists():
            raise serializers.ValidationError({"name": "Ce nom est déjà pris."})
        t.name, t.base_url, t.remote_workspace, t.enabled = (
            d["name"],
            d["base_url"],
            d["remote_workspace"],
            d["enabled"],
        )
        if d.get("token"):
            t.set_token(d["token"])
        t.last_test_ok, t.last_test_at, t.last_test_message = None, None, ""
        t.updated_by = request.user
        t.save()
        record("platform.deploy_target_update", actor=request.user, name=t.name, token_changed=bool(d.get("token")))
        return Response(_target_row(t))

    def delete(self, request, pk):
        t = self._get(pk)
        t.delete()
        record("platform.deploy_target_delete", actor=request.user, name=t.name)
        return Response(status=204)


class TargetTestView(_Guarded):
    def post(self, request, pk):
        t = TargetView()._get(pk)
        ok, msg = False, ""
        try:
            status, payload = _remote(t, "GET", f"deploy/status/?key={signing.public_b64()}")
            if status != 200:
                msg = _remote_error(status, payload)
            elif not payload.get("trusts_key"):
                msg = "Connexion réussie, mais le serveur cible ne connaît pas encore la clé de ce serveur : ajoutez-la dans ses Clés de confiance."
            else:
                ok, msg = True, "Tout fonctionne : jeton accepté, réception ouverte, clé reconnue."
        except serializers.ValidationError as exc:
            msg = str(exc.detail.get("detail", "Échec.") if isinstance(exc.detail, dict) else "Échec.")
        except PermissionDenied:
            msg = "Refusé."
        t.last_test_ok, t.last_test_at, t.last_test_message = ok, timezone.now(), msg[:300]
        t.save(update_fields=["last_test_ok", "last_test_at", "last_test_message"])
        record("platform.deploy_target_test", actor=request.user, name=t.name, ok=ok)
        return Response(_target_row(t))
