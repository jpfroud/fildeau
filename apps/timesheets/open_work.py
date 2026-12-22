"""Semaines d'heures d'une personne qui part, pas encore validées (lot L6, spec 010, FR-040,
D-540).

Une semaine ne se valide plus une fois le compte désactivé, et ses journées de base ne comptent
plus (spec 015, FR-013 et cas limites) : la confirmation le dit avant. Les semaines vont de la
création du compte (personne n'a à valider onze ans de semaines d'un employé déjà là avant
Fildeau) à la semaine en cours ; celles d'avant l'entrée ou d'après le départ ne sont pas à
valider, comme dans les pages des heures (``days.Employment.outside``, D-611).
"""

from datetime import timedelta

from django.urls import reverse
from django.utils import timezone

from apps.accounts.open_work import Group, Item
from apps.interventions.planning import monday_of

from . import days
from .guard import week_span
from .models import WeekValidation

# Au-delà, le nombre suffit : la plus ancienne se règle d'abord.
SHOWN = 12
WEEK = timedelta(days=7)


def _advice(account, mondays, today) -> str:
    one = len(mondays) == 1
    if account.is_active:
        text = (
            f"À valider avant : une fois le compte désactivé, {'ses' if one else 'leurs'} "
            "journées de base ne comptent plus."
        )
    else:
        text = f"Réactivez le compte pour {'la' if one else 'les'} valider."
    current = monday_of(today)
    if mondays[-1] == current:
        text += f" Celle en cours se valide dès le lundi {current + WEEK:%d.%m.%Y}."
    return text


def weeks(account) -> Group | None:
    """Ses semaines sans validation active, la plus ancienne d'abord (deux requêtes)."""
    if not account.is_field_worker:
        return None
    today = timezone.localdate()
    first, last = monday_of(timezone.localdate(account.date_joined)), monday_of(today)
    employment = days.employment(account)
    validated = set(
        WeekValidation.objects.filter(
            worker=account, monday__gte=first, monday__lte=last, reopened_at__isnull=True
        ).values_list("monday", flat=True)
    )
    count = (last - first).days // 7 + 1
    mondays = [
        monday
        for monday in (first + number * WEEK for number in range(max(count, 0)))
        if monday not in validated and not employment.outside(monday)
    ]
    if not mondays:
        return None
    page = reverse("timesheets:person", args=[account.pk])
    return Group(
        "heures",
        "i-clock",
        len(mondays),
        "semaine d'heures pas encore validée",
        "semaines d'heures pas encore validées",
        tuple(
            Item(f"Semaine {week_span(monday)}", f"{page}?semaine={monday:%Y-%m-%d}")
            for monday in mondays[:SHOWN]
        ),
        _advice(account, mondays, today),
    )
