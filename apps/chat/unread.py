"""Messages non lus (D-237, FR-018, SC-005).

Non lu pour un membre : un message (ni ligne d'information, ni message retiré) d'une autre
personne, d'identifiant plus grand que son dernier message lu. Les messages d'avant son
arrivée ne comptent pas (FR-002b) : ``last_read_id`` part du dernier message du groupe.
Le menu et la tuile ne comptent que les groupes actifs ; la liste montre chaque groupe.
"""

from dataclasses import dataclass

from django.db.models import Count, F, Func, OuterRef, Subquery, Sum

from .models import Kind, Membership, Message

MAX_SHOWN = 99


def _unread(user):
    """Messages non lus de cette personne, dans tous ses groupes (une jointure sur ses
    appartenances : le même ``last_read_id`` sert de borne)."""
    return Message.objects.filter(
        kind=Kind.MESSAGE,
        retracted_at__isnull=True,
        group__memberships__user=user,
        id__gt=F("group__memberships__last_read_id"),
    ).exclude(author=user)


def per_group(user, group_ids) -> dict[int, int]:
    """Non-lus de chacun de ces groupes (une requête) ; un groupe sans non-lu est absent."""
    ids = list(group_ids)
    if not ids:
        return {}
    rows = (
        _unread(user)
        .filter(group_id__in=ids)
        .values("group_id")
        .annotate(unread=Count("id"))
        .values_list("group_id", "unread")
    )
    return dict(rows)


def in_menu(user):
    """Non-lus de chacun de ses groupes actifs (``waiting``), pour la pastille du menu et de la
    tuile : la requête, pas encore lue (la cloche en fait la somme avec ses notifications, en une
    lecture par page). Compté groupe par groupe : l'index (groupe, message) saute ce qui est déjà
    lu, au lieu de relire tous les messages à chaque page (D-905)."""
    after = Message.objects.filter(
        kind=Kind.MESSAGE,
        retracted_at__isnull=True,
        group=OuterRef("group"),
        id__gt=OuterRef("last_read_id"),
    ).exclude(author=user)
    count = after.order_by().values(counted=Func(F("id"), function="COUNT"))
    groups = Membership.objects.filter(user=user, group__archived_at__isnull=True).order_by()
    return groups.values(waiting=Subquery(count))


def total(user) -> int:
    """Non-lus de ses groupes actifs (une requête)."""
    return in_menu(user).aggregate(total=Sum("waiting"))["total"] or 0


@dataclass(frozen=True)
class Badge:
    """Pastille rouge : « 99+ » au-delà de 99 ; le texte lu par les lecteurs d'écran le dit."""

    count: int

    @property
    def shown(self) -> str:
        return f"{MAX_SHOWN}+" if self.count > MAX_SHOWN else str(self.count)

    @property
    def unit(self) -> str:
        return "non lu" if self.count == 1 else "non lus"

    def __bool__(self) -> bool:
        return self.count > 0
