"""Platform administration of the external vault: the server and its AppRole, a connection test, and what each workspace
may reach. Platform administrators only, everything audited, the AppRole `secret_id` is write-only."""

import ssl

from django.db.models import Max
from django.utils import timezone
from drf_spectacular.utils import extend_schema, extend_schema_view
from rest_framework import serializers
from rest_framework.exceptions import NotFound
from rest_framework.response import Response
from rest_framework.views import APIView

from audit.models import record
from core import netsec
from tenancy.models import Workspace
from tenancy.permissions import require_platform_admin

from . import external
from .models import Secret, VaultConfig, VaultGrant

SEG = external.SEGMENT
MAX_VAULTS = 10


class _Guarded(APIView):
    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        require_platform_admin(request)


def _row(cfg: VaultConfig | None) -> dict:
    cfg = cfg or VaultConfig()
    return {
        "name": cfg.name,
        "principal": cfg.pk == 1,
        "address": cfg.address,
        "namespace": cfg.namespace,
        "kv_mount": cfg.kv_mount,
        "base_prefix": cfg.base_prefix,
        "read_only": cfg.read_only,
        "allow_values": cfg.allow_values,
        "allow_metadata": cfg.allow_metadata,
        "http": cfg.address.lower().startswith("http://"),  # the address travels in clear: the form warns
        "auth_mount": cfg.auth_mount,
        "role_id": cfg.role_id,
        "secret_id_set": bool(cfg.secret_id_ciphertext),
        "ca_set": bool(cfg.ca_pem),
        "verify_tls": cfg.verify_tls,
        "enabled": cfg.enabled,
        "last_test_ok": cfg.last_test_ok,
        "last_test_at": cfg.last_test_at,
        "last_test_message": cfg.last_test_message,
        "secrets": {
            "internal": Secret.objects.filter(provider=Secret.Provider.INTERNAL).count(),
            "vault": Secret.objects.filter(provider=Secret.Provider.VAULT).count(),
        },
    }


class ConfigSerializer(serializers.Serializer):
    address = serializers.URLField(max_length=300)
    namespace = serializers.CharField(max_length=120, required=False, allow_blank=True, default="")
    kv_mount = serializers.CharField(max_length=80, default="secret")
    base_prefix = serializers.CharField(max_length=120, default="fluxonata", allow_blank=True)
    auth_mount = serializers.CharField(max_length=80, default="approle")
    role_id = serializers.CharField(max_length=120)
    secret_id = serializers.CharField(
        max_length=300, required=False, allow_blank=True, write_only=True, trim_whitespace=False
    )
    ca_pem = serializers.CharField(max_length=20000, required=False, allow_blank=True)
    verify_tls = serializers.BooleanField(default=True)
    enabled = serializers.BooleanField(default=False)

    def validate_address(self, v):
        v = v.rstrip("/")
        parts = netsec.urlsplit(v)
        if parts.scheme != "https" and not netsec.is_allowlisted(parts.hostname or ""):
            raise serializers.ValidationError(
                "Utilisez https : l'identifiant AppRole et les secrets circuleraient en clair (http n'est accepté que pour "
                "un hôte explicitement autorisé par l'opérateur)."
            )
        return v

    def validate(self, d):
        # `read_only` s'appelle comme un attribut des champs DRF : lu ici dans les données reçues, pas déclaré comme champ
        d["read_only"] = self.initial_data.get("read_only") is True
        d["allow_values"] = self.initial_data.get("allow_values") is not False
        d["allow_metadata"] = self.initial_data.get("allow_metadata") is not False
        for key in ("kv_mount", "auth_mount"):
            if not SEG.match(d[key].strip("/")):
                raise serializers.ValidationError({key: "Lettres, chiffres, . _ - uniquement."})
            d[key] = d[key].strip("/")
        try:
            d["base_prefix"] = external.clean_path(d["base_prefix"], "préfixe") if d["base_prefix"].strip("/") else ""
        except external.ExternalVaultError as exc:
            raise serializers.ValidationError({"base_prefix": exc.message}) from None
        if d.get("ca_pem"):
            try:
                ssl.create_default_context(cadata=d["ca_pem"])
            except ssl.SSLError:
                raise serializers.ValidationError({"ca_pem": "Certificat illisible (format PEM attendu)."}) from None
        return d


