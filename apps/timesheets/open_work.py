"""Semaines d'heures d'une personne qui part, pas encore validées (lot L6, spec 010, FR-040,
D-540, revue par D-647).

Ses journées de base comptent jusqu'à son dernier jour, même une fois le compte désactivé, et ses
semaines jusqu'à ce jour se valident sans le rouvrir (spec 015, FR-013, FR-015, FR-016, recette
R48). Les semaines vont de la création du compte à la semaine en cours, avec celles d'avant le
compte où la personne a des heures depuis son entrée ; celles d'avant l'entrée ou d'après le
départ ne sont pas à valider, comme dans les pages des heures (``days.Employment.outside``, D-611).
"""

from datetime import date, timedelta

from django.urls import reverse
from django.utils import timezone

from apps.accounts.open_work import Group, Item
from apps.interventions.models import TimeEntry
from apps.interventions.planning import monday_of

from . import days
from .guard import week_span
from .models import CorrectionRequest, Overtime, RequestStatus, WeekValidation

# Au-delà, le nombre suffit : la plus ancienne se règle d'abord.
SHOWN = 12
WEEK = timedelta(days=7)


def _advice(account, mondays, employment: days.Employment, today: date) -> str:
    verb = "Elle se valide" if len(mondays) == 1 else "Elles se valident"
    if not account.is_active:
        return (
            f"{verb} sans rouvrir le compte : ses journées de base comptent jusqu'à son dernier "
            f"jour, le {employment.last:%d.%m.%Y}."
        )
    text = f"{verb} aussi après le départ : ses journées de base comptent jusqu'à son dernier jour."
    current = monday_of(today)
    if mondays[-1] == current:
        text += (
            f" Celle en cours se valide dès le lundi {current + WEEK:%d.%m.%Y}, ou dès son départ."
        )
    return text


def _earlier_weeks(account, first: date, before: date) -> set[date]:
    """Semaines d'avant la création du compte où elle a des heures, depuis son entrée (R48-2)."""
    found = set()
    for rows in (
        TimeEntry.objects.filter(worker=account, removed_at__isnull=True),
        Overtime.objects.filter(worker=account),
    ):
        days_worked = rows.filter(day__gte=first, day__lt=before).values_list("day", flat=True)
        found.update(monday_of(day) for day in days_worked.distinct())
    return found


def weeks(account) -> Group | None:
    """Ses semaines sans validation active, la plus ancienne d'abord."""
    if not account.is_field_worker:
        return None
    today = timezone.localdate()
    employment = days.employment(account)
    created = monday_of(timezone.localdate(account.date_joined))
    count = (monday_of(today) - created).days // 7 + 1
    candidates = {created + number * WEEK for number in range(max(count, 0))}
    if employment.first < created:
        candidates |= _earlier_weeks(account, employment.first, created)
    validated = set(
        WeekValidation.objects.filter(
            worker=account, monday__in=candidates, reopened_at__isnull=True
        ).values_list("monday", flat=True)
    )
    mondays = sorted(
        monday
        for monday in candidates
        if monday not in validated and not employment.outside(monday)
    )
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
        _advice(account, mondays, employment, today),
    )


def corrections(account) -> Group:
    """Ses demandes de correction en attente, la plus ancienne d'abord (une requête). Recette
    R48-3 (D-652) : la Direction y répond avant son départ, sinon personne ne le ferait."""
    rows = CorrectionRequest.objects.filter(worker=account, status=RequestStatus.PENDING).order_by(
        "day", "pk"
    )
    items = tuple(
        Item(
            f"Demande de correction du {row.day:%d.%m.%Y}",
            reverse("timesheets:request_answer", args=[row.pk]),
            row.message,
        )
        for row in rows
    )
    return Group(
        "corrections",
        "i-edit",
        len(items),
        "demande de correction en attente",
        "demandes de correction en attente",
        items,
    )
