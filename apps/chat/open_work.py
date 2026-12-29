"""Groupes de discussion d'une personne qui change de rôle ou qui part (lot L6, D-549, FR-031).

Un membre lit tous les messages de ses groupes, quel que soit son rôle : la Direction décide,
groupe par groupe, lesquels concernent encore ce compte. Les autres membres l'y aident ; un groupe
dont tous les autres membres ont un droit que ce compte n'a pas vient d'abord.
"""

from django.urls import reverse

from apps.accounts.models import Role
from apps.accounts.open_work import Group, Item, Removal
from apps.core.templatetags.texts import unbroken
from apps.interventions.colors import short_name

from .models import Membership

OFFICE = {Role.DIRECTION, Role.BUREAU}


def _right_of_the_others(account, others) -> str:
    """« de la direction » ou « du bureau » : ce que tous les autres membres sont, et pas lui."""
    found = {person.role for person in others}
    if found == {Role.DIRECTION} and account.role != Role.DIRECTION:
        return "de la direction"
    if found and found <= OFFICE and account.role not in OFFICE:
        return "du bureau"
    return ""


def _members(others, right: str) -> str:
    """« Avec Basile B. et Dana D., tous du bureau »."""
    if not others:
        return "Seul membre"
    names = sorted((short_name(person) for person in others), key=str.casefold)
    names = [name.replace(" ", "\u00a0") for name in names]  # « E. » jamais seul à la ligne
    text = " et ".join(filter(None, [", ".join(names[:-1]), names[-1]]))
    if right:
        text += f", {'tous ' if len(names) > 1 else ''}{right}"
    return f"Avec {text}"


def _row(account, membership) -> tuple[tuple, Item]:
    """Une ligne et sa place : les groupes réservés d'abord, les archivés à la fin."""
    group = membership.group
    others = [
        other.user
        for other in group.memberships.all()
        if other.user_id != account.pk and other.user.still_here()
    ]
    right = _right_of_the_others(account, others)
    detail = _members(others, right)
    if not group.is_active:
        detail = f"Archivé, {detail[0].lower()}{detail[1:]}"
    what = unbroken(f"du groupe « {group.name} »")
    question = f"Retirer {account.display_name} {what} ? Cette personne ne verra plus ses messages."
    item = Item(
        group.name,
        reverse("chat:members", args=[group.pk]),
        detail,
        Removal(reverse("chat:take_out", args=[group.pk, account.pk]), what, unbroken(question)),
    )
    return (not group.is_active, not right, group.name.casefold()), item


def discussion_groups(account) -> Group:
    """Les groupes dont ce compte est membre, archivés compris : deux lectures en tout."""
    memberships = Membership.objects.filter(user=account).select_related("group")
    rows = [
        _row(account, membership)
        for membership in memberships.prefetch_related("group__memberships__user")
    ]
    items = tuple(item for _, item in sorted(rows, key=lambda row: row[0]))
    their = "ses" if len(items) == 1 else "leurs"
    return Group(
        "groupes",
        "i-chat",
        len(items),
        "groupe de discussion",
        "groupes de discussion",
        items,
        f"Tant que ce compte est actif, il lit tous {their} messages."
        if account.still_here()
        else f"Réactivé, ce compte lirait de nouveau {their} messages.",
        reads=True,
    )
