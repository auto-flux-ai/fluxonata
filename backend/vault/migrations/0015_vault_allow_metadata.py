# lint-migrations: allow M3 — table de quelques lignes (les coffres déclarés par un administrateur) ; colonne avec valeur par défaut
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("vault", "0014_vault_read_only_allow_values")]

    operations = [
        migrations.AddField(model_name="vaultconfig", name="allow_metadata", field=models.BooleanField(default=True)),
    ]
