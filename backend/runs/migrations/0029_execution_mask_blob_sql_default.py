"""Garantit le défaut SQL de ``Execution.mask_blob`` sur toute base, quelle que soit la version de 0028 qu'elle a appliquée.

La première version publiée de 0028 ajoutait la colonne avec ``default=""`` seulement : Django retire alors le défaut SQL, et un
ancien code qui écrit une exécution pendant une mise à niveau échoue sur ``NOT NULL``. La version corrigée de 0028 porte
``db_default``, mais une base qui avait déjà appliqué l'ancienne n'est pas modifiée par ce changement de fichier.

Cette migration est idempotente (``SET DEFAULT`` répété sans effet) et ne change pas l'état Django, déjà à jour par 0028.
"""

from django.db import migrations

SET_DEFAULT = "ALTER TABLE runs_execution ALTER COLUMN mask_blob SET DEFAULT ''"


class Migration(migrations.Migration):
    dependencies = [
        ("runs", "0028_execution_mask_blob"),
    ]

    operations = [
        migrations.RunSQL(SET_DEFAULT, reverse_sql=migrations.RunSQL.noop),
    ]
