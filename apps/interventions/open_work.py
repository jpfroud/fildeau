"""Interventions encore au nom d'une personne qui part (lot L6, spec 010, FR-040, D-540).

« À venir ou en cours » : tout ce qui attend encore quelqu'un (``planning.OPEN``), un rendez-vous
passé jamais fait et « À poursuivre » compris. Un compte désactivé garde ses affectations
(D-033) : tant que personne d'autre n'est choisi, l'intervention n'a plus personne.
"""

from django.db.models import F
from django.urls import reverse
from django.utils import timezone
from django.utils.text import capfirst

from apps.accounts.open_work import Group, Item

from .appointments import Appointment
from .models import Intervention, Meeting, MeetingKind
from .planning import OPEN


def assigned(account) -> Group:
    """Ses interventions ouvertes, la plus ancienne d'abord (une requête)."""
    rows = Intervention.objects.filter(assignments__worker=account, status__in=OPEN).order_by(
        F("appointment_start_date").asc(nulls_last=True), "number"
    )
    items = tuple(
        Item(
            f"{row.number} · {row.title}",
            reverse("interventions:detail", args=[row.number]),
            " · ".join(
                text
                for text in (capfirst(Appointment.of(row).label()), row.get_status_display())
                if text
            ),
        )
        for row in rows
    )
    return Group(
        "interventions",
        "i-wrench",
        len(items),
        "intervention à venir ou en cours",
        "interventions à venir ou en cours",
        items,
    )


def meetings(account) -> Group:
    """Ses rendez-vous simples à venir, une offre pas encore rendue comprise, le plus proche
    d'abord (une requête). Recette R48-3 (D-652) : une fois la personne partie, personne n'irait."""
    rows = (
        Meeting.objects.filter(
            people=account, removed_at__isnull=True, end_date__gte=timezone.localdate()
        )
        .exclude(kind=MeetingKind.OFFRE, handed_at__isnull=False)
        .order_by("start_date", "pk")
    )
    items = tuple(
        Item(
            row.title,
            reverse("planning:meeting", args=[row.pk]),
            " · ".join(
                text for text in (capfirst(row.span().label()), row.get_kind_display()) if text
            ),
        )
        for row in rows
    )
    return Group(
        "rendez-vous", "i-calendar", len(items), "rendez-vous à venir", "rendez-vous à venir", items
    )
