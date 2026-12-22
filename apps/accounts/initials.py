"""La pastille de chaque compte, la même sur toutes les pages (spec 002, FR-011 ; D-547)."""

from apps.core.initials import distinct_initials

from .models import User


def team_initials() -> dict[int, str]:
    """Initiales de chaque compte, distinctes de toutes les autres, en une lecture.

    Tous les comptes, désactivés et sous-traitants compris : calculées pour les seules personnes
    d'une page, elles changeaient de l'une à l'autre (« DT » dans une liste, « DT2 » au planning).
    """
    return distinct_initials(User.objects.only("username", "first_name", "last_name"))
