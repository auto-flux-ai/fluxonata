"""Groupes d'approbation : qui peut décider une étape d'approbation d'un workflow.

Un groupe d'approbation est un groupe d'utilisateurs de l'espace (`UserGroup`). Il RESTREINT, il n'élargit jamais : pour décider,
il faut être membre du groupe ET avoir un rôle qui permet d'approuver dans l'espace."""

from .models import Membership, UserGroup
from .permissions import APPROVE, ROLE_PERMISSIONS


def find(workspace, name) -> UserGroup | None:
    if not isinstance(name, str) or not name.strip():
        return None
    return UserGroup.objects.filter(workspace=workspace, name=name.strip()).first()


def eligible_usernames(group: UserGroup) -> list[str]:
    """Les membres du groupe qui ont aussi, dans l'espace, un rôle qui permet d'approuver."""
    roles = {
        m.user.username: m.role
        for m in Membership.objects.filter(workspace=group.workspace, user__in=group.members.all()).select_related(
            "user"
        )
    }
    return sorted(name for name, role in roles.items() if APPROVE in ROLE_PERMISSIONS[role])


def may_decide(user, group_name: str, group: UserGroup | None) -> bool:
    """`group_name` vide : demande sans groupe (versions publiées avant les groupes d'approbation), la règle d'origine s'applique.
    Groupe nommé mais supprimé : personne ne décide (une demande ne s'ouvre pas à tous parce qu'un groupe a disparu)."""
    if not group_name:
        return True
    return group is not None and any(
        m.pk == user.pk for m in group.members.all()
    )  # `all()` profite d'un prefetch (listes)


def ensure_default_group(workspace, name: str = "approbateurs") -> UserGroup:
    """Pour les jeux de données de démonstration : un groupe qui réunit les membres de l'espace pouvant approuver (créé s'il manque,
    complété sans retirer personne)."""
    group, _ = UserGroup.objects.get_or_create(workspace=workspace, name=name)
    people = [
        m.user
        for m in Membership.objects.filter(workspace=workspace).select_related("user")
        if APPROVE in ROLE_PERMISSIONS[m.role]
    ]
    group.members.add(*people)
    return group
