"""Crée (ou remet à jour) le compte PostgreSQL de l'application, sans droit d'administration (audit Z1-F5, Z4-F07).

Le compte propriétaire (`ORCH_DB_USER`) sert aux migrations seulement. L'API, l'orchestrateur et les workers se connectent avec
`ORCH_DB_APP_USER` : il lit et écrit les données, mais ne peut ni créer ou modifier des tables, ni supprimer un événement d'audit, ni en réécrire
le contenu (seules les colonnes `actor_id` et `workspace_id` restent modifiables : la suppression d'une personne ou d'un espace les remet à vide).

Idempotent : à lancer après chaque `migrate` (le service `migrate` de la pile de production le fait). Sans `ORCH_DB_APP_PASSWORD`, ne fait rien."""

import os

from django.core.management.base import BaseCommand
from django.db import connection
from psycopg import sql

AUDIT_TABLE = "audit_auditevent"


class Command(BaseCommand):
    help = "Crée le compte PostgreSQL de l'application (droits de lecture et d'écriture seulement) et lui accorde l'accès aux tables."

    def handle(self, *args, **options):
        user = os.environ.get("ORCH_DB_APP_USER", "fluxonata_app")
        password = os.environ.get("ORCH_DB_APP_PASSWORD", "")
        if not password:
            self.stdout.write(
                "ORCH_DB_APP_PASSWORD absent : compte d'application non géré (le compte propriétaire sert à tout)."
            )
            return
        if user == connection.settings_dict["USER"]:
            self.stderr.write("Le compte de l'application doit différer du compte propriétaire.")
            raise SystemExit(1)
        grant_app_role(user, password, connection.settings_dict["NAME"])
        self.stdout.write(f"Compte « {user} » prêt (lecture et écriture, sans droit d'administration).")


def grant_app_role(user: str, password: str, database: str) -> None:
    who, db = sql.Identifier(user), sql.Identifier(database)
    with connection.cursor() as cur:
        cur.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", [user])
        verb = "ALTER" if cur.fetchone() else "CREATE"
        cur.execute(
            sql.SQL(
                f"{verb} ROLE {{who}} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS PASSWORD {{pw}}"
            ).format(who=who, pw=sql.Literal(password))
        )
        steps = [
            "GRANT CONNECT ON DATABASE {db} TO {who}",
            "GRANT USAGE ON SCHEMA public TO {who}",
            "REVOKE CREATE ON SCHEMA public FROM {who}",
            "GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO {who}",
            "GRANT USAGE, SELECT, UPDATE ON ALL SEQUENCES IN SCHEMA public TO {who}",
            # les tables et séquences créées plus tard par les migrations (compte propriétaire) lui sont ouvertes de la même façon
            "ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO {who}",
            "ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT USAGE, SELECT, UPDATE ON SEQUENCES TO {who}",
            # journal d'audit : ajout seulement ; aucune suppression, aucune réécriture hors des deux liens remis à vide
            "REVOKE UPDATE, DELETE, TRUNCATE ON {audit} FROM {who}",
            "GRANT UPDATE (actor_id, workspace_id) ON {audit} TO {who}",
        ]
        for step in steps:
            cur.execute(sql.SQL(step).format(db=db, who=who, audit=sql.Identifier(AUDIT_TABLE)))
