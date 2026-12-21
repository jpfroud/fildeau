"""Tableau « Sans bon reçu » (US2, FR-005, data-model.md « Tableau Sans bon reçu »).

Les interventions que le bureau voit, sauf les annulées, sans aucune pièce jointe « Bon de
travail » gardée : une référence du bon écrite sans fichier joint ne suffit pas. « Depuis » :
jours depuis la réception de la demande, comptés en heure suisse. Requêtes en nombre fixe :
les interventions, puis leurs intervenants en une lecture des affectations.
"""

from datetime import date

from django.db.models import Exists, OuterRef, Prefetch
from django.urls import reverse
from django.utils import timezone

from apps.interventions import planning, tracking
from apps.interventions.access import interventions_visible_to
from apps.interventions.models import Assignment, Attachment, AttachmentKind, Status

from ..columns import Column, Link, Table
from ..forms import FilterForm, choice

NOUN = ("intervention", "interventions")
TABLE = Table(
    slug="sans-bon",
    title="Sans bon reçu",
    columns=(
        Column("number", "Numéro", "link"),
        Column("since", "Depuis", "days"),
        Column("client", "Client"),
        Column("place", "Lieu"),
        Column("state", "État"),
        Column("workers", "Intervenants"),
    ),
    sort="since",
    order="desc",
    empty="Toutes les interventions de ces filtres ont leur bon de travail.",
)
SINCE = [("", "Toutes"), *((str(days), f"Plus de {days} jours") for days in (7, 14, 30))]
# Jamais les annulées (FR-005) : leur état n'est pas un choix du filtre.
STATES = [("", "Tous"), *(choice for choice in Status.choices if choice[0] != Status.ANNULEE)]


class Filters(FilterForm):
    search_help = "Numéro, adresse, demandeur, objet ou référence du bon."
    depuis = choice("Sans bon depuis", SINCE)
    etat = choice("État", STATES)


def _place(location) -> str:
    return f"{location.building}, {location.place}" if location.place else str(location.building)


def rows(user, filters: dict, today: date) -> list[dict]:
    """Interventions sans bon de travail gardé que ce compte du bureau voit."""
    kept_orders = Attachment.objects.filter(
        intervention=OuterRef("pk"), kind=AttachmentKind.BON, removed_at__isnull=True
    )
    queryset = (
        interventions_visible_to(user)
        .exclude(status=Status.ANNULEE)
        .filter(~Exists(kept_orders))
        .select_related("requester", "location__building")
        .prefetch_related(
            Prefetch("assignments", queryset=Assignment.objects.select_related("worker"))
        )
    )
    if filters["etat"]:
        queryset = queryset.filter(status=filters["etat"])
    queryset, _text = tracking.searched(queryset, {"q": filters["q"]})
    minimum = int(filters["depuis"]) if filters["depuis"] else None
    lines = []
    for intervention in queryset:
        since = (today - timezone.localdate(intervention.created_at)).days
        if minimum is not None and since <= minimum:
            continue
        workers = sorted(
            (assignment.worker for assignment in intervention.assignments.all()),
            key=planning.name_order,
        )
        lines.append(
            {
                "number": Link(
                    intervention.number,
                    reverse("interventions:detail", args=[intervention.number]),
                ),
                "since": since,
                "client": intervention.requester.name,
                "place": _place(intervention.location),
                "state": intervention.get_status_display(),
                "workers": ", ".join(worker.display_name for worker in workers),
            }
        )
    return lines
