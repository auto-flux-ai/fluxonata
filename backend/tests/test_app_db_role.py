"""Compte PostgreSQL de l'application sans droit d'administration (audit Z1-F5, Z4-F07)."""

import psycopg
import pytest
from django.core.management import call_command
from django.db import connection

from audit.models import AuditEvent

ROLE = "flx_app_test"


def as_app(password="pw-app-test-123"):
    d = connection.settings_dict
    return psycopg.connect(
        host=d["HOST"], port=d["PORT"], dbname=d["NAME"], user=ROLE, password=password, autocommit=True
    )


@pytest.fixture
def app_role(monkeypatch):
    monkeypatch.setenv("ORCH_DB_APP_USER", ROLE)
    monkeypatch.setenv("ORCH_DB_APP_PASSWORD", "pw-app-test-123")
    yield
    with connection.cursor() as cur:
        cur.execute(f"DROP OWNED BY {ROLE}")
        cur.execute(f"DROP ROLE IF EXISTS {ROLE}")


@pytest.mark.django_db(transaction=True)
def test_the_app_role_reads_and_writes_data_but_cannot_change_the_schema_nor_the_audit_trail(app_role):
    AuditEvent.objects.create(action="essai", actor_label="x")
    call_command("ensure_app_role")
    call_command("ensure_app_role")  # idempotent
    with as_app() as db, db.cursor() as cur:
        cur.execute("SELECT count(*) FROM tenancy_workspace")  # lecture : autorisée
        cur.execute(
            "INSERT INTO audit_auditevent (created_at, actor_label, action, target_type, target_id, data) VALUES (now(), 'a', 'x', '', '', '{}')"
        )
        cur.execute("UPDATE audit_auditevent SET actor_id = NULL, workspace_id = NULL")  # liens remis à vide : autorisé
        for forbidden in (
            "CREATE TABLE intrus (a int)",
            "ALTER TABLE tenancy_workspace ADD COLUMN x int",
            "DROP TABLE tenancy_workspace",
            "DELETE FROM audit_auditevent",
            "UPDATE audit_auditevent SET action = 'efface'",
            "TRUNCATE audit_auditevent",
            "CREATE ROLE intrus2",
        ):
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                cur.execute(forbidden)
        cur.execute("SELECT rolsuper, rolcreaterole, rolcreatedb FROM pg_roles WHERE rolname = current_user")
        assert cur.fetchone() == (False, False, False)


@pytest.mark.django_db(transaction=True)
def test_without_a_password_nothing_is_created(monkeypatch, capsys):
    monkeypatch.setenv("ORCH_DB_APP_USER", ROLE)
    monkeypatch.delenv("ORCH_DB_APP_PASSWORD", raising=False)
    call_command("ensure_app_role")
    with connection.cursor() as cur:
        cur.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", [ROLE])
        assert cur.fetchone() is None
