from django.conf import settings
from django.db import models


class Package(models.Model):
    workspace = models.ForeignKey("tenancy.Workspace", on_delete=models.CASCADE, related_name="packages")
    slug = models.SlugField()
    name = models.CharField(max_length=160)
    description = models.TextField(blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["workspace", "slug"], name="uniq_package_slug")]


class PackageVersion(models.Model):
    """Immutable record of an exported/imported archive (kept in the artifact store)."""

    package = models.ForeignKey(Package, on_delete=models.CASCADE, related_name="versions")
    version = models.CharField(max_length=32)
    manifest = models.JSONField()
    checksum = models.CharField(max_length=71)
    archive_key = models.CharField(max_length=200)
    origin = models.CharField(max_length=10, default="export")  # export | import
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["package", "version"], name="uniq_package_version")]

    def save(self, *args, **kwargs):
        if self.pk:
            raise PermissionError("PackageVersion is immutable")
        super().save(*args, **kwargs)


class TrustedKey(models.Model):
    """Public key of a package publisher that this workspace trusts."""

    workspace = models.ForeignKey("tenancy.Workspace", on_delete=models.CASCADE, related_name="trusted_keys")
    name = models.CharField(max_length=120)
    public_key = models.CharField(max_length=100)
    key_id = models.CharField(max_length=32)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["workspace", "public_key"], name="uniq_trusted_key")]


class DeployTarget(models.Model):
    """Un serveur vers lequel cette plate-forme peut envoyer un workflow (ADR 0042). Réglé dans Plate-forme → Publication ;
    le jeton d'API du serveur distant est chiffré et ne ressort jamais."""

    PURPOSE = "deploy-target"

    name = models.CharField(max_length=60, unique=True)
    base_url = models.CharField(max_length=300)
    remote_workspace = models.SlugField()
    key_id = models.CharField(max_length=32, blank=True)
    token_ciphertext = models.TextField(blank=True)
    enabled = models.BooleanField(default=True)
    last_test_ok = models.BooleanField(null=True)
    last_test_at = models.DateTimeField(null=True)
    last_test_message = models.CharField(max_length=300, blank=True)
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")

    def set_token(self, plaintext: str) -> None:
        from vault import crypto

        self.key_id, self.token_ciphertext = crypto.encrypt(plaintext, self.PURPOSE)

    def token(self) -> str:
        from vault import crypto

        return crypto.decrypt(self.token_ciphertext, self.PURPOSE)


class PublicationRequest(models.Model):
    """Un workflow reçu d'un autre serveur, en attente de l'approbation d'un administrateur de l'espace (ADR 0042)."""

    class Status(models.TextChoices):
        PENDING = "pending", "En attente"
        APPLIED = "applied", "Appliquée"
        REJECTED = "rejected", "Refusée"
        FAILED = "failed", "Échec"

    workspace = models.ForeignKey("tenancy.Workspace", on_delete=models.CASCADE, related_name="publication_requests")
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    source = models.CharField(max_length=120, blank=True)
    workflow_slug = models.CharField(max_length=80)
    workflow_version = models.CharField(max_length=32)
    package_slug = models.CharField(max_length=60)
    package_version = models.CharField(max_length=32)
    archive_key = models.CharField(max_length=200)
    checksum = models.CharField(max_length=71)
    report = models.JSONField(default=dict)
    requires = models.JSONField(default=dict)
    note = models.CharField(max_length=300, blank=True)
    submitted_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    decided_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    decided_at = models.DateTimeField(null=True)
