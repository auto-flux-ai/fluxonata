"""Structured API errors: {"error": {"code", "message", "details"}}."""

import logging

from django.db import IntegrityError
from psycopg import errors as pg_errors
from rest_framework import exceptions
from rest_framework.response import Response
from rest_framework.views import exception_handler as drf_handler

log = logging.getLogger(__name__)


def _unique_violation(exc: Exception) -> pg_errors.UniqueViolation | None:
    """La violation d'unicité PostgreSQL derrière une IntegrityError, sinon None (clé étrangère, non-nul, contrainte CHECK : ce sont des bugs,
    qui restent des erreurs serveur visibles)."""
    cause = getattr(exc, "__cause__", None)
    return cause if isinstance(exc, IntegrityError) and isinstance(cause, pg_errors.UniqueViolation) else None


def exception_handler(exc, context):
    if violation := _unique_violation(exc):
        # Deux requêtes simultanées ont passé le même contrôle « existe déjà » : la contrainte de base tranche (la donnée reste saine), la
        # perdante reçoit une erreur de conflit au lieu d'un 500. Le nom de la contrainte va au journal, pas au client.
        request = context.get("request")
        log.warning(
            "unique_conflict",
            extra={"constraint": violation.diag.constraint_name, "path": getattr(request, "path", None)},
        )
        return Response(
            {
                "error": {
                    "code": "unique_conflict",
                    "message": "Cet élément existe déjà (peut-être créé au même moment par une autre requête).",
                    "details": None,
                }
            },
            status=409,
        )
    response = drf_handler(exc, context)
    if response is None:
        return None
    code = getattr(exc, "default_code", "error")
    if isinstance(exc, exceptions.APIException) and not isinstance(exc, exceptions.ValidationError):
        code = (
            getattr(getattr(exc, "detail", None), "code", None) or code
        )  # an explicit code (e.g. password_change_required)
    if isinstance(exc, exceptions.ValidationError):
        message, details = "Les données envoyées sont invalides.", response.data
    elif isinstance(getattr(exc, "detail", None), dict):
        message, details = str(exc.detail.get("message", "Erreur.")), exc.detail
    else:
        message = str(getattr(exc, "detail", exc))
        details = None
    response.data = {"error": {"code": code, "message": message, "details": details}}
    return response
