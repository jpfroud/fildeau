"""Tableau « Entretiens à venir » (US4, FR-008, data-model.md « Tableau Entretiens à venir »).

Une ligne par prochaine échéance d'un entretien actif (lot F14, ``display.rows``, lectures en
nombre fixe) qui tombe dans la période choisie : 30, 60 (par défaut) ou 90 prochains jours.
Une échéance passée dont la demande n'a pas pu être créée reste dans la liste (« Demande en
retard » sur la fiche de l'entretien) : elle est encore à faire.
"""

from datetime import date, timedelta

from django.urls import reverse

from apps.core.search import fold
from apps.maintenance import display
from apps.maintenance.models import MaintenanceRule, State

from ..columns import Column, Link, Pill, Table
from ..forms import FilterForm, choice
from . import intervention_place

NOUN = ("entretien", "entretiens")
DEFAULT_PERIOD = "60"
PERIODS = [(str(days), f"{days} prochains jours") for days in (30, 60, 90)]
TABLE = Table(
    slug="entretiens",
    title="Entretiens à venir",
    columns=(
        Column("due", "Échéance", "date"),
        Column(
            "state", "État"
        ),  # G13, décision 27 : « Demande en retard » se voit, comme dans la liste
        Column("subject", "Entretien", "link"),
        Column("created", "Création de la demande", "date"),
        Column("client", "Demandeur"),  # F12 : le mot des pages des entretiens
        Column("place", "Lieu"),
        Column("rhythm", "Rythme"),
    ),
    sort="due",
    order="asc",
    empty="Aucune échéance d'entretien dans cette période.",
    nothing="Aucun entretien actif pour l'instant.",
)


class Filters(FilterForm):
    search_help = "Objet, demandeur ou lieu."  # V-F12 : le mot de la colonne
    periode = choice("Période", PERIODS, default=DEFAULT_PERIOD)

    def clean_periode(self) -> str:
        """« ?periode= » vide : la période par défaut."""
        return self.cleaned_data["periode"] or DEFAULT_PERIOD


def rows(user, filters: dict, today: date) -> list[dict]:
    """Prochaines échéances des entretiens actifs jusqu'à la fin de la période."""
    last = today + timedelta(days=int(filters["periode"]))
    rules = MaintenanceRule.objects.filter(state=State.ACTIVE).select_related(
        "location__building", "requester"
    )
    wanted = fold(filters["q"])
    lines = []
    for row in display.rows(rules, today=today):
        if row.next is None or row.next.due > last:
            continue
        rule = row.rule
        place = intervention_place(rule.location)
        if wanted and wanted not in fold(f"{rule.subject} {rule.requester.name} {place}"):
            continue
        lines.append(
            {
                "due": row.next.due,
                "state": Pill(row.status.label, row.status.tone),
                "subject": Link(rule.subject, reverse("maintenance:detail", args=[rule.pk])),
                "created": row.next.created,
                "client": rule.requester.name,
                "place": place,
                "rhythm": row.rhythm,
            }
        )
    return lines


def anything(user, today: date) -> bool:
    """Un entretien actif, quelle que soit la période."""
    return MaintenanceRule.objects.filter(state=State.ACTIVE).exists()
