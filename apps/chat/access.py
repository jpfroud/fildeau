"""Qui entre dans un groupe (FR-020, SC-002) : contrôlé par le serveur dans chaque vue.

- Lire un groupe (conversation, rafraîchissement, envoi, fichiers, retrait, notifications
  coupées) : ses membres seulement, Direction comprise ; groupe inconnu : 404, non-membre : 403.
- Page des membres : ses membres et la Direction (FR-002a).
- Gérer (renommer, ajouter, retirer) : un membre du bureau du groupe, ou la Direction (FR-002) ;
  jamais un technicien (FR-003).

Ce module est, avec ``notify``, la seule porte des notifications vers les groupes
(tests/test_boundaries.py) : la cloche n'affiche le nom d'un groupe qu'à ses membres (FR-014,
``member_group_names``) et compte la pastille du menu avec ses notifications (``menu_unread``,
``menu_badge``).
"""

from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404

from . import unread
from .models import Group, Membership


def group_or_404(group_id) -> Group:
    return get_object_or_404(Group, pk=group_id)


def membership_of(user, group) -> Membership | None:
    if not user.is_authenticated:
        return None
    return Membership.objects.filter(group=group, user=user).first()


def membership_or_403(user, group_id) -> Membership:
    """L'appartenance de cette personne au groupe ; 404 si le groupe n'existe pas, 403 si elle
    n'en est pas membre (Direction comprise)."""
    group = group_or_404(group_id)
    membership = membership_of(user, group)
    if membership is None or not user.is_active:
        raise PermissionDenied
    membership.group = group
    membership.user = user
    return membership


def can_manage(user, membership: Membership | None) -> bool:
    """Un membre du bureau du groupe, ou la Direction pour tout groupe."""
    if not user.is_authenticated or not user.is_active:
        return False
    return user.allows("direction") or (membership is not None and user.allows("office"))


def can_see_members(user, membership: Membership | None) -> bool:
    """Les membres du groupe, et la Direction pour tout groupe (FR-002a, FR-020)."""
    if not user.is_authenticated or not user.is_active:
        return False
    return membership is not None or user.allows("direction")


def menu_unread(user):
    """Messages non lus de la pastille « Groupes de discussion » (menu et tuile, FR-018) : la
    requête, que la cloche additionne avec la sienne en une seule lecture par page (D-042)."""
    return unread.in_menu(user)


def menu_badge(count: int) -> unread.Badge:
    return unread.Badge(count)


def member_group_names(user, group_ids) -> dict[int, str]:
    """Parmi ces groupes, ceux dont la personne est membre, avec leur nom (une lecture)."""
    ids = {group_id for group_id in group_ids if group_id is not None}
    if not ids or not user.is_authenticated:
        return {}
    rows = Membership.objects.filter(user=user, group_id__in=ids).values_list(
        "group_id", "group__name"
    )
    return dict(rows)