COPIED = ("address", "namespace", "auth_mount", "role_id", "secret_id_ciphertext", "key_id", "ca_pem", "verify_tls")


def _named(vault: str | None) -> VaultConfig | None:
    """The vault of this name (the principal one when the route has no name); 404 for a name nobody declared."""
    cfg = external.config(vault)
    if cfg is None and vault:
        raise NotFound("Coffre inconnu.")
    return cfg


class VaultListView(_Guarded):
    """Every vault of the platform (the principal one first). POST declares another, under a unique name."""

    def get(self, request):
        rows = [_row(c) for c in VaultConfig.objects.order_by("pk")]
        return Response({"results": rows or [_row(None)]})

    def post(self, request):
        name = str(request.data.get("name") or "").strip()
        if not SEG.match(name) or len(name) > 60 or name == "principal":
            raise serializers.ValidationError(
                {"name": "Un nom (lettres, chiffres, . _ -), différent de « principal »."}
            )
        if VaultConfig.objects.filter(name=name).exists():
            raise serializers.ValidationError({"name": "Ce nom est déjà pris."})
        if VaultConfig.objects.count() >= MAX_VAULTS:
            raise serializers.ValidationError({"name": f"{MAX_VAULTS} coffres au plus."})
        if not VaultConfig.objects.filter(pk=1).exists():
            raise serializers.ValidationError({"name": "Déclarez d'abord le coffre principal."})
        extra: dict = {}
        source_name = str(request.data.get("copy_from") or "").strip()
        if source_name:  # « copier la connexion du coffre X » : même serveur, même AppRole (le secret_id chiffré est repris tel quel, jamais lu)
            source = VaultConfig.objects.filter(name=source_name).first()
            if source is None or not source.secret_id_ciphertext:
                raise serializers.ValidationError({"copy_from": "Coffre inconnu, ou sans secret_id enregistré."})
            extra = {f: getattr(source, f) for f in COPIED}
            extra["base_prefix"] = (
                ""  # a copy reads another mount: no area of its own unless the administrator gives one
            )
        for f, kind in (
            ("kv_mount", str),
            ("base_prefix", str),
            ("read_only", bool),
            ("allow_values", bool),
            ("allow_metadata", bool),
        ):
            if f in request.data:
                extra[f] = kind(request.data[f]) if kind is str else request.data[f] is True
        if not SEG.match(str(extra.get("kv_mount", "secret"))):
            raise serializers.ValidationError({"kv_mount": "Lettres, chiffres, . _ - uniquement."})
        # the principal row was created with an explicit id=1: take the next free id by hand (the sequence may still be at 1)
        next_pk = (VaultConfig.objects.aggregate(m=Max("pk"))["m"] or 1) + 1
        cfg = VaultConfig.objects.create(pk=next_pk, name=name, updated_by=request.user, **extra)
        record("platform.vault_create", actor=request.user, name=name, copied_from=source_name or None)
        return Response(_row(cfg), status=201)


class VaultConfigView(_Guarded):
    def get(self, request, vault=None):
        return Response(_row(_named(vault)))

    def delete(self, request, vault=None):
        cfg = _named(vault)
        if cfg is None or cfg.pk == 1:
            raise serializers.ValidationError({"detail": "Le coffre principal ne se supprime pas."})
        cfg.delete()
        external.forget()
        record("platform.vault_delete", actor=request.user, name=vault)
        return Response(status=204)

    def put(self, request, vault=None):
        ser = ConfigSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        d = ser.validated_data
        cfg = _named(vault) or VaultConfig.objects.get_or_create(pk=1)[0]
        for f in (
            "address",
            "namespace",
            "kv_mount",
            "base_prefix",
            "auth_mount",
            "role_id",
            "verify_tls",
            "read_only",
            "allow_values",
            "allow_metadata",
        ):
            setattr(cfg, f, d[f])
        if "ca_pem" in d:
            cfg.ca_pem = d["ca_pem"].strip()
        if d.get("secret_id"):
            cfg.set_secret_id(d["secret_id"])
        if d["enabled"] and not cfg.secret_id_ciphertext:
            raise serializers.ValidationError(
                {"secret_id": "Le secret_id de l'AppRole est requis pour activer le coffre."}
            )
        cfg.enabled = d["enabled"]
        cfg.updated_by = request.user
        cfg.last_test_ok, cfg.last_test_at, cfg.last_test_message = None, None, ""  # the new settings are untested
        cfg.save()
        external.forget()
        # never the secret_id: only what changed in the settings
        record(
            "platform.vault_configure",
            actor=request.user,
            name=cfg.name,
            enabled=cfg.enabled,
            address=cfg.address,
            kv_mount=cfg.kv_mount,
            read_only=cfg.read_only,
            allow_values=cfg.allow_values,
            allow_metadata=cfg.allow_metadata,
            secret_id_changed=bool(d.get("secret_id")),
        )
        return Response(_row(cfg))


