"""Tableau « À facturer » (US4, FR-007, data-model.md « Tableau À facturer »).

Les éléments de la page « À facturer », lus par les mêmes fonctions (research.md R6) : les
interventions « Terminée » (``billing.ready_to_invoice``) et les chantiers terminés sans
référence de facture du fournisseur des chantiers (``sites.provider().office``), avec leurs
travaux supplémentaires « À facturer ». Rien pour un compte qui n'est pas du bureau.
"""

from datetime import date

from django.urls import reverse

from apps.interventions import billing, sites, tracking
from apps.worksites.forms import search_filter
from apps.worksites.models import Worksite

from ..columns import Column, Link, Table
from ..forms import FilterForm, choice
from . import intervention_place

NOUN = ("élément", "éléments")
INTERVENTION, WORKSITE = "Intervention", "Chantier"
TABLE = Table(
    slug="a-facturer",
    title="À facturer",
    columns=(
        Column("type", "Type"),
        Column("number", "Numéro", "link", nowrap=True),
        # G9 : de quoi il s'agit, et ce qui se facture, comme la page « À facturer ».
        Column("subject", "Objet ou nom du chantier", wide=True),
        Column("client", "Demandeur ou client"),  # F12 : intervention ou chantier
        Column("place", "Lieu", wide=True),
        Column("end", "Fin", "date"),
        Column("billable", "Heures facturables", "minutes"),
        Column("works", "Travaux supplémentaires", "int"),
    ),
    sort="end",
    order="asc",
    empty="Rien à facturer pour ces filtres.",
    nothing="Rien à facturer pour l'instant.",
    start=("billing:tracking", "Voir le suivi"),
    related=("billing:to_invoice", "Facturer depuis la page « À facturer »"),
)
TYPES = [("", "Tous"), ("interventions", "Interventions"), ("chantiers", "Chantiers")]


class Filters(FilterForm):
    search_help = "Numéro, demandeur ou client, lieu ou objet."  # V-F12 : le mot de la colonne
    type = choice("Type", TYPES)


def _interventions(user, text: str) -> list[dict]:
    found, _text = tracking.searched(billing.ready_to_invoice(user), {"q": text})
    return [
        {
            "type": INTERVENTION,
            "number": Link(
                row.intervention.number,
                reverse("interventions:detail", args=[row.intervention.number]),
            ),
            "subject": row.intervention.title,
            "client": row.intervention.requester.name,
            "place": intervention_place(row.intervention.location),
            # La « Date » de la page « À facturer » : le jour de l'intervention.
            "end": row.intervention.intervention_date,
            # Durée comptée, sinon heures saisies, comme la page « À facturer » (G9).
            "billable": row.hours.billable or None,
            "works": None,
        }
        for row in billing.invoice_rows(found)
    ]


def _worksites(today: date, text: str) -> list[dict]:
    box = sites.provider().office(today).invoice_box
    if box is None:  # aucune app des chantiers inscrite
        return []
    # La même recherche que la liste des chantiers (D-678) : adresse entière, client, devis.
    wanted = None
    if text:
        found = Worksite.objects.filter(search_filter(text, office=True))
        wanted = set(found.values_list("number", flat=True))
    lines = []
    for line in box.context["lines"].rows:
        card = line.card
        if wanted is not None and card.number not in wanted:
            continue
        lines.append(
            {
                "type": WORKSITE,
                "number": Link(card.number, card.url),
                "subject": card.name,
                "client": card.client,
                "place": card.place,
                "end": card.last_day,
                "billable": None,
                "works": line.billable,
            }
        )
    return lines


def rows(user, filters: dict, today: date) -> list[dict]:
    """Ce que montre « À facturer » à ce compte du bureau, filtré par type et recherche."""
    if not user.allows("office"):
        return []
    lines = []
    if filters["type"] != "chantiers":
        lines += _interventions(user, filters["q"])
    if filters["type"] != "interventions":
        lines += _worksites(today, filters["q"])
    return lines


def anything(user, today: date) -> bool:
    """Quelque chose à facturer, sans type ni recherche."""
    return bool(rows(user, {"type": "", "q": ""}, today))
