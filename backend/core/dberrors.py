"""Lecture des erreurs de base de données, partagée par les vues et le gestionnaire d'erreurs de l'API."""

from django.db import IntegrityError
from psycopg import errors as pg_errors


def unique_violation(exc: Exception) -> pg_errors.UniqueViolation | None:
    """La violation d'unicité PostgreSQL derrière une IntegrityError, sinon None (clé étrangère, non-nul, contrainte CHECK : ce sont des bugs,
    qui restent des erreurs serveur visibles)."""
    cause = getattr(exc, "__cause__", None)
    return cause if isinstance(exc, IntegrityError) and isinstance(cause, pg_errors.UniqueViolation) else None
