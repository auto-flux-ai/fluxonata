"""Combien de temps un workflow a attendu une décision d'approbation (lu par l'API des exécutions et par l'outil MCP `get_run`)."""

from typing import Any

from django.utils import timezone

from .models import Approval


def approval_wait(ap: Approval) -> dict[str, Any]:
    """Attente d'une approbation : demande, décision (si prise) et durée en secondes (la décision, ou l'instant présent)."""
    end = ap.decided_at or timezone.now()
    return {
        "status": ap.status,
        "requested_at": ap.created_at,
        "decided_at": ap.decided_at,
        "decided_by": ap.decided_by.username if ap.decided_by else None,
        "seconds": max(0, int((end - ap.created_at).total_seconds())),
    }
