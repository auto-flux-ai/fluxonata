from django.db import migrations, models


def close_duplicates(apps, schema_editor):
    """Avant la contrainte : s'il existe déjà plusieurs opérations Git actives dans un espace (reste de la course), on garde la plus ancienne."""
    Job = apps.get_model("workflows", "GitJob")
    seen = set()
    for job in Job.objects.filter(status__in=["queued", "running"]).order_by("id"):
        if job.workspace_id in seen:
            Job.objects.filter(pk=job.pk).update(
                status="failed",
                error={"code": "GIT_DUPLICATE", "message": "Doublon écarté lors de la migration.", "next_step": ""},
            )
        seen.add(job.workspace_id)


class Migration(migrations.Migration):
    dependencies = [("workflows", "0020_mcp_tool_usage")]

    operations = [
        migrations.RunPython(close_duplicates, migrations.RunPython.noop),
        migrations.AddConstraint(
            model_name="gitjob",
            constraint=models.UniqueConstraint(
                condition=models.Q(("status__in", ["queued", "running"])),
                fields=("workspace",),
                name="uniq_active_git_job_per_workspace",
            ),
        ),
    ]
