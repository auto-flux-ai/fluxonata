"""Le propriétaire d'un déclencheur (webhook, formulaire public, sondage, flux) peut-il encore lancer ce workflow ? (audit Z2-F3)

Contrôle refait à chaque tir : compte actif, droit de lancer dans l'espace, et droit sur le dossier du workflow (partage de dossiers)."""

from tenancy.models import Membership
from tenancy.permissions import ROLE_PERMISSIONS, RUN
from workflows import access


def owner_may_run(owner, workspace, workflow) -> bool:
    if owner is None or not owner.is_active:
        return False
    member = Membership.objects.filter(user=owner, workspace=workspace).first()
    if member is None or RUN not in ROLE_PERMISSIONS[member.role]:
        return False
    return access.Rules(owner, workspace).allows(workflow.folder, RUN)
