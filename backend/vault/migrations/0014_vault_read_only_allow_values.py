# lint-migrations: allow M3 — table de quelques lignes (les coffres déclarés par un administrateur) ; colonnes avec valeur par défaut
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("vault", "0013_http_none_kind")]

    operations = [
        migrations.AddField(model_name="vaultconfig", name="read_only", field=models.BooleanField(default=False)),
        migrations.AddField(model_name="vaultconfig", name="allow_values", field=models.BooleanField(default=True)),
        migrations.AlterField(
            model_name="vaultconfig",
            name="base_prefix",
            field=models.CharField(blank=True, default="fluxonata", max_length=120),
        ),
    ]
