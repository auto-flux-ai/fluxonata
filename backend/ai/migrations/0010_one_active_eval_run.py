from django.db import migrations, models


def close_duplicates(apps, schema_editor):
    """Avant la contrainte : s'il existe déjà plusieurs évaluations actives dans un espace (reste de la course), on garde la plus ancienne."""
    Run = apps.get_model("ai", "AiEvalRun")
    seen = set()
    for run in Run.objects.filter(status__in=["queued", "running"]).order_by("id"):
        if run.workspace_id in seen:
            Run.objects.filter(pk=run.pk).update(status="failed", error="Doublon écarté lors de la migration.")
        seen.add(run.workspace_id)


class Migration(migrations.Migration):
    dependencies = [("ai", "0009_proposed_status")]

    operations = [
        migrations.RunPython(close_duplicates, migrations.RunPython.noop),
        migrations.AddConstraint(
            model_name="aievalrun",
            constraint=models.UniqueConstraint(
                condition=models.Q(("status__in", ["queued", "running"])),
                fields=("workspace",),
                name="uniq_active_eval_run_per_workspace",
            ),
        ),
    ]
