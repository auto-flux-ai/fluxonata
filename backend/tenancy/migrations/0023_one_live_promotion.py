from django.db import migrations, models


def reject_duplicates(apps, schema_editor):
    """Avant la contrainte : pour une même version et un même environnement, on garde une promotion vivante (l'approuvée d'abord, puis la plus
    ancienne) et on refuse les autres, ce qui ne change aucun droit : une approbation de plus ne donnait rien de plus."""
    Promotion = apps.get_model("tenancy", "Promotion")
    kept = set()
    live = Promotion.objects.filter(status__in=["requested", "approved"]).order_by("id")
    for promo in sorted(live, key=lambda p: (p.status != "approved", p.id)):
        key = (promo.workflow_version_id, promo.environment_id)
        if key in kept:
            Promotion.objects.filter(pk=promo.pk).update(status="rejected", comment="Doublon écarté lors de la migration.")
        kept.add(key)


class Migration(migrations.Migration):
    dependencies = [("tenancy", "0022_platform_option")]

    operations = [
        migrations.RunPython(reject_duplicates, migrations.RunPython.noop),
        migrations.AddConstraint(
            model_name="promotion",
            constraint=models.UniqueConstraint(
                condition=models.Q(("status__in", ["requested", "approved"])),
                fields=("workflow_version", "environment"),
                name="uniq_live_promotion_per_version_env",
            ),
        ),
    ]
