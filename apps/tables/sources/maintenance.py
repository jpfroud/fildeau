"""Tableau « Entretiens à venir » (US4, FR-008, data-model.md « Tableau Entretiens à venir »).

Une ligne par échéance d'un entretien actif qui tombe dans la période choisie : 30, 60 (par
défaut) ou 90 prochains jours, lectures en nombre fixe. Recette R55-5 (D-655) : une échéance
reste après la création de sa demande, avec l'état et le jour de création de celle-ci ; un
entretien qui revient chaque mois a une ligne par échéance. Une échéance passée dont la demande
n'a pas pu être créée reste aussi (« Demande en retard », lot F14) : elle est encore à faire.
"""

from collections import defaultdict
from datetime import date, timedelta

from django.urls import reverse
from django.utils import timezone

from apps.core.search import fold
from apps.interventions.templatetags.intervention_ui import TONES
from apps.maintenance import display, schedule, services
from apps.maintenance.models import MaintenanceRule, Occurrence, State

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
        # Recette R55-5 (D-655) : une échéance déjà servie mène à sa demande.
        Column("request", "Demande", "link", nowrap=True),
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
    start=("maintenance:create", "Nouvel entretien"),
)


class Filters(FilterForm):
    search_help = "Objet, demandeur ou lieu."  # V-F12 : le mot de la colonne
    periode = choice("Période", PERIODS, default=DEFAULT_PERIOD)

    def clean_periode(self) -> str:
        """« ?periode= » vide : la période par défaut."""
        return self.cleaned_data["periode"] or DEFAULT_PERIOD


def rows(user, filters: dict, today: date) -> list[dict]:
    """Échéances des entretiens actifs jusqu'à la fin de la période, servies ou non (R55-5)."""
    last = today + timedelta(days=int(filters["periode"]))
    rules = list(
        MaintenanceRule.objects.filter(state=State.ACTIVE).select_related(
            "location__building", "requester"
        )
    )
    served = services.served_by_rule(rules)
    failed = display.failed_dues(rules)
    requests = defaultdict(list)
    for occurrence in Occurrence.objects.filter(
        rule__in=rules, due_date__gte=today, due_date__lte=last
    ).select_related("intervention"):
        requests[occurrence.rule_id].append(occurrence)
    # Une échéance par jour au plus : la période et les échéances en retard d'avant.
    most = int(filters["periode"]) + 1 + max((len(dues) for dues in failed.values()), default=0)
    wanted = fold(filters["q"])
    lines = []
    for rule in rules:
        place = intervention_place(rule.location)
        if wanted and wanted not in fold(f"{rule.subject} {rule.requester.name} {place}"):
            continue
        same = {
            "subject": Link(rule.subject, reverse("maintenance:detail", args=[rule.pk])),
            "client": rule.requester.name,
            "place": place,
            "rhythm": schedule.describe(rule.every, rule.unit),
        }
        for occurrence in requests[rule.pk]:
            request = occurrence.intervention
            tone = TONES.get(request.status, "").removeprefix("status--")
            lines.append(
                same
                | {
                    "due": occurrence.due_date,
                    "state": Pill(request.get_status_display(), tone),
                    "request": Link(
                        request.number, reverse("interventions:detail", args=[request.number])
                    ),
                    "created": timezone.localtime(occurrence.created_at).date(),
                }
            )
        for step in services.upcoming(rule, served[rule.pk], count=most):
            if step.due > last:
                break
            status = display.status(rule, step, failed[rule.pk], today)
            lines.append(
                same
                | {
                    "due": step.due,
                    "state": Pill(status.label, status.tone),
                    # Jamais un jour passé pour une demande qui n'existe pas : le prochain passage
                    # la crée, « au plus tard demain matin » comme sur la fiche (D-432).
                    "created": max(step.created, today + timedelta(days=1)),
                }
            )
    return lines


def anything(user, today: date) -> bool:
    """Un entretien actif, quelle que soit la période."""
    return MaintenanceRule.objects.filter(state=State.ACTIVE).exists()
