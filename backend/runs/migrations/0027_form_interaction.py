import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ("runs", "0026_mail_outbox_html"),
    ]

    operations = [
        migrations.CreateModel(
            name="FormInteraction",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("node_id", models.CharField(max_length=64)),
                ("turn", models.PositiveIntegerField()),
                ("title", models.CharField(blank=True, max_length=200)),
                ("intro", models.TextField(blank=True)),
                ("definition", models.JSONField()),
                ("prefill", models.JSONField(blank=True, default=dict)),
                ("answers", models.JSONField(blank=True, null=True)),
                (
                    "status",
                    models.CharField(
                        choices=[
                            ("pending", "En attente de réponse"),
                            ("answered", "Répondue"),
                            ("superseded", "Remplacée (retour en arrière)"),
                        ],
                        db_index=True,
                        default="pending",
                        max_length=10,
                    ),
                ),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("answered_at", models.DateTimeField(blank=True, null=True)),
                (
                    "answered_by",
                    models.ForeignKey(
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="+",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "run",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE, related_name="interactions", to="runs.workflowrun"
                    ),
                ),
                (
                    "step_run",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="+",
                        to="runs.steprun",
                    ),
                ),
            ],
            options={"ordering": ["turn"]},
        ),
        migrations.AddConstraint(
            model_name="forminteraction",
            constraint=models.UniqueConstraint(fields=("run", "turn"), name="uniq_interaction_turn"),
        ),
    ]