class VaultTestView(_Guarded):
    def post(self, request, vault=None):
        cfg = _named(vault)
        if cfg is None or not cfg.address or not cfg.role_id or not cfg.secret_id_ciphertext:
            raise serializers.ValidationError({"detail": "Enregistrez d'abord l'adresse, le role_id et le secret_id."})
        result = external.test(cfg)
        failed = next((s for s in result["steps"] if not s["ok"]), None)
        cfg.last_test_ok = result["ok"]
        cfg.last_test_at = timezone.now()
        cfg.last_test_message = ("Tout fonctionne." if result["ok"] else (failed or {}).get("message", "Échec."))[:300]
        cfg.save(update_fields=["last_test_ok", "last_test_at", "last_test_message"])
        record("platform.vault_test", actor=request.user, name=cfg.name, ok=result["ok"])
        return Response(result)


class VaultGrantsView(_Guarded):
    """What each workspace may reach besides its own area. GET: every workspace; PUT: replace one workspace's list."""

    def get(self, request, vault=None):
        cfg = _named(vault) or VaultConfig()
        rows = []
        for ws in Workspace.objects.order_by("name"):
            rows.append(
                {
                    "workspace": ws.slug,
                    "name": ws.name,
                    "own_prefix": (
                        f"{cfg.kv_mount}/{external.own_prefix(cfg, ws)}" if external.own_prefix(cfg, ws) else ""
                    ),
                    "grants": list(external.grants_of(ws, cfg).order_by("pattern").values("pattern", "writable")),
                    "secrets": ws.secrets.filter(provider=Secret.Provider.VAULT).count(),
                }
            )
        return Response({"results": rows})

    def put(self, request, workspace, vault=None):
        cfg = _named(vault)
        ws = Workspace.objects.filter(slug=workspace).first()
        if ws is None:
            raise serializers.ValidationError({"workspace": "Espace inconnu."})
        grants = request.data.get("grants")
        if not isinstance(grants, list) or len(grants) > 50:
            raise serializers.ValidationError({"grants": "Une liste de 50 motifs au plus."})
        clean: dict[str, bool] = {}
        try:
            for g in grants:
                if not isinstance(g, dict):
                    raise external.ExternalVaultError("VAULT_PATTERN_REFUSED", "Chaque motif : {pattern, writable}.")
                clean[external.check_pattern(g.get("pattern"))] = bool(g.get("writable"))
        except external.ExternalVaultError as exc:
            raise serializers.ValidationError({"grants": exc.message}) from None
        if cfg is None:
            raise serializers.ValidationError({"detail": "Déclarez d'abord le coffre."})
        external.grants_of(ws, cfg).exclude(pattern__in=list(clean)).delete()
        for pattern, writable in clean.items():
            VaultGrant.objects.update_or_create(
                workspace=ws, vault=cfg, pattern=pattern, defaults={"writable": writable, "created_by": request.user}
            )
        external.forget()
        record("platform.vault_grants", actor=request.user, workspace=ws, vault=cfg.name, patterns=sorted(clean))
        return Response(
            {"workspace": ws.slug, "grants": [{"pattern": p, "writable": w} for p, w in sorted(clean.items())]}
        )


@extend_schema_view(
    get=extend_schema(operation_id="platform_vaults_grants_detail_retrieve"),
    put=extend_schema(operation_id="platform_vaults_grants_detail_update"),
)
class VaultGrantRowView(VaultGrantsView):
    """Même comportement, pour les adresses « …/grants/<espace>/ » : des identifiants d'opération distincts de ceux de la liste."""


@extend_schema_view(get=extend_schema(operation_id="platform_vaults_detail_retrieve"))
class VaultDetailView(VaultConfigView):
    """Même comportement, pour « …/vaults/<nom>/ » : un identifiant d'opération distinct de celui de la liste."""
