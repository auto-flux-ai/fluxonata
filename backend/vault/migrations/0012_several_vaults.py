# lint-migrations: allow M3 — table de quelques lignes (les autorisations de coffre, saisies à la main par un administrateur)
import django.db.models.deletion
from django.db import migrations, models


def name_the_principal(apps, schema_editor):
    """The vault declared before several could coexist keeps its place (pk=1) under the name « principal »; its grants now point at it."""
    Config = apps.get_model("vault", "VaultConfig")
    Grant = apps.get_model("vault", "VaultGrant")
    principal = Config.objects.filter(pk=1).first()
    if principal is not None:
        Grant.objects.filter(vault__isnull=True).update(vault=principal)


class Migration(migrations.Migration):
    dependencies = [("vault", "0011_ssh_kind")]

    operations = [
        migrations.AddField(
            model_name="vaultconfig",
            name="name",
            field=models.SlugField(default="principal", max_length=60, unique=True),
        ),
        migrations.AddField(
            model_name="vaultgrant",
            name="vault",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.CASCADE,
                related_name="grants",
                to="vault.vaultconfig",
            ),
        ),
        migrations.RunPython(name_the_principal, migrations.RunPython.noop),
        migrations.RemoveConstraint(model_name="vaultgrant", name="uniq_vault_grant"),
        migrations.AddConstraint(
            model_name="vaultgrant",
            constraint=models.UniqueConstraint(fields=("workspace", "vault", "pattern"), name="uniq_vault_grant_per_vault"),
        ),
    ]
