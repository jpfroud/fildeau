"""Tableau « Heures par mois » (US3, FR-006, data-model.md « Tableau Heures par mois »).

Une ligne par personne suivie qui a des heures dans le mois choisi, puis une ligne de total.
Les chiffres sont ceux de la carte du mois de la personne (lot F6) : les mêmes journées
(``days.read``, lues pour toutes les personnes d'un coup) et la même somme (``rules.totals``).
Une semaine à cheval sur deux mois compte dans les deux ; ses heures, jour par jour, dans le
mois de chaque jour. Mois futur ou mal écrit : le mois en cours.
"""

from datetime import date, timedelta

from django import forms
from django.contrib.auth import get_user_model
from django.db.models import Q
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import here_q
from apps.core.search import fold
from apps.interventions.models import TimeEntry
from apps.interventions.planning import monday_of
from apps.timesheets import days, rules
from apps.timesheets.models import Overtime
from apps.timesheets.pages import MONTHS

from ..columns import Column, Link, Table
from ..forms import FilterForm

NOUN = ("personne", "personnes")
MONTHS_BACK = 24  # le mois en cours et les 23 précédents
TABLE = Table(
    slug="heures",
    title="Heures par mois",
    columns=(
        Column("person", "Personne", "link"),
        Column("worked", "Heures effectuées", "minutes"),
        Column("extra", "Heures supplémentaires", "minutes", short_label="Suppl."),  # décision 23
        Column("weeks", "Semaines validées"),
    ),
    sort="person",
    order="asc",
    empty="Aucune heure ce mois-là pour ces filtres.",
    nothing="Aucune heure saisie pour l'instant.",
    start=("timesheets:week", "Heures de la semaine"),
    cards=False,  # un tableau de chiffres, à toute taille (relecture de l'iPad, 22.12.2026)
)
TOTAL = "Total"


def months(today: date) -> list[tuple[str, str]]:
    """Mois proposés, le mois en cours d'abord : (« 2026-12 », « Décembre 2026 »)."""
    found, first = [], today.replace(day=1)
    for _ in range(MONTHS_BACK):
        found.append((f"{first:%Y-%m}", f"{MONTHS[first.month - 1].capitalize()} {first.year}"))
        first = (first - timedelta(days=1)).replace(day=1)
    return found


class Filters(FilterForm):
    search_help = "Nom ou prénom de la personne."
    mois = forms.ChoiceField(label="Mois", required=False)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Un mois futur ou mal écrit n'est pas un choix : le filtre garde le mois en cours.
        choices = months(timezone.localdate())
        self.fields["mois"].choices = choices
        self.fields["mois"].initial = choices[0][0]

    def clean_mois(self) -> str:
        """« ?mois= » vide : le mois en cours aussi."""
        return self.cleaned_data["mois"] or self.fields["mois"].initial


def period(filters: dict) -> tuple[str, str]:
    """Le mois choisi, dans le nom du fichier et sur l'onglet de la feuille, puisque le fichier
    part à la paie (recette R44-11, D-654) : « 2026-12-equipe », « Heures décembre 2026 »."""
    first = date.fromisoformat(f"{filters['mois']}-01")
    return f"{first:%Y-%m}-equipe", f"Heures {MONTHS[first.month - 1]} {first.year}"


def _workers(model, **days_):
    return model.objects.filter(removed_at__isnull=True, **days_).order_by().values("worker")


def people(first: date, last: date) -> list:
    """Personnes suivies, et celles qui ont des heures saisies ce mois-là."""
    # Deux listes séparées : jointes ensemble, les heures se multiplient par les heures en plus.
    entered = Q(pk__in=_workers(TimeEntry, day__range=(first, last)))
    noted = Q(pk__in=_workers(Overtime, day__range=(first, last)))
    # Un employé archivé compte jusqu'à son dernier jour, même sans heure saisie (D-868).
    tracked = Q(is_field_worker=True) & (here_q() | Q(last_day__gte=first))
    return list(get_user_model().objects.filter(tracked | entered | noted))


def _weeks(sheet, person_id: int, first: date, last: date) -> tuple[int, int]:
    """(semaines validées, semaines du mois qui ont des heures dans ce mois)."""
    validated = counted = 0
    monday = monday_of(first)
    while monday <= last:
        part = sheet.span(person_id, max(monday, first), min(monday + timedelta(days=6), last))
        if sum(day.total for day in part) > 0:
            counted += 1
            validated += sheet.validation(person_id, monday) is not None
        monday += timedelta(days=7)
    return validated, counted


def rows(user, filters: dict, today: date) -> list[dict]:
    """Heures du mois choisi, par personne, comme sa carte du mois."""
    first, last = days.month_bounds(date.fromisoformat(f"{filters['mois']}-01"))
    found = people(first, last)
    if filters["q"]:
        wanted = fold(filters["q"])
        found = [
            person for person in found if wanted in fold(f"{person.display_name} {person.username}")
        ]
    sheet = days.read(found, first, last, now=timezone.now())
    lines = []
    for person in found:
        totals = rules.totals(sheet.span(person.pk, first, last))
        if totals.total <= 0:
            continue
        validated, counted = _weeks(sheet, person.pk, first, last)
        lines.append(
            {
                "person": Link(
                    person.display_name,
                    reverse("timesheets:person", args=[person.pk]),
                    # Rangé par le nom de famille, comme « Employés » (R45-7, D-824).
                    f"{person.last_name} {person.first_name}".strip(),
                ),
                "worked": totals.total,
                # « Heures supplémentaires » de la carte : rien quand le mois reste sous la base.
                "extra": max(totals.extra, 0),
                "weeks": f"{validated} sur {counted}",
                "validated": validated,
                "counted": counted,
            }
        )
    return lines


def total(lines: list[dict]) -> dict:
    """Ligne de total : la somme des lignes."""
    validated = sum(line["validated"] for line in lines)
    counted = sum(line["counted"] for line in lines)
    return {
        "person": TOTAL,
        "worked": sum(line["worked"] for line in lines),
        "extra": sum(line["extra"] for line in lines),
        "weeks": f"{validated} sur {counted}",
    }


def anything(user, today: date) -> bool:
    """Des heures saisies (ou des heures en plus notées), quel que soit le mois."""
    return _workers(TimeEntry).union(_workers(Overtime), all=True).exists()
